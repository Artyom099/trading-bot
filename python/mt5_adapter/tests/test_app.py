from __future__ import annotations

import runpy
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mt5_adapter.app import application
from mt5_adapter.app.di import Dependencies
from mt5_adapter.config.env import Config
from mt5_adapter.repository.operations import StorageError


class ApplicationTest(unittest.TestCase):
    def config(self) -> Config:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Config("127.0.0.1", 8080, "demo", Path(directory.name) / "operations.sqlite3")

    def test_composition_opens_storage_without_connecting_terminal(self) -> None:
        with mock.patch("mt5_adapter.app.di.Terminal") as terminal:
            dependencies = Dependencies(self.config())
            self.addCleanup(dependencies.close)
            terminal.assert_called_once_with("demo")
            terminal.return_value.connect.assert_not_called()
            self.assertIsNotNone(dependencies.handler)
            self.assertEqual(dependencies.operation_repository.get_storage_id().version, 4)

    def test_health_uses_real_storage_and_cannot_hide_its_read_failure(self) -> None:
        with mock.patch("mt5_adapter.app.di.Terminal") as terminal:
            terminal.return_value.account.return_value = None
            terminal.return_value.live = False
            dependencies = Dependencies(self.config())
            self.addCleanup(dependencies.close)
            self.assertEqual(dependencies.service.health().storage_id, dependencies.operation_repository.get_storage_id())
            dependencies.operation_repository.close()
            with self.assertRaises(StorageError):
                dependencies.service.health()

    def test_server_interrupt_closes_server_and_terminal(self) -> None:
        with (
            mock.patch.object(application, "load_config", return_value=self.config()),
            mock.patch.object(application, "Dependencies") as dependencies,
            mock.patch.object(application, "ThreadingHTTPServer") as server,
        ):
            server.return_value.serve_forever.side_effect = KeyboardInterrupt
            application.main()
            dependencies.return_value.terminal.connect.assert_called_once_with()
            dependencies.return_value.close.assert_called_once_with()
            server.assert_called_once_with(("127.0.0.1", 8080), dependencies.return_value.handler)
            server.return_value.server_close.assert_called_once_with()

    def test_server_start_failure_still_shuts_down_terminal(self) -> None:
        with (
            mock.patch.object(application, "load_config", return_value=self.config()),
            mock.patch.object(application, "Dependencies") as dependencies,
            mock.patch.object(application, "ThreadingHTTPServer", side_effect=OSError("port unavailable")),
        ):
            with self.assertRaises(OSError):
                application.main()
            dependencies.return_value.close.assert_called_once_with()

    def test_both_entry_files_use_same_application(self) -> None:
        root = Path(__file__).resolve().parents[1]
        for name in ("main.py", "app.py"):
            with (self.subTest(entry=name), mock.patch.object(application, "main") as main,
                  mock.patch("sys.argv", [name])):
                runpy.run_path(str(root / name), run_name="__main__")
                main.assert_called_once_with()
