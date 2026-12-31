from __future__ import annotations

import io
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from functools import cached_property
from pathlib import Path
from unittest import mock
from uuid import UUID

from mt5_adapter import main as entry
from mt5_adapter.app import application, maintenance
from mt5_adapter.app.di import Dependencies
from mt5_adapter.config.env import Config
from mt5_adapter.model.operation import SLOperation
from mt5_adapter.repository.operations import SQLiteOperationRepository, StorageError
from mt5_adapter.service.storage import open_operation_storage, rotate_storage_identity
from mt5_adapter.tests.test_repository import operation


class StorageLifecycleTest(unittest.TestCase):
    @cached_property
    def path(self) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Path(directory.name) / "operations.sqlite3"

    def config(self) -> Config:
        return Config("127.0.0.1", 8080, "demo", self.path)

    def snapshots(self, storage_id: UUID) -> list[SLOperation]:
        pending = operation()
        pending = replace(pending, parameters=replace(pending.parameters, storage_id=storage_id))
        return [
            pending,
            replace(pending, parameters=replace(pending.parameters, operation_id=UUID(int=2)),
                    state={"status": "succeeded"}, mt5_call_started=True, http_status=204, http_body=b""),
            replace(pending, parameters=replace(pending.parameters, operation_id=UUID(int=3)),
                    state={"status": "failed", "code": "mt5_rejected", "error": "rejected"},
                    http_status=422, http_body=b'{"code":"mt5_rejected","error":"rejected"}'),
            replace(pending, parameters=replace(pending.parameters, operation_id=UUID(int=4)),
                    state={"status": "unknown", "code": "execution_unknown", "error": "interrupted"},
                    mt5_call_started=True, http_status=502,
                    http_body=b'{"code":"execution_unknown","error":"interrupted"}'),
        ]

    def test_new_storage_gets_uuid4_and_restarts_keep_id_and_all_records(self) -> None:
        with open_operation_storage(self.path) as repository:
            storage_id = repository.get_storage_id()
            self.assertEqual(storage_id.version, 4)
            snapshots = self.snapshots(storage_id)
            for snapshot in snapshots:
                repository.insert(snapshot)
        for _ in range(2):
            with open_operation_storage(self.path) as repository:
                self.assertEqual(repository.get_storage_id(), storage_id)
                for snapshot in snapshots:
                    self.assertEqual(repository.get_with_storage_id(snapshot.parameters.operation_id),
                                     (storage_id, snapshot))

    def test_restored_backup_requires_explicit_rotation_and_keeps_operations(self) -> None:
        backup = self.path.with_name("restored.sqlite3")
        with open_operation_storage(self.path) as repository:
            original_id = repository.get_storage_id()
            snapshots = self.snapshots(original_id)
            for snapshot in snapshots:
                repository.insert(snapshot)
        with closing(sqlite3.connect(self.path)) as source, closing(sqlite3.connect(backup)) as target:
            source.backup(target)
        previous, current = rotate_storage_identity(backup)
        self.assertEqual(previous, original_id)
        self.assertNotEqual(current, original_id)
        self.assertEqual(current.version, 4)
        with open_operation_storage(backup) as repository:
            self.assertEqual(repository.get_storage_id(), current)
            for snapshot in snapshots:
                self.assertEqual(repository.get_with_storage_id(snapshot.parameters.operation_id), (current, snapshot))
        with open_operation_storage(self.path) as repository:
            self.assertEqual(repository.get_storage_id(), original_id)

    def test_missing_replacement_database_gets_a_different_id(self) -> None:
        with open_operation_storage(self.path) as repository:
            original = repository.get_storage_id()
        # Удаление выполняет оператор при остановленном адаптере.
        self.path.unlink()
        with open_operation_storage(self.path) as repository:
            self.assertNotEqual(repository.get_storage_id(), original)

    def test_existing_corrupt_or_empty_database_is_never_reinitialized(self) -> None:
        for content in (b"", b"not SQLite"):
            with self.subTest(content=content), mock.patch("mt5_adapter.service.storage.uuid4") as generate:
                self.path.write_bytes(content)
                with self.assertRaises(StorageError):
                    open_operation_storage(self.path)
                generate.assert_not_called()
                self.assertEqual(self.path.read_bytes(), content)

    def test_invalid_metadata_or_missing_registry_is_not_missing_operation(self) -> None:
        mutations = (
            "DELETE FROM storage_metadata",
            "DROP TABLE storage_metadata",
            "UPDATE storage_metadata SET storage_id = 'xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx'",
            "DROP TABLE operations",
        )
        for i, sql in enumerate(mutations):
            path = self.path.with_name(f"corrupt-{i}.sqlite3")
            with self.subTest(sql=sql), open_operation_storage(path) as repository:
                with closing(sqlite3.connect(path, isolation_level=None)) as connection:
                    connection.execute(sql)
                with self.assertRaises(StorageError):
                    repository.get_with_storage_id(UUID(int=999))
                with mock.patch("mt5_adapter.service.storage.uuid4") as generate:
                    with self.assertRaises(StorageError):
                        open_operation_storage(path)
                    generate.assert_not_called()

    def test_genuine_missing_operation_has_the_current_storage_id(self) -> None:
        with open_operation_storage(self.path) as repository:
            current = repository.get_storage_id()
            self.assertEqual(repository.get_with_storage_id(UUID(int=999)), (current, None))

    def test_rotation_compare_and_swap_rejects_stale_expected_id(self) -> None:
        with open_operation_storage(self.path) as repository:
            old = repository.get_storage_id()
            new = UUID(int=12)
            repository.replace_storage_id(old, new)
            with self.assertRaises(StorageError):
                repository.replace_storage_id(old, UUID(int=13))
            self.assertEqual(repository.get_storage_id(), new)

    def test_failed_identity_commit_rolls_back(self) -> None:
        with open_operation_storage(self.path) as repository:
            old = repository.get_storage_id()
            connection = repository._connection
            proxy = mock.Mock(wraps=connection)
            proxy.in_transaction = True

            def execute(sql: str, parameters: tuple[str, ...] = ()) -> sqlite3.Cursor:
                if sql == "COMMIT":
                    raise sqlite3.OperationalError("simulated identity commit failure")
                return connection.execute(sql, parameters)

            proxy.execute.side_effect = execute
            with mock.patch.object(repository, "_connection", proxy), self.assertRaises(StorageError):
                repository.replace_storage_id(old, UUID(int=13))
            self.assertEqual(repository.get_storage_id(), old)

    def test_startup_rejects_corruption_before_connecting_terminal_or_http(self) -> None:
        self.path.write_bytes(b"corrupt SQLite")
        with (mock.patch.object(application, "load_config", return_value=self.config()),
              mock.patch("mt5_adapter.app.di.Terminal") as terminal,
              mock.patch.object(application, "ThreadingHTTPServer") as server):
            with self.assertRaises(StorageError):
                application.main()
            terminal.assert_not_called()
            server.assert_not_called()

    def test_dependencies_close_storage_even_if_terminal_shutdown_fails(self) -> None:
        with mock.patch("mt5_adapter.app.di.Terminal") as terminal:
            dependencies = Dependencies(self.config())
            self.addCleanup(dependencies.operation_repository.close)
            terminal.return_value.shutdown.side_effect = RuntimeError("shutdown failed")
            with self.assertRaises(RuntimeError):
                dependencies.close()
            with self.assertRaises(StorageError):
                dependencies.operation_repository.get_storage_id()

    def test_rotation_command_uses_configured_file_without_starting_application(self) -> None:
        with open_operation_storage(self.path) as repository:
            previous = repository.get_storage_id()
        with (mock.patch.object(maintenance, "load_config", return_value=self.config()),
              mock.patch.object(application, "main") as run,
              mock.patch("sys.stdout", new_callable=io.StringIO) as output):
            entry.main(["--rotate-storage-id"])
            run.assert_not_called()
        with SQLiteOperationRepository.open(self.path) as repository:
            self.assertIn(f"{previous} -> {repository.get_storage_id()}", output.getvalue())

    def test_rotation_does_not_create_a_missing_file(self) -> None:
        with self.assertRaises(StorageError):
            rotate_storage_identity(self.path)
        self.assertFalse(self.path.exists())

    def test_metadata_and_operation_are_read_in_one_snapshot(self) -> None:
        with open_operation_storage(self.path) as repository, SQLiteOperationRepository.open(self.path) as other:
            previous = repository.get_storage_id()
            snapshot = self.snapshots(previous)[0]
            repository.insert(snapshot)
            connection = repository._connection
            proxy = mock.Mock(wraps=connection)

            def execute(sql: str, parameters: tuple[str, ...] = ()) -> sqlite3.Cursor:
                cursor = connection.execute(sql, parameters)
                if sql.startswith("SELECT singleton, storage_id"):
                    other.replace_storage_id(previous, UUID(int=99))
                return cursor

            proxy.execute.side_effect = execute
            with mock.patch.object(repository, "_connection", proxy):
                self.assertEqual(repository.get_with_storage_id(snapshot.parameters.operation_id), (previous, snapshot))
            self.assertEqual(repository.get_storage_id(), UUID(int=99))

    def test_dependency_construction_failure_closes_open_repository(self) -> None:
        repository = open_operation_storage(self.path)
        self.addCleanup(repository.close)
        with (mock.patch("mt5_adapter.app.di.open_operation_storage", return_value=repository),
              mock.patch("mt5_adapter.app.di.Terminal", side_effect=ValueError("invalid account mode")),
              self.assertRaises(ValueError)):
            Dependencies(self.config())
        with self.assertRaises(StorageError):
            repository.get_storage_id()

    def test_real_rotation_entries_work_from_another_directory(self) -> None:
        root = Path(__file__).resolve().parents[1]
        with open_operation_storage(self.path) as repository:
            previous = repository.get_storage_id()
            snapshot = self.snapshots(previous)[0]
            repository.insert(snapshot)
        environment = dict(os.environ, MT5_ADAPTER_SQLITE_PATH=str(self.path),
                           MT5_ADAPTER_HOST="127.0.0.1", MT5_ADAPTER_PORT="0", MT5_ALLOWED_ACCOUNT_MODE="demo")
        with tempfile.TemporaryDirectory() as working_dir:
            for entry_name in ("main.py", "app.py"):
                with self.subTest(entry=entry_name):
                    result = subprocess.run(
                        [sys.executable, "-B", str(root / entry_name), "--rotate-storage-id"],
                        cwd=working_dir, env=environment, capture_output=True, text=True, timeout=10, check=False,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    with SQLiteOperationRepository.open(self.path) as repository:
                        current = repository.get_storage_id()
                        self.assertNotEqual(current, previous)
                        self.assertIn(f"{previous} -> {current}", result.stdout)
                        self.assertEqual(repository.get(snapshot.parameters.operation_id), snapshot)
                    previous = current

    def test_creation_race_opens_the_winner_without_replacing_its_id(self) -> None:
        winner_id = UUID("00000000-0000-4000-8000-000000000123")
        real_create = SQLiteOperationRepository.create

        def create_after_another_process(path: Path, _storage_id: UUID) -> SQLiteOperationRepository:
            with real_create(path, winner_id) as winner:
                winner.insert(self.snapshots(winner_id)[0])
            raise StorageError("file already created") from FileExistsError(str(path))

        with (mock.patch.object(SQLiteOperationRepository, "create", side_effect=create_after_another_process),
              open_operation_storage(self.path) as repository):
            self.assertEqual(repository.get_storage_id(), winner_id)
            self.assertEqual(repository.get(UUID(int=1)), self.snapshots(winner_id)[0])

    def test_path_access_error_does_not_initialize_storage(self) -> None:
        with (mock.patch.object(Path, "stat", side_effect=PermissionError("access denied")),
              mock.patch("mt5_adapter.service.storage.uuid4") as generate,
              mock.patch.object(SQLiteOperationRepository, "create") as create,
              mock.patch.object(SQLiteOperationRepository, "open") as open_existing):
            with self.assertRaises(StorageError):
                open_operation_storage(self.path)
            generate.assert_not_called()
            create.assert_not_called()
            open_existing.assert_not_called()
