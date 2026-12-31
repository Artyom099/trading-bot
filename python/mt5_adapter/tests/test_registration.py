from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from functools import cached_property
from pathlib import Path
from unittest import mock
from uuid import UUID

from mt5_adapter.api.converter.operation import to_registration_response
from mt5_adapter.model.operation import (
    OperationConflict,
    RegisteredSLOperation,
    RegistrationResult,
    SavedOperationResult,
    SLChangeParameters,
    SLOperation,
)
from mt5_adapter.repository.operations import SQLiteOperationRepository, StorageError
from mt5_adapter.service.operation_registration import OperationRegistrationService
from mt5_adapter.tests.test_repository import STORAGE_ID, operation


class RegistrationTest(unittest.TestCase):
    @cached_property
    def path(self) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Path(directory.name) / "operations.sqlite3"

    @cached_property
    def repository(self) -> SQLiteOperationRepository:
        repository = SQLiteOperationRepository.create(self.path, STORAGE_ID)
        self.addCleanup(repository.close)
        return repository

    @cached_property
    def service(self) -> OperationRegistrationService:
        return OperationRegistrationService(self.repository)

    def snapshots(self) -> list[SLOperation]:
        base = operation()
        return [
            base,
            replace(base, state={"status": "succeeded", "retcode": 10009, "comment": ""},
                    mt5_call_started=True, http_status=204, http_body=b""),
            replace(base, state={"status": "failed", "code": "mt5_rejected", "error": "отказ",
                                 "retcode": 10016, "comment": "broker comment"}, mt5_call_started=True,
                    http_status=422, http_body=' {"error": "отказ", "code": "mt5_rejected"}\n'.encode()),
            replace(base, state={"status": "unknown", "code": "execution_unknown", "error": "no result"},
                    mt5_call_started=True, http_status=502,
                    http_body=b'{"code":"execution_unknown","error":"no result"}'),
        ]

    def assert_conflict(self, result: RegistrationResult, code: str) -> None:
        self.assertIsInstance(result, OperationConflict)
        assert isinstance(result, OperationConflict)
        status, body = to_registration_response(result)
        self.assertEqual(status, 409)
        self.assertEqual(json.loads(body)["code"], code)
        self.assertTrue(json.loads(body)["error"])

    def test_new_operation_is_committed_before_execution_is_allowed(self) -> None:
        parameters = operation().parameters
        result = self.service.register(parameters)
        self.assertIsInstance(result, RegisteredSLOperation)
        with SQLiteOperationRepository.open(self.path) as reader:
            self.assertEqual(reader.get(parameters.operation_id), operation())
        self.assert_conflict(self.service.register(parameters), "operation_pending")

    def test_repeated_requests_for_all_statuses_preserve_exact_results(self) -> None:
        for i, snapshot in enumerate[SLOperation](self.snapshots()):
            snapshot = replace(snapshot, parameters=replace(snapshot.parameters, operation_id=UUID(int=i + 1)))
            with self.subTest(status=snapshot.state["status"]):
                self.repository.insert(snapshot)
                with SQLiteOperationRepository.open(self.path) as reopened:
                    result = OperationRegistrationService(reopened).register(snapshot.parameters)
                if snapshot.state["status"] in ("succeeded", "failed"):
                    self.assertIsInstance(result, SavedOperationResult)
                    assert isinstance(result, SavedOperationResult)
                    self.assertEqual(to_registration_response(result), (snapshot.http_status, snapshot.http_body))
                else:
                    self.assert_conflict(result, f"operation_{snapshot.state['status']}")
                self.assertEqual(self.repository.get(snapshot.parameters.operation_id), snapshot)

    def test_each_changed_parameter_conflicts_before_status_handling(self) -> None:
        changes: dict[str, str | int | float] = {
            "server": "Other-Server", "login": 123, "ticket": 7003,
            "expected_position_id": 7004, "sl": 101.5, "expected_sl": 90.0,
        }
        number = 1
        for snapshot in self.snapshots():
            for name, value in changes.items():
                with self.subTest(status=snapshot.state["status"], parameter=name):
                    p = replace(snapshot.parameters, operation_id=UUID(int=number))
                    saved = replace(snapshot, parameters=p)
                    self.repository.insert(saved)
                    self.assert_conflict(self.service.register(replace(p, **{name: value})), "operation_conflict")
                    self.assertEqual(self.repository.get(p.operation_id), saved)
                    number += 1

    def test_current_storage_id_is_checked_before_both_new_and_repeated_ids(self) -> None:
        for i, snapshot in enumerate(self.snapshots(), start=1):
            snapshot = replace(snapshot, parameters=replace(snapshot.parameters, operation_id=UUID(int=i)))
            self.repository.insert(snapshot)
            self.assert_conflict(self.service.register(replace(snapshot.parameters, storage_id=UUID(int=999))),
                                 "storage_changed")
            self.assertEqual(self.repository.get(snapshot.parameters.operation_id), snapshot)
        candidate = replace(operation(99).parameters, storage_id=UUID(int=999))
        self.assert_conflict(self.service.register(candidate), "storage_changed")
        self.assertIsNone(self.repository.get(candidate.operation_id))

    def test_storage_rotation_keeps_global_id_check_separate_from_request_comparison(self) -> None:
        snapshot = self.snapshots()[1]
        self.repository.insert(snapshot)
        current = UUID(int=999)
        self.repository.replace_storage_id(STORAGE_ID, current)
        self.assert_conflict(self.service.register(snapshot.parameters), "storage_changed")
        # После проверки текущего ID сравниваются шесть параметров из ТЗ;
        # исторический ID в записи при восстановлении не переписывается.
        result = self.service.register(replace(snapshot.parameters, storage_id=current))
        self.assertEqual(result, SavedOperationResult(204, b""))
        self.assertEqual(self.repository.get(snapshot.parameters.operation_id), snapshot)

    def test_parsed_values_ignore_json_field_order_and_number_formatting(self) -> None:
        base = operation().parameters
        requests = [
            ('{"sl":100,"expected_sl":0,"account":{"server":"Broker-Demo","login":123},'
             '"expected_position_id":7002,"ticket":7002}'),
            ('{"ticket":7002,"account":{"login":123,"server":"Broker-Demo"},'
             '"expected_sl":-0.0,"expected_position_id":7002,"sl":1e2}'),
        ]

        def parsed(text: str) -> SLChangeParameters:
            request = json.loads(text)
            return replace(base, server=request["account"]["server"], login=request["account"]["login"],
                           ticket=request["ticket"], expected_position_id=request["expected_position_id"],
                           sl=request["sl"], expected_sl=request["expected_sl"])

        first = parsed(requests[0])
        self.assertIsInstance(self.service.register(first), RegisteredSLOperation)
        self.assert_conflict(self.service.register(parsed(requests[1])), "operation_pending")

    def test_registration_commit_failure_never_grants_execution(self) -> None:
        connection = self.repository._connection
        proxy = mock.Mock(wraps=connection)
        proxy.in_transaction = True

        def execute(sql: str, parameters: tuple[str, ...] | dict[str, object] = ()) -> sqlite3.Cursor:
            if sql == "COMMIT":
                raise sqlite3.OperationalError("simulated registration commit failure")
            return connection.execute(sql, parameters)

        proxy.execute.side_effect = execute
        with mock.patch.object(self.repository, "_connection", proxy), self.assertRaises(StorageError):
            self.service.register(operation().parameters)
        self.assertIsNone(self.repository.get(operation().parameters.operation_id))
        self.assertFalse(connection.in_transaction)

    def test_read_errors_are_not_conflicts_or_permission_to_execute(self) -> None:
        repository = self.repository
        with closing(sqlite3.connect(self.path, isolation_level=None)) as connection:
            connection.execute("DROP TABLE operations")
        with self.assertRaises(StorageError):
            self.service.register(operation().parameters)
        self.assertFalse(repository._connection.in_transaction)

    def test_corrupt_completed_results_are_never_reexecuted(self) -> None:
        variants = [
            replace(self.snapshots()[1], http_status=None, http_body=None),
            replace(self.snapshots()[1], http_status=200, http_body=b""),
            replace(self.snapshots()[2], http_status=None, http_body=None),
            replace(self.snapshots()[2], http_status=200),
        ]
        for i, variant in enumerate[SLOperation](variants, start=1):
            snapshot = replace(variant, parameters=replace(variant.parameters, operation_id=UUID(int=i)))
            self.repository.insert(snapshot)
            with self.subTest(snapshot=snapshot), self.assertRaises(StorageError):
                self.service.register(snapshot.parameters)
            self.assertEqual(self.repository.get(snapshot.parameters.operation_id), snapshot)

    def test_pending_marker_does_not_allow_a_repeat_to_execute(self) -> None:
        snapshot = replace(operation(), mt5_call_started=True)
        self.repository.insert(snapshot)
        self.assert_conflict(self.service.register(snapshot.parameters), "operation_pending")
        self.assertEqual(self.repository.get(snapshot.parameters.operation_id), snapshot)

    def test_identical_concurrent_requests_have_one_executor_across_connections(self) -> None:
        _ = self.repository
        parameters = operation().parameters
        barrier = threading.Barrier(8)
        send_order = mock.Mock()

        def attempt(_: int) -> RegistrationResult:
            with SQLiteOperationRepository.open(self.path) as repository:
                barrier.wait(timeout=10)
                result = OperationRegistrationService(repository).register(parameters)
                if isinstance(result, RegisteredSLOperation):
                    # Имитирует будущий обработчик: MT5 вызывается только владельцем
                    # и только после доступной другим соединениям фиксации pending.
                    with SQLiteOperationRepository.open(self.path) as reader:
                        self.assertEqual(reader.get(parameters.operation_id), operation())
                    send_order()
                return result

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(attempt, range(8)))
        self.assertEqual(sum(isinstance(r, RegisteredSLOperation) for r in results), 1)
        for result in results:
            if not isinstance(result, RegisteredSLOperation):
                self.assert_conflict(result, "operation_pending")
        send_order.assert_called_once_with()

    def test_different_concurrent_requests_conflict_without_overwriting_winner(self) -> None:
        _ = self.repository
        barrier = threading.Barrier(6)

        def attempt(number: int) -> tuple[SLChangeParameters, RegistrationResult]:
            parameters = replace(operation().parameters, sl=100.0 + number)
            with SQLiteOperationRepository.open(self.path) as repository:
                barrier.wait(timeout=10)
                return parameters, OperationRegistrationService(repository).register(parameters)

        with ThreadPoolExecutor(max_workers=6) as executor:
            results = list(executor.map(attempt, range(6)))
        winners = [parameters for parameters, result in results if isinstance(result, RegisteredSLOperation)]
        self.assertEqual(len(winners), 1)
        self.assertEqual(self.repository.get(winners[0].operation_id), SLOperation(winners[0], {"status": "pending"}))
        for _, result in results:
            if not isinstance(result, RegisteredSLOperation):
                self.assert_conflict(result, "operation_conflict")
