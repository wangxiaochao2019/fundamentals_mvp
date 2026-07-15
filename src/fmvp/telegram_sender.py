from pathlib import Path
import os
import urllib.parse
import urllib.request


MESSAGE_PATH = Path("data/marts/investor_daily_message.txt")


def load_message() -> str:
    if not MESSAGE_PATH.exists():
        return ""
    return MESSAGE_PATH.read_text(encoding="utf-8")


def send_telegram_message(text: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token:
        print("[telegram-send] missing env TELEGRAM_BOT_TOKEN")
        return False
    if not chat_id:
        print("[telegram-send] missing env TELEGRAM_CHAT_ID")
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true",
    }).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=data, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            print(body)
        print("[telegram-send] sent")
        return True
    except Exception as e:
        print(f"[telegram-send] failed: {e}")
        return False


def telegram_send(send: bool = False) -> None:
    text = load_message()
    if not text:
        print("[telegram-send] message file not found or empty: data/marts/investor_daily_message.txt")
        print("[telegram-send] please run: PYTHONPATH=src ./.venv/bin/python -m fmvp.cli portfolio-daily 600519 000333 600900")
        return
    if not send:
        print("[DRY RUN] 未发送")
        print("[telegram-send] target=Telegram Bot API")
        print("=" * 40)
        print(text)
        print("=" * 40)
        return

    print("[telegram-send] --send enabled")
    send_telegram_message(text)
