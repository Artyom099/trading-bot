from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler
from typing import Any

from mt5_adapter.api.converter.order import parse_order
from mt5_adapter.api.converter.trading import to_health_response, to_order_response
from mt5_adapter.service.trading import TradingService

log = logging.getLogger("mt5-adapter")


def new_handler(service: TradingService) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            log.info("%s - %s", self.address_string(), format % args)

        def do_GET(self) -> None:
            if self.path != "/health":
                self._json(404, {"error": "not found"})
                return
            try:
                payload = to_health_response(service.health())
            except Exception as err:
                # Ошибка терминала должна возвращаться клиенту в HTTP-ответе.
                log.exception("health check failed")
                self._json(500, {"status": "error", "error": f"internal error: {err}"})
                return

            self._json(200, payload)

        def do_POST(self) -> None:
            if self.path != "/v1/orders":
                self._json(404, {"error": "not found"})
                return

            length = int(self.headers.get("Content-Length", "0"))
            try:
                body = json.loads(self.rfile.read(length))
                order = parse_order(body)
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as err:
                self._json(400, {"code": "invalid_request", "error": f"invalid body: {err}"})
                return

            try:
                result = service.open_order(order)
            except Exception as err:
                # Trader получает причину ошибки в HTTP-ответе.
                log.exception("send_order failed")
                self._json(502, {"ok": False, "error": f"internal error: {err}"})
                return

            if result.code == "unsupported_filling_mode":
                status = 422
            elif result.code == "mt5_unavailable":
                status = 503
            else:
                status = 200 if result.ok else 502
            self._json(status, to_order_response(result))

        def _json(self, status: int, payload: Mapping[str, object]) -> None:
            body = json.dumps(dict[str, object](payload)).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler
