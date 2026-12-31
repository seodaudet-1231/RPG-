"""FANTASY — 계정당 2슬롯 JSON 저장소."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from .game_data import (
    EQUIP_SLOTS,
    MAX_CHARACTER_SLOTS,
    MIMIC_CLASS,
    POISON_KING_CLASS,
    PREDATOR_CLASS,
    HIDDEN_UNLOCK_REQ,
    RARE_UNLOCK_REQ,
    START_STAT_POINTS,
    STAT_POINTS_PER_LEVEL,
    STARTER_CLASS,
    get_class_meta,
)

_REMOVED_RARE_CLASS_IDS = {"rune_knight", "windrunner", "chronomancer", "bard"}

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PLAYERS_FILE = DATA_DIR / "players.json"

_lock = threading.RLock()
_accounts: dict[str, dict[str, Any]] = {}


def _ensure_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def _promote_raw(raw: dict[str, Any], new_meta: dict[str, Any]) -> None:
    old_meta = get_class_meta(raw.get("classId"))
    old_base = old_meta["baseStats"]
    new_base = new_meta["baseStats"]
    invested = {k: max(0, int((raw.get("baseStats") or {}).get(k, 0)) - int(old_base.get(k, 0))) for k in new_base}
    raw["classId"] = new_meta["id"]
    raw["advancementTier1"] = None
    raw["advancementTier2"] = None
    raw["advancementTier3"] = None
    raw["baseStats"] = {k: int(new_base[k]) + invested[k] for k in new_base}


def _normalize_player(raw: dict[str, Any] | None) -> tuple[dict[str, Any] | None, bool]:
    if not raw:
        return None, False
    changed = False
    if not isinstance(raw.get("materials"), dict):
        raw["materials"] = {}
        changed = True
    if not isinstance(raw.get("enhanceLevels"), dict):
        raw["enhanceLevels"] = {s: 0 for s in EQUIP_SLOTS}
        changed = True
    else:
        for s in EQUIP_SLOTS:
            if s not in raw["enhanceLevels"]:
                raw["enhanceLevels"][s] = 0
                changed = True
    if not isinstance(raw.get("equipped"), dict):
        raw["equipped"] = {s: None for s in EQUIP_SLOTS}
        changed = True
    else:
        for s in EQUIP_SLOTS:
            if s not in raw["equipped"]:
                raw["equipped"][s] = None
                changed = True
    rec = raw.get("statsRecord")
    if not isinstance(rec, dict):
        rec = {}
        raw["statsRecord"] = rec
        changed = True
    for key in (
        "monstersDefeated",
        "dungeonsCleared",
        "orcChieftainSolos",
        "pvpWins",
        "pvpLosses",
        "hunterPoisonCount",
        "berserkerKills",
        "berserkerPvpWinStreak",
        "predatorStacks",
        "adventurerDeaths",
    ):
        if key not in rec:
            rec[key] = 0
            changed = True

    if raw.get("classId") in _REMOVED_RARE_CLASS_IDS:
        raw["classId"] = STARTER_CLASS["id"]
        raw["baseStats"] = dict(STARTER_CLASS["baseStats"])
        raw["statPoints"] = (max(1, int(raw.get("level", 1))) - 1) * STAT_POINTS_PER_LEVEL + START_STAT_POINTS
        raw["advancementTier1"] = None
        raw["advancementTier2"] = None
        raw["advancementTier3"] = None
        changed = True

    if raw.get("classId") == STARTER_CLASS["id"]:
        if int(raw.get("level", 1)) >= 30:
            raw["classId"] = MIMIC_CLASS["id"]
            raw["advancementTier1"] = None
            raw["advancementTier2"] = None
            raw["advancementTier3"] = None
            return raw, True
        if int(rec.get("adventurerDeaths", 0)) >= RARE_UNLOCK_REQ["undead_deaths"]:
            _promote_raw(raw, get_class_meta("undead"))
            return raw, True
    if (
        raw.get("classId") == "archer"
        and raw.get("advancementTier2") == "arc_t2_hunter"
        and int(rec.get("hunterPoisonCount", 0)) >= 100
    ):
        _promote_raw(raw, POISON_KING_CLASS)
        return raw, True
    if (
        raw.get("classId") == "warrior"
        and raw.get("advancementTier2") == "war_t2_berserker"
        and int(rec.get("berserkerPvpWinStreak", 0)) >= HIDDEN_UNLOCK_REQ["predator_pvp_streak"]
    ):
        _promote_raw(raw, PREDATOR_CLASS)
        return raw, True
    return raw, changed


def _normalize_account(raw: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    # 구버전 단일 캐릭터 JSON 자동 마이그레이션
    changed = False
    if "slots" in raw and isinstance(raw["slots"], list):
        slots: list[dict[str, Any] | None] = []
        for i in range(MAX_CHARACTER_SLOTS):
            item, did_change = _normalize_player(raw["slots"][i] if i < len(raw["slots"]) else None)
            slots.append(item)
            if did_change:
                changed = True
        active = raw.get("activeSlot", 0)
        if active not in (0, 1):
            active = 0
        return {"activeSlot": active, "slots": slots}, changed
    item, did_change = _normalize_player(raw)
    return {"activeSlot": 0, "slots": [item, None]}, True if did_change else False


def load_data() -> None:
    global _accounts
    with _lock:
        _ensure_dir()
        if PLAYERS_FILE.is_file():
            try:
                raw_players = json.loads(PLAYERS_FILE.read_text(encoding="utf-8"))
                migrated = False
                accounts: dict[str, dict[str, Any]] = {}
                for k, v in raw_players.items():
                    acc, changed = _normalize_account(v)
                    accounts[str(k)] = acc
                    if changed:
                        migrated = True
                _accounts = accounts
                if migrated:
                    save_players()
            except Exception:
                _accounts = {}
        else:
            _accounts = {}


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    _ensure_dir()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def save_players() -> None:
    with _lock:
        _atomic_write_json(PLAYERS_FILE, _accounts)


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


def delete_player_in_slot(user_id: str | int, slot_index: int) -> dict[str, Any] | None:
    uid = str(user_id)
    with _lock:
        acc = _accounts.get(uid)
        if not acc or slot_index not in (0, 1) or not acc["slots"][slot_index]:
            return None
        deleted = acc["slots"][slot_index]
        acc["slots"][slot_index] = None
        if acc.get("activeSlot", 0) == slot_index:
            other = 1 if slot_index == 0 else 0
            acc["activeSlot"] = other if acc["slots"][other] is not None else 0
        save_players()
        return deleted


def get_all_players() -> list[dict[str, Any]]:
    with _lock:
        out: list[dict[str, Any]] = []
        for acc in _accounts.values():
            for p in acc["slots"]:
                if p:
                    out.append(p)
        return out
