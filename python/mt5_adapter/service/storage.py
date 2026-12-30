from pathlib import Path
from uuid import UUID, uuid4

from mt5_adapter.repository.operations import SQLiteOperationRepository, StorageError


def open_operation_storage(path: Path) -> SQLiteOperationRepository:
    """UUID назначается только новому файлу, не при ошибке чтения существующего."""
    try:
        path.stat()
    except FileNotFoundError:
        try:
            return SQLiteOperationRepository.create(path, uuid4())
        except StorageError as err:
            # Другой процесс мог создать файл после stat; его ID не заменяется.
            if not isinstance(err.__cause__, FileExistsError):
                raise
    except OSError as err:
        raise StorageError(f"cannot inspect operation storage {path}: {err}") from err
    return SQLiteOperationRepository.open(path)


def rotate_storage_identity(path: Path) -> tuple[UUID, UUID]:
    """Выполняется оператором после остановки адаптера и восстановления/замены БД."""
    with SQLiteOperationRepository.open(path) as repository:
        previous = repository.get_storage_id()
        replacement = uuid4()
        while replacement == previous:
            replacement = uuid4()
        repository.replace_storage_id(previous, replacement)
        return previous, replacement
