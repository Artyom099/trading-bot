from mt5_adapter.config.env import load_config
from mt5_adapter.service.storage import rotate_storage_identity


def rotate_storage_id() -> None:
    config = load_config()
    previous, replacement = rotate_storage_identity(config.sqlite_path)
    print(f"storage_id: {previous} -> {replacement}")
