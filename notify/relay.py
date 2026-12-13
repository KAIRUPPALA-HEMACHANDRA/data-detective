"""Minimal webhook relay; never exposes a token in config or HTTP logs.

Alertmanager calls POST /alerts on the internal Compose network. Configuration
comes from DD_TELEGRAM_BOT_TOKEN and DD_TELEGRAM_CHAT_ID in the notifier container.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import sys
from typing import Any

import httpx

MAX_BODY = 512 * 1024


def format_alert(payload: dict[str, Any]) -> str:
    """Plain text prevents arbitrary label HTML/Markdown injection."""
    status = str(payload.get('status', 'unknown')).upper()
    lines = [f'Data Detective alerts — {status}']
    for alert in payload.get('alerts', [])[:10]:
        if not isinstance(alert, dict):
            continue
        labels = alert.get('labels') or {}
        ann = alert.get('annotations') or {}
        name = str(labels.get('alertname', 'Unnamed alert'))[:120]
        location = str(labels.get('location', 'pipeline'))[:60]
        summary = str(ann.get('summary', ''))[:400]
        lines.append(f'• {name} ({location}): {summary}')
    return '\n'.join(lines)[:4000]


def send_telegram(text: str, token: str, chat_id: str,
                  client: httpx.Client | None = None) -> None:
    if not token or not chat_id:
        raise ValueError('Telegram bot token and chat ID are required')
    # Limit token exposure to outbound POST URL; never print/request-log URL.
    url = f'https://api.telegram.org/bot{token}/sendMessage'
    data = {'chat_id': chat_id, 'text': text, 'disable_web_page_preview': True}
    if client is None:
        with httpx.Client(timeout=10) as owned:
            response = owned.post(url, json=data)
    else:
        response = client.post(url, json=data)
    response.raise_for_status()
    reply = response.json()
    if not reply.get('ok'):
        raise ValueError('Telegram API did not confirm delivery')


class RelayHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args):
        # Do not log request headers or secrets.
        print('Telegram relay:', fmt % args, flush=True)

    def respond(self, status: int, body: dict):
        raw = json.dumps(body).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == '/health':
            return self.respond(200, {'status': 'ok', 'telegram_configured': bool(
                os.getenv('DD_TELEGRAM_BOT_TOKEN') and os.getenv('DD_TELEGRAM_CHAT_ID'))})
        return self.respond(404, {'error': 'not found'})

    def do_POST(self):
        if self.path != '/alerts':
            return self.respond(404, {'error': 'not found'})
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= MAX_BODY:
                return self.respond(413, {'error': 'invalid payload size'})
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict) or not isinstance(payload.get('alerts'), list):
                return self.respond(400, {'error': 'invalid alert payload'})
            message = format_alert(payload)
            token = os.getenv('DD_TELEGRAM_BOT_TOKEN', '')
            chat_id = os.getenv('DD_TELEGRAM_CHAT_ID', '')
            if not token or not chat_id:
                # Alertmanager still works locally; user must explicitly configure Telegram.
                print(f'TELEGRAM NOT CONFIGURED — alert received: {message}', flush=True)
                return self.respond(200, {'status': 'received_not_sent', 'telegram_configured': False})
            try:
                send_telegram(message, token, chat_id)
            except Exception as exc:
                # Redact any exception text containing bot URL/token.
                print(f'TELEGRAM DELIVERY FAILED ({type(exc).__name__})', file=sys.stderr, flush=True)
                return self.respond(503, {'error': 'Telegram delivery failed'})
            print('TELEGRAM ALERT DELIVERED', flush=True)
            return self.respond(200, {'status': 'sent'})
        except (ValueError, json.JSONDecodeError):
            return self.respond(400, {'error': 'invalid request'})


def main():
    port = int(os.getenv('DD_NOTIFIER_PORT', '8080'))
    print(f'Telegram webhook relay listening on {port}; configured='
          f'{bool(os.getenv("DD_TELEGRAM_BOT_TOKEN") and os.getenv("DD_TELEGRAM_CHAT_ID"))}',
          flush=True)
    ThreadingHTTPServer(('0.0.0.0', port), RelayHandler).serve_forever()


if __name__ == '__main__':
    main()
