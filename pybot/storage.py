"""에테르 연대기 — 계정당 2슬롯 + 전 서버 유일 히든 소유권 JSON 저장소."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from .game_data import MAX_CHARACTER_SLOTS

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PLAYERS_FILE = DATA_DIR / "players.json"
GLOBAL_FILE = DATA_DIR / "global.json"

_lock = threading.RLock()
_accounts: dict[str, dict[str, Any]] = {}
_global: dict[str, Any] = {"hiddenOwners": {}}


def _ensure_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def _normalize_account(raw: dict[str, Any]) -> dict[str, Any]:
    # 구버전 단일 캐릭터 JSON 자동 마이그레이션
    if "slots" in raw and isinstance(raw["slots"], list):
        slots = [raw["slots"][i] if i < len(raw["slots"]) else None for i in range(MAX_CHARACTER_SLOTS)]
        active = raw.get("activeSlot", 0)
        if active not in (0, 1):
            active = 0
        return {"activeSlot": active, "slots": slots}
    return {"activeSlot": 0, "slots": [raw, None]}


def load_data() -> None:
    global _accounts, _global
    with _lock:
        _ensure_dir()
        if PLAYERS_FILE.is_file():
            try:
                raw_players = json.loads(PLAYERS_FILE.read_text(encoding="utf-8"))
                _accounts = {str(k): _normalize_account(v) for k, v in raw_players.items()}
            except Exception:
                _accounts = {}
        else:
            _accounts = {}

        if GLOBAL_FILE.is_file():
            try:
                raw_global = json.loads(GLOBAL_FILE.read_text(encoding="utf-8"))
                if not isinstance(raw_global.get("hiddenOwners"), dict):
                    raw_global["hiddenOwners"] = {}
                _global = raw_global
            except Exception:
                _global = {"hiddenOwners": {}}
        else:
            _global = {"hiddenOwners": {}}


def save_players() -> None:
    with _lock:
        _ensure_dir()
        tmp = PLAYERS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_accounts, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(PLAYERS_FILE)


def save_global() -> None:
    with _lock:
        _ensure_dir()
        tmp = GLOBAL_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_global, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(GLOBAL_FILE)


def get_account(user_id: str | int) -> dict[str, Any] | None:
    with _lock:
        return _accounts.get(str(user_id))


def get_or_create_account(user_id: str | int) -> dict[str, Any]:
    uid = str(user_id)
    with _lock:
        if uid not in _accounts:
            _accounts[uid] = {"activeSlot": 0, "slots": [None, None]}
            save_players()
        return _accounts[uid]


def get_player(user_id: str | int) -> dict[str, Any] | None:
    acc = get_account(user_id)
    if not acc:
        return None
    active = acc.get("activeSlot", 0)
    player = acc["slots"][active]
    if player:
        return player
    return next((s for s in acc["slots"] if s is not None), None)


def get_player_in_slot(user_id: str | int, slot_index: int) -> dict[str, Any] | None:
    acc = get_account(user_id)
    if not acc or slot_index not in (0, 1):
        return None
    return acc["slots"][slot_index]


def set_player_in_slot(user_id: str | int, slot_index: int, player: dict[str, Any]) -> None:
    uid = str(user_id)
    with _lock:
        acc = get_or_create_account(uid)
        if slot_index not in (0, 1):
            raise ValueError("slot_index must be 0 or 1")
        player["userId"] = uid
        player["slotIndex"] = slot_index
        acc["slots"][slot_index] = player
        acc["activeSlot"] = slot_index
        save_players()


def set_player(player: dict[str, Any]) -> None:
    uid = str(player["userId"])
    slot = int(player.get("slotIndex", 0))
    set_player_in_slot(uid, slot, player)


def switch_active_slot(user_id: str | int, slot_index: int) -> dict[str, Any] | None:
    uid = str(user_id)
    with _lock:
        acc = _accounts.get(uid)
        if not acc or slot_index not in (0, 1) or not acc["slots"][slot_index]:
            return None
        acc["activeSlot"] = slot_index
        save_players()
        return acc["slots"][slot_index]


def get_all_players() -> list[dict[str, Any]]:
    with _lock:
        out: list[dict[str, Any]] = []
        for acc in _accounts.values():
            for p in acc["slots"]:
                if p:
                    out.append(p)
        return out


def get_hidden_owner(hidden_id: str) -> dict[str, Any] | None:
    with _lock:
        return _global["hiddenOwners"].get(hidden_id)


def claim_hidden_class(hidden_id: str, player: dict[str, Any]) -> bool:
    """전 서버 1명 선점 보장."""
    with _lock:
        if hidden_id in _global["hiddenOwners"]:
            return False
        _global["hiddenOwners"][hidden_id] = {
            "userId": str(player["userId"]),
            "slotIndex": int(player.get("slotIndex", 0)),
            "name": player["name"],
            "claimedAt": int(time.time() * 1000),
        }
        save_global()
        return True
