"""Explicit opt-in Telegram test; does not print tokens or chat IDs."""
import os
from notify.relay import send_telegram


def main():
    token = os.getenv('DD_TELEGRAM_BOT_TOKEN', '').strip()
    chat = os.getenv('DD_TELEGRAM_CHAT_ID', '').strip()
    if not token or not chat:
        raise SystemExit('Telegram is not configured. Set DD_TELEGRAM_BOT_TOKEN and DD_TELEGRAM_CHAT_ID in .env.')
    try:
        send_telegram('Data Detective: Telegram notification test succeeded.', token, chat)
    except Exception as exc:
        # httpx exception messages can contain the token-bearing request URL.
        raise SystemExit(f'Telegram test failed ({type(exc).__name__}); check bot/chat config. Do not share full tracebacks.')
    print('Telegram API acknowledged the test message.')


if __name__ == '__main__':
    main()
