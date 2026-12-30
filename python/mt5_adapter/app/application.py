"""HTTP adapter: trader -> MetaTrader 5. Live orders need Windows + a running MT5 terminal."""

from __future__ import annotations

import logging
from http.server import ThreadingHTTPServer

from mt5_adapter.app.di import Dependencies
from mt5_adapter.config.env import load_config

log = logging.getLogger("mt5-adapter")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = load_config()
    dependencies = Dependencies(config)
    try:
        dependencies.terminal.connect()
        server = ThreadingHTTPServer((config.host, config.port), dependencies.handler)
        log.info("mt5 adapter listening on http://%s:%s live=%s", config.host, config.port, dependencies.terminal.live)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
    finally:
        dependencies.terminal.shutdown()
