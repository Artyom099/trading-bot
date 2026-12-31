from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from functools import cached_property
from pathlib import Path
from unittest import mock
from uuid import UUID

from mt5_adapter.api.converter.operation import to_recovery_result
from mt5_adapter.app import application
from mt5_adapter.app.di import Dependencies
from mt5_adapter.config.env import Config
from mt5_adapter.model.operation import (
    OperationConflict,
    SavedOperationResult,
    SLOperation,
)
from mt5_adapter.repository.operations import SQLiteOperationRepository, StorageError
from mt5_adapter.service.operation_recovery import OperationRecoveryService
from mt5_adapter.service.operation_registration import OperationRegistrationService
from mt5_adapter.tests.test_repository import STORAGE_ID, operation


class RecoveryTest(unittest.TestCase):
    @cached_property
    def path(self) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Path(directory.name) / "operations.sqlite3"

    @cached_property
    def config(self) -> Config:
        return Config("127.0.0.1", 8080, "demo", self.path)

    def test_restarts_recover_pending_and_preserve_saved_results_without_execution(self) -> None:
        interrupted = operation()
        uncertain = replace(operation(2), mt5_call_started=True)
        saved = [
            replace(operation(3), state={"status": "succeeded", "retcode": 10009, "comment": ""},
                    mt5_call_started=True, http_status=204, http_body=b""),
            replace(operation(4), state={"status": "failed", "code": "mt5_rejected", "error": "отказ",
                                         "retcode": 10016, "comment": "broker comment"},
                    mt5_call_started=True, http_status=502,
                    http_body=' {"error": "отказ", "code": "mt5_rejected"}\n'.encode()),
            replace(operation(5), state={"status": "unknown", "code": "execution_unknown", "error": "old reason"},
                    mt5_call_started=True, http_status=502,
                    http_body=b' {"error": "old reason", "code": "execution_unknown"}\n'),
        ]
        with SQLiteOperationRepository.create(self.path, STORAGE_ID) as repository:
            for snapshot in (interrupted, uncertain, *saved):
                repository.insert(snapshot)

        terminal_instance = mock.Mock()

        def terminal_after_recovery(_mode: str) -> mock.Mock:
            with SQLiteOperationRepository.open(self.path) as reader:
                self.assertEqual(reader.list_by_status("pending"), [])
            return terminal_instance

        recovered: dict[UUID, SLOperation] = {}
        for restart in range(2):
            with (self.subTest(restart=restart), self.assertLogs("mt5-adapter", level="WARNING") as logs,
                  mock.patch("mt5_adapter.app.di.Terminal", side_effect=terminal_after_recovery),
                  closing(Dependencies(self.config)) as dependencies):
                repository = dependencies.operation_repository
                self.assertFalse(repository._connection.in_transaction)
                self.assertEqual(repository.get_storage_id(), STORAGE_ID)
                for snapshot in saved:
                    self.assertEqual(repository.get(snapshot.parameters.operation_id), snapshot)
                for original, status, code, http_status in (
                    (interrupted, "failed", "operation_interrupted", 503),
                    (uncertain, "unknown", "execution_unknown", 502),
                ):
                    result = repository.get(original.parameters.operation_id)
                    assert result is not None
                    self.assertEqual(result.parameters, original.parameters)
                    self.assertEqual(result.mt5_call_started, original.mt5_call_started)
                    self.assertEqual(result.state["status"], status)
                    self.assertEqual(result.state.get("code"), code)
                    self.assertTrue(result.state.get("error"))
                    self.assertEqual(result.http_status, http_status)
                    assert result.http_body is not None
                    self.assertEqual(json.loads(result.http_body), {"code": code, "error": result.state.get("error")})
                    if restart == 0:
                        recovered[original.parameters.operation_id] = result
                    else:
                        self.assertEqual(result, recovered[original.parameters.operation_id])
                registration = dependencies.operation_registration
                repeat = registration.register(interrupted.parameters)
                interrupted_result = recovered[interrupted.parameters.operation_id]
                assert interrupted_result.http_body is not None
                self.assertEqual(repeat, SavedOperationResult(503, interrupted_result.http_body))
                self.assertEqual(registration.register(uncertain.parameters),
                                 OperationConflict("operation_unknown", "operation result is unknown; query its status"))
                for snapshot in saved[:2]:
                    assert snapshot.http_status is not None and snapshot.http_body is not None
                    self.assertEqual(registration.register(snapshot.parameters),
                                     SavedOperationResult(snapshot.http_status, snapshot.http_body))
                terminal_instance.send_order.assert_not_called()
                terminal_instance.connect.assert_not_called()
            self.assertEqual(len(logs.records), 2)
            for original in (uncertain, saved[-1]):
                message = next(record.getMessage() for record in logs.records
                               if f"operation_id={original.parameters.operation_id}" in record.getMessage())
                self.assertIn(f"server={original.parameters.server}", message)
                self.assertIn(f"login={original.parameters.login}", message)
                self.assertIn(f"ticket={original.parameters.ticket}", message)
                self.assertIn(f"position_id={original.parameters.expected_position_id}", message)
                self.assertIn("reason=", message)
            self.assertIn("old reason", "\n".join(logs.output))

    def test_failed_commit_rolls_back_recovery_and_next_run_can_finish(self) -> None:
        with SQLiteOperationRepository.create(self.path, STORAGE_ID) as repository:
            snapshot = replace(operation(), mt5_call_started=True)
            repository.insert(snapshot)
            connection = repository._connection
            proxy = mock.Mock(wraps=connection)
            proxy.in_transaction = True

            def execute(sql: str, parameters: tuple[str, ...] = ()) -> sqlite3.Cursor:
                if sql == "COMMIT":
                    raise sqlite3.OperationalError("simulated recovery commit failure")
                return connection.execute(sql, parameters)

            proxy.execute.side_effect = execute
            # Первое чтение должно завершиться; сбой моделируется при записи результата.
            service = OperationRecoveryService(repository, to_recovery_result)
            pending = repository.list_by_status("pending")
            with (mock.patch.object(repository, "list_by_status", return_value=pending),
                  mock.patch.object(repository, "_connection", proxy), self.assertRaises(StorageError)):
                service.recover()
            self.assertFalse(connection.in_transaction)
            self.assertEqual(repository.get(snapshot.parameters.operation_id), snapshot)
            with self.assertLogs("mt5-adapter", level="WARNING"):
                service.recover()
            result = repository.get(snapshot.parameters.operation_id)
            assert result is not None
            self.assertEqual(result.state["status"], "unknown")
            self.assertEqual(OperationRegistrationService(repository).register(snapshot.parameters),
                             OperationConflict("operation_unknown", "operation result is unknown; query its status"))

    def test_write_failure_stops_startup_and_restart_finishes_remaining_records(self) -> None:
        with SQLiteOperationRepository.create(self.path, STORAGE_ID) as repository:
            repository.insert(operation())
            repository.insert(operation(2))
        with closing(sqlite3.connect(self.path, isolation_level=None)) as connection:
            connection.execute(
                "CREATE TRIGGER fail_recovery BEFORE UPDATE ON operations "
                f"WHEN OLD.operation_id = '{operation(2).parameters.operation_id}' "
                "BEGIN SELECT RAISE(ABORT, 'simulated recovery write failure'); END"
            )
        repository = SQLiteOperationRepository.open(self.path)
        with (mock.patch.object(application, "load_config", return_value=self.config),
              mock.patch("mt5_adapter.app.di.open_operation_storage", return_value=repository),
              mock.patch("mt5_adapter.app.di.Terminal") as terminal,
              mock.patch.object(application, "ThreadingHTTPServer") as server):
            with self.assertRaises(StorageError):
                application.main()
            terminal.assert_not_called()
            server.assert_not_called()
        with self.assertRaises(StorageError):
            repository.get_storage_id()
        with SQLiteOperationRepository.open(self.path) as reader:
            completed = reader.get(operation().parameters.operation_id)
            assert completed is not None
            self.assertEqual(completed.state["status"], "failed")
            self.assertEqual(reader.get(operation(2).parameters.operation_id), operation(2))
        with closing(sqlite3.connect(self.path, isolation_level=None)) as connection:
            connection.execute("DROP TRIGGER fail_recovery")
        with mock.patch("mt5_adapter.app.di.Terminal"), closing(Dependencies(self.config)) as dependencies:
            self.assertEqual(dependencies.operation_repository.list_by_status("pending"), [])
            self.assertEqual(dependencies.operation_repository.get(operation().parameters.operation_id), completed)

    def test_read_failure_stops_startup_and_closes_storage(self) -> None:
        repository = SQLiteOperationRepository.create(self.path, STORAGE_ID)
        self.addCleanup(repository.close)
        with closing(sqlite3.connect(self.path, isolation_level=None)) as connection:
            connection.execute("DROP TABLE operations")
        with (mock.patch.object(application, "load_config", return_value=self.config),
              mock.patch("mt5_adapter.app.di.open_operation_storage", return_value=repository),
              mock.patch("mt5_adapter.app.di.Terminal") as terminal,
              mock.patch.object(application, "ThreadingHTTPServer") as server):
            with self.assertRaises(StorageError):
                application.main()
            terminal.assert_not_called()
            server.assert_not_called()
        with self.assertRaises(StorageError):
            repository.get_storage_id()


if __name__ == "__main__":
    unittest.main()
