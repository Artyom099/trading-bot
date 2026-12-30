from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mt5_adapter.config.env import load_config


class ConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        environment = mock.patch.dict(os.environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config_dir = Path(directory.name).resolve()

    def test_defaults_without_creating_storage(self) -> None:
        config = load_config(self.config_dir)
        self.assertEqual((config.host, config.port, config.allowed_account_mode), ("127.0.0.1", 8080, "demo"))
        self.assertEqual(config.sqlite_path, self.config_dir / "data/mt5-adapter-operations.sqlite3")
        self.assertFalse(config.sqlite_path.parent.exists())

    def test_empty_path_uses_default(self) -> None:
        os.environ["MT5_ADAPTER_SQLITE_PATH"] = ""
        self.assertEqual(load_config(self.config_dir).sqlite_path, self.config_dir / "data/mt5-adapter-operations.sqlite3")

    def test_dotenv_relative_path_and_environment_priority(self) -> None:
        (self.config_dir / ".env").write_text(
            "MT5_ADAPTER_HOST=0.0.0.0\nMT5_ADAPTER_PORT=9090\n"
            "MT5_ALLOWED_ACCOUNT_MODE=real\nMT5_ADAPTER_SQLITE_PATH=data/from-file.sqlite3\n",
            encoding="utf-8",
        )
        config = load_config(self.config_dir)
        self.assertEqual((config.host, config.port, config.allowed_account_mode), ("0.0.0.0", 9090, "real"))
        self.assertEqual(config.sqlite_path, self.config_dir / "data/from-file.sqlite3")
        absolute = self.config_dir / "from-process.sqlite3"
        os.environ["MT5_ADAPTER_SQLITE_PATH"] = str(absolute)
        os.environ["MT5_ALLOWED_ACCOUNT_MODE"] = " DEMO "
        self.assertEqual(load_config(self.config_dir).sqlite_path, absolute)
        self.assertEqual(load_config(self.config_dir).allowed_account_mode, "demo")

    def test_relative_path_does_not_depend_on_working_directory(self) -> None:
        with tempfile.TemporaryDirectory() as other, mock.patch("os.getcwd", return_value=other):
            os.environ["MT5_ADAPTER_SQLITE_PATH"] = "data/with spaces.sqlite3"
            self.assertEqual(load_config(self.config_dir).sqlite_path, self.config_dir / "data/with spaces.sqlite3")

    def test_invalid_sqlite_paths(self) -> None:
        for value in (" \t ", ":memory:", "file:operations.sqlite3?mode=memory&cache=shared"):
            with self.subTest(value=value):
                os.environ["MT5_ADAPTER_SQLITE_PATH"] = value
                with self.assertRaisesRegex(ValueError, "MT5_ADAPTER_SQLITE_PATH"):
                    load_config(self.config_dir)


if __name__ == "__main__":
    unittest.main()
