"""Поддерживает прямой запуск файла и python -m mt5_adapter.main."""

import sys
from pathlib import Path


def main() -> None:
    if not __package__:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from mt5_adapter.app.application import main as run

    run()


if __name__ == "__main__":
    main()
