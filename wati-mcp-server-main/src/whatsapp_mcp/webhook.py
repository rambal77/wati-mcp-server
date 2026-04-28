"""
Webhook server for receiving inbound WhatsApp messages from WATI.

Set the WATI_WEBHOOK_PORT environment variable (default 8765) and point
your WATI webhook URL at http://<host>:<port>/webhook.

Incoming events are stored in memory (capped at WEBHOOK_MAX_EVENTS) and
retrievable via the ``get_incoming_messages`` MCP tool.
"""

import json
import logging
import os
import threading
from collections import deque
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Deque, Dict, List

logger = logging.getLogger("wati_webhook")

WEBHOOK_PORT = int(os.environ.get("WATI_WEBHOOK_PORT", "8765"))
WEBHOOK_MAX_EVENTS = int(os.environ.get("WATI_WEBHOOK_MAX_EVENTS", "200"))

# Thread-safe deque of raw event dicts (newest at right)
_events: Deque[Dict[str, Any]] = deque(maxlen=WEBHOOK_MAX_EVENTS)
_lock = threading.Lock()


def get_events(limit: int = 20) -> List[Dict[str, Any]]:
    """Return the most-recent ``limit`` events (newest first)."""
    with _lock:
        items = list(_events)
    return list(reversed(items))[:limit]


def clear_events() -> int:
    """Clear the in-memory event store. Returns number of events removed."""
    with _lock:
        count = len(_events)
        _events.clear()
    return count


class _WebhookHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:  # silence default access log
        logger.debug(fmt % args)

    def do_POST(self) -> None:
        if self.path != "/webhook":
            self.send_response(404)
            self.end_headers()
            return

        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)

        try:
            payload: Dict[str, Any] = json.loads(body)
        except json.JSONDecodeError:
            logger.warning("Received non-JSON webhook payload")
            self.send_response(400)
            self.end_headers()
            return

        with _lock:
            _events.append(payload)

        logger.debug("Webhook event stored: %s", json.dumps(payload)[:200])
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    def do_GET(self) -> None:
        if self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            with _lock:
                count = len(_events)
            self.wfile.write(json.dumps({"status": "ok", "event_count": count}).encode())
        else:
            self.send_response(404)
            self.end_headers()


def start_webhook_server(port: int = WEBHOOK_PORT) -> HTTPServer:
    """Start the webhook HTTP server in a daemon thread. Returns the server instance."""
    server = HTTPServer(("", port), _WebhookHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    logger.info("Webhook server listening on port %d", port)
    return server


def run_standalone() -> None:
    """Entry point for running the webhook server as a standalone process."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    server = start_webhook_server()
    logger.info("Webhook server running. POST events to http://localhost:%d/webhook", WEBHOOK_PORT)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    run_standalone()
