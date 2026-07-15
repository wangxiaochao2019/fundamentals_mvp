from pathlib import Path
import subprocess


MESSAGE_PATH = Path("data/marts/investor_daily_message.txt")


def load_daily_message() -> str:
    if not MESSAGE_PATH.exists():
        return ""
    return MESSAGE_PATH.read_text(encoding="utf-8")


def print_send_preview(target: str, text: str) -> None:
    print("[DRY RUN] 未发送")
    print(f"[daily-send] target={target}")
    print("=" * 40)
    print(text)
    print("=" * 40)


def send_via_openclaw(target: str, text: str) -> bool:
    """
    通过 OpenClaw 发送 Telegram 日报。
    v1 要求：
    - 不写 token
    - 不重试
    - 失败直接返回 False
    """
    cmd = ["openclaw", "send", target]
    try:
        result = subprocess.run(
            cmd,
            input=text,
            text=True,
            capture_output=True,
            check=False,
        )
        if result.stdout:
            print(result.stdout)
        if result.stderr:
            print(result.stderr)
        if result.returncode != 0:
            print(f"[daily-send] send failed, returncode={result.returncode}")
            return False
        print("[daily-send] sent")
        return True
    except FileNotFoundError:
        print("[daily-send] openclaw not found")
        return False
    except Exception as e:
        print(f"[daily-send] send error: {e}")
        return False


def daily_send(target: str, send: bool) -> None:
    text = load_daily_message()
    if not text:
        print("[daily-send] message file not found or empty: data/marts/investor_daily_message.txt")
        print("[daily-send] please run: PYTHONPATH=src ./.venv/bin/python -m fmvp.cli portfolio-daily 600519 000333 600900")
        return
    if not send:
        print_send_preview(target, text)
        return
    print("[daily-send] --send enabled")
    print(f"[daily-send] target={target}")
    ok = send_via_openclaw(target, text)
    if not ok:
        print("[daily-send] not sent")
