"""FANTASY — Python (discord.py v2) 디스코드 RPG 봇 진입점.

실행 방법:
  pip install -r requirements.txt
  python main.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent


def load_dotenv_file(env_path: Path) -> None:
    """간단한 .env 로더 (python-dotenv 미설치 환경에서도 동작)."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def main() -> int:
    load_dotenv_file(ROOT_DIR / ".env")
    load_dotenv_file(ROOT_DIR / "bot" / ".env")

    token = os.environ.get("DISCORD_TOKEN", "").strip()
    if not token or token.startswith("YOUR_") or token.startswith("MY_"):
        print(
            "[오류] DISCORD_TOKEN 환경 변수가 설정되지 않았습니다. (.env 또는 시스템 시크릿 확인)",
            file=sys.stderr,
        )
        return 1

    try:
        from pybot.bot import FantasyRpgBot
    except ImportError as err:
        print(
            f"[오류] 필수 패키지가 없습니다 ({err}). `pip install -r requirements.txt`를 실행해 주세요.",
            file=sys.stderr,
        )
        return 1

    bot = FantasyRpgBot()
    bot.run(token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
