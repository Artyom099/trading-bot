from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, fields
from pathlib import Path
from types import TracebackType
from typing import Any, Self, get_args
from uuid import UUID

from mt5_adapter.model.enums import OperationStatus
from mt5_adapter.model.operation import (
    OperationRegistration,
    OperationState,
    SLChangeParameters,
    SLOperation,
)

from .converter import to_model_operation, to_repo_operation, to_repo_state
from .model import RepoSLOperation
from .schema import SCHEMA, SCHEMA_VERSION


class StorageError(RuntimeError):
    """Ошибка схемы, чтения или фиксации SQLite; не означает отсутствие операции."""


class OperationAlreadyExistsError(StorageError):
    """operation_id уже занят; сохранённая запись не изменена."""


class OperationNotFoundError(StorageError):
    """Попытка обновить незарегистрированную операцию."""


class StorageChangedError(StorageError):
    """Запрос относится к другому хранилищу; операция не регистрируется."""


class SQLiteOperationRepository:
    """Короткие транзакции SQLite без блокировки MT5 и внешних вызовов.

    Использовать create/open; создание UUID и порядок исполнения операций
    определяются вызывающим слоем. Репозиторий не удаляет записи автоматически.
    """

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection
        self._lock = threading.Lock()

    @classmethod
    def create(cls, path: Path, storage_id: UUID) -> Self:
        """Создать новую БД с переданным ID; существующий файл не заменяется."""
        storage_id = _storage_uuid(storage_id)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch(mode=0o600, exist_ok=False)
        except OSError as err:
            raise StorageError(
                f"cannot create operation storage {path}: {err}"
            ) from err
        repo = cls(_connect(path))
        try:
            with repo._transaction() as connection:
                for statement in SCHEMA:
                    connection.execute(statement)
                connection.execute(
                    "INSERT INTO storage_metadata VALUES (1, ?)", (str(storage_id),)
                )
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        except BaseException as err:
            repo.close()
            if isinstance(err, sqlite3.Error):
                raise StorageError(
                    f"cannot initialize operation storage: {err}"
                ) from err
            raise
        return repo

    @classmethod
    def open(cls, path: Path) -> Self:
        """Открыть существующую БД без создания или исправления таблиц."""
        repo = cls(_connect(path, configure=False))
        try:
            repo._verify_schema()
            repo.get_storage_id()
            _configure_connection(repo._connection)
        except BaseException:
            repo.close()
            raise
        return repo

    def get_storage_id(self) -> UUID:
        with self._lock:
            try:
                return _read_storage_id(self._connection)
            except sqlite3.Error as err:
                raise StorageError(f"cannot read storage metadata: {err}") from err

    def replace_storage_id(self, expected: UUID, replacement: UUID) -> None:
        """Явная смена метаданных при остановленном адаптере; журнал сохраняется."""
        expected, replacement = _storage_uuid(expected), _storage_uuid(replacement)
        if replacement == expected:
            raise ValueError("replacement storage_id must differ from current ID")
        try:
            with self._transaction() as connection:
                if _read_storage_id(connection) != expected:
                    raise StorageError("storage_id changed before replacement")
                cursor = connection.execute(
                    "UPDATE storage_metadata SET storage_id = ? WHERE singleton = 1 AND storage_id = ?",
                    (str(replacement), str(expected)),
                )
                if cursor.rowcount != 1:
                    raise StorageError("storage_id changed before replacement")
        except sqlite3.Error as err:
            raise StorageError(f"cannot replace storage_id: {err}") from err

    def insert(self, operation: SLOperation) -> None:
        row = to_repo_operation(operation)
        try:
            with self._transaction() as connection:
                _insert_row(connection, row)
        except sqlite3.IntegrityError as err:
            if err.sqlite_errorcode in (
                sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY,
                sqlite3.SQLITE_CONSTRAINT_UNIQUE,
            ):
                raise OperationAlreadyExistsError(
                    f"operation {row.operation_id} already exists"
                ) from err
            raise StorageError(f"cannot insert operation: {err}") from err
        except sqlite3.Error as err:
            raise StorageError(f"cannot insert operation: {err}") from err

    def register(self, parameters: SLChangeParameters) -> OperationRegistration:
        candidate = SLOperation(parameters=parameters, state={"status": "pending"})
        row = to_repo_operation(candidate)
        try:
            with self._transaction() as connection:
                if _read_storage_id(connection) != parameters.storage_id:
                    raise StorageChangedError("request storage_id differs from current storage")

                stored = connection.execute(
                    "SELECT * FROM operations WHERE operation_id = ?", (str(parameters.operation_id),),
                ).fetchone()
                if stored is not None:
                    operation = _to_model(stored)
                    kind = "repeated" if _request_key(operation.parameters) == _request_key(parameters) else "conflict"
                    return OperationRegistration(kind, operation)
                    
                _insert_row(connection, row)

                return OperationRegistration("created", candidate)
        except sqlite3.Error as err:
            raise StorageError(f"cannot register operation: {err}") from err

    def get(self, operation_id: UUID) -> SLOperation | None:
        return self.get_with_storage_id(operation_id)[1]

    def get_with_storage_id(self, operation_id: UUID) -> tuple[UUID, SLOperation | None]:
        """ID хранилища и операция читаются из одного снимка SQLite."""
        try:
            with self._transaction(write=False) as connection:
                storage_id = _read_storage_id(connection)
                row = connection.execute(
                    "SELECT * FROM operations WHERE operation_id = ?",
                    (str(operation_id),),
                ).fetchone()
                return storage_id, None if row is None else _to_model(row)
        except sqlite3.Error as err:
            raise StorageError(f"cannot read operation: {err}") from err

    def list_by_status(self, status: OperationStatus) -> list[SLOperation]:
        if status not in get_args(OperationStatus):
            raise ValueError(f"invalid operation status: {status!r}")
        try:
            with self._transaction(write=False) as connection:
                _read_storage_id(connection)
                rows = connection.execute(
                    "SELECT * FROM operations WHERE status = ? ORDER BY operation_id",
                    (status,), # кортеж с одним элементом
                ).fetchall()
                return [_to_model(row) for row in rows]
        except sqlite3.Error as err:
            raise StorageError(f"cannot list operations: {err}") from err

    def update_state(
        self,
        operation_id: UUID,
        state: OperationState,
        *,
        mt5_call_started: bool,
        http_status: int | None,
        http_body: bytes | None,
    ) -> None:
        """Сохранить статус, маркер MT5 и HTTP-результат одной транзакцией.

        Исходные параметры запроса неизменяемы; отсутствующая запись не создаётся.
        """
        row = to_repo_state(
            state,
            mt5_call_started=mt5_call_started,
            http_status=http_status,
            http_body=http_body,
        )
        try:
            with self._transaction() as connection:
                cursor = connection.execute(
                    """UPDATE operations SET status = :status, code = :code, error = :error,
                        retcode = :retcode, comment = :comment, mt5_call_started = :mt5_call_started,
                        http_status = :http_status, http_body = :http_body
                    WHERE operation_id = :operation_id""",
                    {**asdict(row), "operation_id": str(operation_id)},
                )
                if cursor.rowcount != 1:
                    raise OperationNotFoundError(
                        f"operation {operation_id} does not exist"
                    )
        except sqlite3.Error as err:
            raise StorageError(f"cannot update operation: {err}") from err

    @contextmanager
    def _transaction(self, *, write: bool = True) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                self._connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield self._connection
                self._connection.execute("COMMIT")
            except BaseException:
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise

    def _verify_schema(self) -> None:
        try:
            if (
                self._connection.execute("PRAGMA user_version").fetchone()[0]
                != SCHEMA_VERSION
            ):
                raise StorageError("unsupported operation storage schema version")
            columns = self._connection.execute(
                "PRAGMA table_info(operations)"
            ).fetchall()
            if {column["name"] for column in columns} != {
                field.name for field in fields(RepoSLOperation)
            }:
                raise StorageError("operation storage schema is incomplete")
            if [
                (column["name"], column["pk"]) for column in columns if column["pk"]
            ] != [("operation_id", 1)]:
                raise StorageError("operation_id must be the primary key")
            if self._connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise StorageError("operation storage integrity check failed")
        except sqlite3.Error as err:
            raise StorageError(f"cannot verify operation storage: {err}") from err

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None:
        self.close()


def _connect(path: Path, *, configure: bool = True) -> sqlite3.Connection:
    connection: sqlite3.Connection | None = None
    try:
        # mode=rw не подменяет отсутствующий журнал новым пустым файлом.
        connection = sqlite3.connect(
            path.resolve().as_uri() + "?mode=rw",
            uri=True,
            timeout=5,
            isolation_level=None,
            check_same_thread=False,
        )
        connection.row_factory = sqlite3.Row
        if configure:
            _configure_connection(connection)
        return connection
    except BaseException as err:
        if connection is not None:
            connection.close()
        if isinstance(err, (sqlite3.Error, OSError)):
            raise StorageError(f"cannot open operation storage {path}: {err}") from err
        raise


def _configure_connection(connection: sqlite3.Connection) -> None:
    try:
        if connection.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
            raise StorageError("operation storage requires WAL journal mode")
        connection.execute("PRAGMA synchronous=FULL")
    except sqlite3.Error as err:
        raise StorageError(f"cannot configure operation storage: {err}") from err


def _insert_row(connection: sqlite3.Connection, row: RepoSLOperation) -> None:
    connection.execute(
        """INSERT INTO operations (
            operation_id, storage_id, account_server, account_login, ticket, expected_position_id,
            sl, expected_sl, status, code, error, retcode, comment, mt5_call_started, http_status, http_body
        ) VALUES (
            :operation_id, :storage_id, :account_server, :account_login, :ticket, :expected_position_id,
            :sl, :expected_sl, :status, :code, :error, :retcode, :comment,
            :mt5_call_started, :http_status, :http_body
        )""",
        asdict(row),
    )


def _request_key(parameters: SLChangeParameters) -> tuple[str, int, int, int, float, float]:
    return (
        parameters.server,
        parameters.login,
        parameters.ticket,
        parameters.expected_position_id,
        parameters.sl,
        parameters.expected_sl,
    )


def _storage_uuid(value: object) -> UUID:
    if not isinstance(value, UUID):
        raise TypeError("storage_id must be UUID")
    return value


def _read_storage_id(connection: sqlite3.Connection) -> UUID:
    try:
        rows = connection.execute("SELECT singleton, storage_id FROM storage_metadata").fetchall()
        if len(rows) != 1 or rows[0]["singleton"] != 1:
            raise StorageError("storage metadata must contain exactly one storage_id")
        return UUID(rows[0]["storage_id"])
    except (ValueError, TypeError, AttributeError) as err:
        raise StorageError(f"invalid storage metadata: {err}") from err


def _to_model(row: sqlite3.Row) -> SLOperation:
    try:
        return to_model_operation(RepoSLOperation(**dict[str, Any](row)))
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as err:
        raise StorageError(f"invalid stored operation: {err}") from err
