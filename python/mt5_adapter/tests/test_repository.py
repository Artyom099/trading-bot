from __future__ import annotations

import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from functools import cached_property
from pathlib import Path
from typing import cast
from unittest import mock
from uuid import UUID

from mt5_adapter.model.operation import OperationState, SLChangeParameters, SLOperation
from mt5_adapter.repository.operations import (
    OperationAlreadyExistsError,
    OperationNotFoundError,
    SQLiteOperationRepository,
    StorageError,
)
from mt5_adapter.repository.schema import SCHEMA

STORAGE_ID = UUID("00000000-0000-4000-8000-000000000001")


def operation(number: int = 1) -> SLOperation:
    return SLOperation(
        parameters=SLChangeParameters(
            operation_id=UUID(int=number),
            storage_id=STORAGE_ID,
            server="Broker-Demo",
            login=2**63 - 2,
            ticket=2**63 - 3,
            expected_position_id=2**63 - 4,
            sl=100.25,
            expected_sl=0.0,
        ),
        state={"status": "pending"},
    )


class RepositoryTest(unittest.TestCase):
    def setUp(self) -> None:
        _ = self.repo

    @cached_property
    def path(self) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Path(directory.name) / "nested" / "operations.sqlite3"

    @cached_property
    def repo(self) -> SQLiteOperationRepository:
        repo = SQLiteOperationRepository.create(self.path, STORAGE_ID)
        self.addCleanup(repo.close)
        return repo

    def execute_sql(self, statement: str, parameters: tuple[object, ...] = ()) -> None:
        with closing(sqlite3.connect(self.path, isolation_level=None)) as connection:
            connection.execute(statement, parameters)

    def test_metadata_and_all_operation_data_survive_reopening(self) -> None:
        pending = operation()
        succeeded = replace(
            operation(2),
            state={"status": "succeeded", "retcode": 10009, "comment": ""},
            mt5_call_started=True,
            http_status=204,
            http_body=b"",
        )
        failed = replace(
            operation(3),
            state={
                "status": "failed",
                "code": "mt5_rejected",
                "error": "Invalid stops",
                "retcode": 10016,
                "comment": "broker comment",
            },
            mt5_call_started=True,
            http_status=422,
            http_body=b'{ "error": "Invalid stops", "code": "mt5_rejected" }\n',
        )
        unknown = replace(
            operation(4),
            state={
                "status": "unknown",
                "code": "execution_unknown",
                "error": "no result",
                "retcode": 0,
            },
            mt5_call_started=True,
            http_status=502,
            http_body='{"code":"execution_unknown","error":"нет результата"}'.encode(),
        )
        snapshots = [pending, succeeded, failed, unknown]
        for snapshot in snapshots:
            self.repo.insert(snapshot)
        self.repo.close()
        # Повторные открытия не удаляют и не меняют никакие статусы.
        for _ in range(2):
            with SQLiteOperationRepository.open(self.path) as reopened:
                self.assertEqual(reopened.get_storage_id(), STORAGE_ID)
                for snapshot in snapshots:
                    with self.subTest(status=snapshot.state["status"]):
                        self.assertEqual(
                            reopened.get(snapshot.parameters.operation_id), snapshot
                        )
                        self.assertEqual(
                            reopened.list_by_status(snapshot.state["status"]),
                            [snapshot],
                        )

    def test_duplicate_id_cannot_overwrite_parameters_or_result(self) -> None:
        original = replace(
            operation(),
            state={"status": "succeeded"},
            mt5_call_started=True,
            http_status=204,
            http_body=b"",
        )
        self.repo.insert(original)
        changed = replace(
            original,
            parameters=replace(original.parameters, sl=123.45),
            state={"status": "pending"},
            http_status=None,
            http_body=None,
        )
        for duplicate in (original, changed):
            with self.assertRaises(OperationAlreadyExistsError):
                self.repo.insert(duplicate)
            self.assertEqual(self.repo.get(original.parameters.operation_id), original)

    def test_updates_commit_marker_and_http_result_without_changing_request(
        self,
    ) -> None:
        original = operation()
        self.repo.insert(original)
        self.repo.update_state(
            original.parameters.operation_id,
            {"status": "pending"},
            mt5_call_started=True,
            http_status=None,
            http_body=None,
        )
        with SQLiteOperationRepository.open(self.path) as other:
            marked = other.get(original.parameters.operation_id)
            self.assertEqual(marked, replace(original, mt5_call_started=True))
        state: OperationState = {
            "status": "failed",
            "code": "mt5_rejected",
            "error": "broker rejected",
        }
        body = b'{"code":"mt5_rejected","error":"broker rejected"}'
        self.repo.update_state(
            original.parameters.operation_id,
            state,
            mt5_call_started=True,
            http_status=422,
            http_body=body,
        )
        with SQLiteOperationRepository.open(self.path) as other:
            self.assertEqual(
                other.get(original.parameters.operation_id),
                replace(
                    original,
                    state=state,
                    mt5_call_started=True,
                    http_status=422,
                    http_body=body,
                ),
            )

    def test_missing_operation_is_distinct_from_failed_read(self) -> None:
        self.assertIsNone(self.repo.get(UUID(int=999)))
        self.assertEqual(self.repo.list_by_status("unknown"), [])
        self.execute_sql("DROP TABLE operations")
        with self.assertRaises(StorageError):
            self.repo.get(UUID(int=999))
        with self.assertRaises(StorageError):
            self.repo.list_by_status("pending")

    def test_missing_update_does_not_create_operation(self) -> None:
        with self.assertRaises(OperationNotFoundError):
            self.repo.update_state(
                UUID(int=999),
                {"status": "pending"},
                mt5_call_started=True,
                http_status=None,
                http_body=None,
            )
        self.assertIsNone(self.repo.get(UUID(int=999)))

    def test_creation_never_replaces_existing_database(self) -> None:
        original = operation()
        self.repo.insert(original)
        with self.assertRaises(StorageError):
            SQLiteOperationRepository.create(self.path, UUID(int=999))
        self.assertEqual(self.repo.get_storage_id(), STORAGE_ID)
        self.assertEqual(self.repo.get(original.parameters.operation_id), original)

    def test_open_does_not_recreate_missing_registry_with_old_storage_id(self) -> None:
        self.repo.close()
        self.execute_sql("DROP TABLE operations")
        with self.assertRaises(StorageError):
            SQLiteOperationRepository.open(self.path)
        with closing(sqlite3.connect(self.path)) as connection:
            self.assertEqual(
                connection.execute(
                    "SELECT storage_id FROM storage_metadata"
                ).fetchone()[0],
                str(STORAGE_ID),
            )
            self.assertIsNone(
                connection.execute(
                    "SELECT name FROM sqlite_master WHERE name='operations'"
                ).fetchone()
            )

    def test_missing_corrupt_and_unsupported_database_are_not_replaced(self) -> None:
        missing = self.path.parent / "missing.sqlite3"
        with self.assertRaises(StorageError):
            SQLiteOperationRepository.open(missing)
        self.assertFalse(missing.exists())
        corrupt = self.path.parent / "corrupt.sqlite3"
        corrupt.write_bytes(b"not a SQLite database")
        with self.assertRaises(StorageError):
            SQLiteOperationRepository.open(corrupt)
        self.assertEqual(corrupt.read_bytes(), b"not a SQLite database")
        self.execute_sql("PRAGMA user_version=999")
        with self.assertRaises(StorageError):
            SQLiteOperationRepository.open(self.path)

    def test_unreadable_metadata_is_an_error(self) -> None:
        self.execute_sql("UPDATE storage_metadata SET storage_id = ?", ("x" * 36,))
        with self.assertRaises(StorageError):
            self.repo.get_storage_id()
        with self.assertRaises(StorageError):
            SQLiteOperationRepository.open(self.path)

    def test_corrupt_record_is_not_returned_as_missing(self) -> None:
        original = operation()
        self.repo.insert(original)
        with closing(sqlite3.connect(self.path, isolation_level=None)) as connection:
            connection.execute("PRAGMA ignore_check_constraints=ON")
            connection.execute("UPDATE operations SET status='unexpected'")
        with self.assertRaises(StorageError):
            self.repo.get(original.parameters.operation_id)

    def test_failed_commit_rolls_back_whole_update(self) -> None:
        original = operation()
        self.repo.insert(original)
        connection = self.repo._connection
        proxy = mock.Mock(wraps=connection)
        proxy.in_transaction = True

        def execute(
            statement: str,
            parameters: tuple[str | int | float | bytes | None, ...]
            | dict[str, str | int | float | bytes | None] = (),
        ) -> sqlite3.Cursor:
            if statement == "COMMIT":
                raise sqlite3.OperationalError("simulated disk failure on commit")
            return connection.execute(statement, parameters)

        proxy.execute.side_effect = execute
        with (
            mock.patch.object(self.repo, "_connection", proxy),
            self.assertRaises(StorageError),
        ):
            self.repo.update_state(
                original.parameters.operation_id,
                {"status": "succeeded"},
                mt5_call_started=True,
                http_status=204,
                http_body=b"",
            )
        with SQLiteOperationRepository.open(self.path) as other:
            self.assertEqual(other.get(original.parameters.operation_id), original)
        self.assertFalse(connection.in_transaction)

    def test_invalid_data_cannot_be_committed(self) -> None:
        original = operation()
        for sl in (float("nan"), float("inf"), -float("inf")):
            with self.subTest(sl=sl), self.assertRaises(ValueError):
                self.repo.insert(
                    replace(original, parameters=replace(original.parameters, sl=sl))
                )
        self.assertIsNone(self.repo.get(original.parameters.operation_id))
        self.repo.insert(original)
        with self.assertRaises(ValueError):
            self.repo.update_state(
                original.parameters.operation_id,
                {"status": "succeeded"},
                mt5_call_started=True,
                http_status=204,
                http_body=None,
            )
        with self.assertRaises(ValueError):
            self.repo.update_state(
                original.parameters.operation_id,
                {"status": "succeeded"},
                mt5_call_started=True,
                http_status=204,
                http_body=b"not empty",
            )
        with self.assertRaises(ValueError):
            self.repo.update_state(
                original.parameters.operation_id,
                cast(OperationState, cast(object, {"status": "invalid"})),
                mt5_call_started=True,
                http_status=None,
                http_body=None,
            )
        self.assertEqual(self.repo.get(original.parameters.operation_id), original)

    def test_read_only_storage_fails_writes_without_losing_rows(self) -> None:
        original = operation()
        self.repo.insert(original)
        connection = sqlite3.connect(
            self.path.resolve().as_uri() + "?mode=ro", uri=True, isolation_level=None
        )
        connection.row_factory = sqlite3.Row
        with SQLiteOperationRepository(connection) as read_only:
            with self.assertRaises(StorageError):
                read_only.insert(operation(2))
            with self.assertRaises(StorageError):
                read_only.update_state(
                    original.parameters.operation_id,
                    {"status": "succeeded"},
                    mt5_call_started=True,
                    http_status=204,
                    http_body=b"",
                )
            self.assertEqual(read_only.get(original.parameters.operation_id), original)
        self.assertEqual(self.repo.list_by_status("pending"), [original])

    def test_failed_schema_creation_is_rolled_back(self) -> None:
        new_path = self.path.parent / "failed-initialization.sqlite3"
        with (
            mock.patch("mt5_adapter.repository.operations.SCHEMA", (*SCHEMA, "not valid SQL")),
            self.assertRaises(StorageError),
        ):
            SQLiteOperationRepository.create(new_path, STORAGE_ID)
        with closing(sqlite3.connect(new_path)) as connection:
            self.assertEqual(
                connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall(),
                [],
            )
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 0)
        with self.assertRaises(StorageError):
            SQLiteOperationRepository.open(new_path)

    def test_non_boolean_marker_is_rejected_without_changing_operation(self) -> None:
        original = operation()
        self.repo.insert(original)
        for value in (0, 1, "true", None):
            with self.subTest(value=value), self.assertRaisesRegex(TypeError, "mt5_call_started must be bool"):
                self.repo.update_state(
                    original.parameters.operation_id,
                    {"status": "pending"},
                    mt5_call_started=cast(bool, cast(object, value)),
                    http_status=None,
                    http_body=None,
                )
            self.assertEqual(self.repo.get(original.parameters.operation_id), original)

    def test_concurrent_connections_can_only_insert_id_once(self) -> None:
        barrier = threading.Barrier(6)

        def attempt(number: int) -> SLOperation | None:
            candidate = operation()
            candidate = replace(
                candidate, parameters=replace(candidate.parameters, sl=100.0 + number)
            )
            with SQLiteOperationRepository.open(self.path) as other:
                barrier.wait(timeout=10)
                try:
                    other.insert(candidate)
                except OperationAlreadyExistsError:
                    return None
                return candidate

        with ThreadPoolExecutor(max_workers=6) as executor:
            winners = [
                result
                for result in executor.map(attempt, range(6))
                if result is not None
            ]
        self.assertEqual(len(winners), 1)
        self.assertEqual(self.repo.get(operation().parameters.operation_id), winners[0])
        self.assertEqual(self.repo.list_by_status("pending"), winners)


if __name__ == "__main__":
    unittest.main()
