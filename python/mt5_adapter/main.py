"""Поддерживает прямой запуск файла и python -m mt5_adapter.main."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path


def main(argv: Sequence[str] | None = None) -> None:
    if not __package__:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    parser = argparse.ArgumentParser(description="MT5 HTTP adapter")
    parser.add_argument(
        "--rotate-storage-id", 
        action="store_true",
        help="replace storage_id after DB restore/replacement; stop the adapter first",
    )
    arguments = parser.parse_args(argv)
    if arguments.rotate_storage_id:
        from mt5_adapter.app.maintenance import rotate_storage_id

        rotate_storage_id()
        return
    from mt5_adapter.app.application import main as run

    run()


if __name__ == "__main__":
    main()
