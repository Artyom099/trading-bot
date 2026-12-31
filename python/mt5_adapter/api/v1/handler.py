from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler
from typing import Any

from mt5_adapter.api.converter.order import parse_order
from mt5_adapter.api.converter.position import to_positions_response
from mt5_adapter.api.converter.trading import (
    order_http_status,
    to_health_response,
    to_order_response,
)
from mt5_adapter.model.errors import AccountModeNotAllowedError, MT5UnavailableError
from mt5_adapter.model.trading import OrderResult
from mt5_adapter.service.trading import TradingService

log = logging.getLogger("mt5-adapter")


def new_handler(service: TradingService) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            log.info("%s - %s", self.address_string(), format % args)

        def do_GET(self) -> None:
            if self.path == "/v1/positions":
                try:
                    payload = to_positions_response(service.positions())
                except AccountModeNotAllowedError as err:
                    self._json(403, {"code": "account_mode_not_allowed", "error": str(err)})
                except MT5UnavailableError as err:
                    self._json(503, {"code": "mt5_unavailable", "error": str(err)})
                except Exception as err:
                    log.exception("positions read failed")
                    self._json(500, {"code": "internal_error", "error": f"internal error: {err}"})
                else:
                    self._json(200, payload)
                return

            if self.path != "/health":
                self._json(404, {"error": "not found"})
                return
            try:
                payload = to_health_response(service.health())
            except Exception as err:
                # Ошибка терминала должна возвращаться клиенту в HTTP-ответе.
                log.exception("health check failed")
                self._json(500, {"status": "error", "code": "internal_error", "error": f"internal error: {err}"})
                return

            self._json(200, payload)

        def do_POST(self) -> None:
            if self.path != "/v1/orders":
                self._json(404, {"error": "not found"})
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 0:
                    raise ValueError("Content-Length must be non-negative")
                body = json.loads(self.rfile.read(length))
                order = parse_order(body)
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as err:
                self._json(400, to_order_response(OrderResult(
                    ok=False,
                    mode=service.mode,
                    outcome="rejected",
                    code="invalid_request",
                    error=f"invalid body: {err}",
                )))
                return

            try:
                result = service.open_order(order)
            except Exception as err:
                # HTTP-слой не может доказать, что исключение случилось до изменяющего вызова.
                log.exception("open_order execution result is unavailable")
                live = service.mode == "live"
                self._json(502 if live else 500, to_order_response(OrderResult(
                    ok=False,
                    mode=service.mode,
                    outcome="unknown" if live else "rejected",
                    code="execution_unknown" if live else "internal_error",
                    error=f"execution result unavailable: {err}",
                )))
                return

            self._json(order_http_status(result), to_order_response(result))

        def _json(self, status: int, payload: Mapping[str, object]) -> None:
            body = json.dumps(dict[str, object](payload)).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler
