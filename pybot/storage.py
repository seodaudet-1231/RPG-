"""FANTASY — 계정당 2슬롯 JSON 저장소."""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .game_data import (
    EQUIP_SLOTS,
    HIDDEN_CLASS_IDS,
    HIDDEN_UNLOCK_REQ,
    MAX_CHARACTER_SLOTS,
    MIMIC_CLASS,
    POISON_KING_CLASS,
    PREDATOR_CLASS,
    RARE_UNLOCK_REQ,
    START_STAT_POINTS,
    STAT_POINTS_PER_LEVEL,
    STARTER_CLASS,
    get_class_meta,
    make_item_ref,
    split_item_ref,
)
from .spirits import ensure_spiritist_fields

_REMOVED_RARE_CLASS_IDS = {"rune_knight", "windrunner", "chronomancer", "bard", "gambler", "paladin", "dancer"}

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PLAYERS_FILE = DATA_DIR / "players.json"
BACKUP_FILE = DATA_DIR / "players.bak.json"
KST = timezone(timedelta(hours=9))
SCHEDULED_RESET_AT = datetime(2027, 1, 3, 0, 0, 0, tzinfo=KST)
RESET_MARKER_FILE = DATA_DIR / ".reset_20270103_0000_kst"

_lock = threading.RLock()
_accounts: dict[str, dict[str, Any]] = {}
_load_failed = False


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
    if new_meta["id"] == "golem":
        refund = invested.get("physAtk", 0) + invested.get("magAtk", 0)
        if refund > 0:
            raw["statPoints"] = int(raw.get("statPoints", 0)) + refund
        invested["physAtk"] = 0
        invested["magAtk"] = 0
        invested["vit"] = invested.get("vit", 0) + invested.get("stm", 0)
        invested["stm"] = 0
    raw["baseStats"] = {k: int(new_base[k]) + invested[k] for k in new_base}


def _normalize_player(
    raw: dict[str, Any] | None,
    *,
    allow_hidden_promotion: bool = True,
) -> tuple[dict[str, Any] | None, bool]:
    if not raw:
        return None, False
    changed = False
    if not isinstance(raw.get("materials"), dict):
        raw["materials"] = {}
        changed = True
    if not isinstance(raw.get("lockedItems"), list):
        raw["lockedItems"] = []
        changed = True
    if raw.get("classId") == "golem" and isinstance(raw.get("baseStats"), dict):
        cur_stm = int(raw["baseStats"].get("stm", 0) or 0)
        if cur_stm > 0:
            raw["baseStats"]["vit"] = int(raw["baseStats"].get("vit", 0) or 0) + cur_stm
            raw["baseStats"]["stm"] = 0
            changed = True
    if ensure_spiritist_fields(raw):
        changed = True
    if not isinstance(raw.get("equipped"), dict):
        raw["equipped"] = {s: None for s in EQUIP_SLOTS}
        changed = True
    else:
        for s in EQUIP_SLOTS:
            if s not in raw["equipped"]:
                raw["equipped"][s] = None
                changed = True
    legacy_enh = raw.pop("enhanceLevels", None)
    if isinstance(legacy_enh, dict):
        for s in EQUIP_SLOTS:
            cur_ref = raw["equipped"].get(s)
            enh_lv = int(legacy_enh.get(s, 0) or 0)
            if cur_ref and enh_lv > 0:
                base_id, existing_lv = split_item_ref(cur_ref)
                if base_id and existing_lv == 0:
                    raw["equipped"][s] = make_item_ref(base_id, enh_lv)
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
        "brawlerStacks",
        "brawlerUnarmedKills",
        "knightGolemKills",
        "adventurerDeaths",
    ):
        if key not in rec:
            rec[key] = 0
            changed = True
    if int(rec.get("brawlerStacks", 0)) > 0 and int(rec.get("brawlerUnarmedKills", 0)) == 0:
        rec["brawlerUnarmedKills"] = min(150, int(rec["brawlerStacks"])) * 5
        changed = True

    if raw.get("classId") in _REMOVED_RARE_CLASS_IDS:
        raw["classId"] = STARTER_CLASS["id"]
        raw["baseStats"] = dict(STARTER_CLASS["baseStats"])
        raw["statPoints"] = (max(1, int(raw.get("level", 1))) - 1) * STAT_POINTS_PER_LEVEL + START_STAT_POINTS
        raw["advancementTier1"] = None
        raw["advancementTier2"] = None
        raw["advancementTier3"] = None
        changed = True

    if allow_hidden_promotion and raw.get("classId") not in HIDDEN_CLASS_IDS:
        if raw.get("classId") == STARTER_CLASS["id"]:
            if int(raw.get("level", 1)) >= 30:
                _promote_raw(raw, MIMIC_CLASS)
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
        if (
            raw.get("classId") == "warrior"
            and raw.get("advancementTier2") == "war_t2_knight"
            and int(rec.get("knightGolemKills", 0)) >= HIDDEN_UNLOCK_REQ["golem_knight_kills"]
        ):
            _promote_raw(raw, get_class_meta("golem"))
            return raw, True
    return raw, changed


def _normalize_account(raw: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    # 구버전 단일 캐릭터 JSON 자동 마이그레이션 + 계정당 히든 직업 1개 제한
    changed = False
    if "slots" in raw and isinstance(raw["slots"], list):
        raw_slots = [raw["slots"][i] if i < len(raw["slots"]) else None for i in range(MAX_CHARACTER_SLOTS)]
        has_hidden = any(isinstance(s, dict) and s.get("classId") in HIDDEN_CLASS_IDS for s in raw_slots)
        slots: list[dict[str, Any] | None] = []
        for s in raw_slots:
            item, did_change = _normalize_player(s, allow_hidden_promotion=(not has_hidden))
            if item and item.get("classId") in HIDDEN_CLASS_IDS:
                has_hidden = True
            slots.append(item)
            if did_change:
                changed = True
        active = raw.get("activeSlot", 0)
        if active not in (0, 1):
            active = 0
        return {"activeSlot": active, "slots": slots}, changed
    item, did_change = _normalize_player(raw, allow_hidden_promotion=True)
    return {"activeSlot": 0, "slots": [item, None]}, True if did_change else False


def _read_accounts_file(path: Path) -> tuple[dict[str, dict[str, Any]], bool]:
    raw_players = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw_players, dict):
        raise ValueError("최상위 JSON 구조가 객체(dict)가 아닙니다.")
    migrated = False
    accounts: dict[str, dict[str, Any]] = {}
    for k, v in raw_players.items():
        if not isinstance(v, dict):
            raise ValueError(f"유저 데이터({k}) 형식이 올바르지 않습니다.")
        acc, changed = _normalize_account(v)
        accounts[str(k)] = acc
        if changed:
            migrated = True
    return accounts, migrated


def _fsync_write_text(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    _ensure_dir()
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if path.is_file() and path.stat().st_size > 0:
        tmp_bak = BACKUP_FILE.with_name(f".{BACKUP_FILE.name}.{os.getpid()}.tmp")
        try:
            shutil.copyfile(path, tmp_bak)
            with open(tmp_bak, "rb") as bf:
                os.fsync(bf.fileno())
            tmp_bak.replace(BACKUP_FILE)
        except Exception as err:
            if tmp_bak.exists():
                tmp_bak.unlink(missing_ok=True)
            print(f"[저장소] 백업 파일 갱신 실패: {err}")
    _fsync_write_text(path, serialized)


def reset_all_data() -> None:
    """저장된 모든 유저 데이터·백업·손상 사본을 초기화한다."""
    global _accounts, _load_failed
    with _lock:
        _ensure_dir()
        _accounts = {}
        _load_failed = False
        for target in (PLAYERS_FILE, BACKUP_FILE):
            if target.exists():
                target.unlink(missing_ok=True)
        for corrupt in DATA_DIR.glob("players.corrupt.*.json"):
            corrupt.unlink(missing_ok=True)
        _fsync_write_text(PLAYERS_FILE, "{}")
        _fsync_write_text(RESET_MARKER_FILE, str(int(time.time())))


def get_scheduled_reset_delay(*, now: datetime | None = None) -> float | None:
    """예정된 초기화까지 남은 초를 반환한다. 이미 완료됐다면 None."""
    if RESET_MARKER_FILE.is_file():
        return None
    current = now if now is not None else datetime.now(KST)
    if current.tzinfo is None:
        current = current.replace(tzinfo=KST)
    return max(0.0, (SCHEDULED_RESET_AT - current).total_seconds())


def run_scheduled_reset_if_due(*, now: datetime | None = None) -> bool:
    """예정 시각(2027-01-03 00:00 KST)이 도래했고 미실행 상태면 전체 초기화를 수행한다."""
    with _lock:
        if RESET_MARKER_FILE.is_file():
            return False
        current = now if now is not None else datetime.now(KST)
        if current.tzinfo is None:
            current = current.replace(tzinfo=KST)
        if current < SCHEDULED_RESET_AT:
            return False
        reset_all_data()
        return True


def load_data() -> None:
    global _accounts, _load_failed
    with _lock:
        _ensure_dir()
        _load_failed = False
        if run_scheduled_reset_if_due():
            print(
                f"[저장소] 예정된 자정 초기화({SCHEDULED_RESET_AT.strftime('%Y-%m-%d %H:%M:%S KST')})에 따라 모든 유저 데이터를 초기화했습니다."
            )
            return
        if not RESET_MARKER_FILE.is_file():
            print(
                f"[저장소] 예정된 전체 초기화 시각: {SCHEDULED_RESET_AT.strftime('%Y-%m-%d %H:%M:%S KST')}"
            )
        if PLAYERS_FILE.is_file():
            try:
                accounts, migrated = _read_accounts_file(PLAYERS_FILE)
                _accounts = accounts
                if migrated or not BACKUP_FILE.is_file():
                    save_players()
                return
            except Exception as err:
                corrupt_copy = DATA_DIR / f"players.corrupt.{int(time.time())}.json"
                try:
                    shutil.copy2(PLAYERS_FILE, corrupt_copy)
                    print(f"[저장소] players.json 손상 감지({err}). 원본 보관: {corrupt_copy.name}")
                except Exception as copy_err:
                    print(f"[저장소] 손상 파일 보관 실패: {copy_err}")
                if BACKUP_FILE.is_file():
                    try:
                        accounts, _ = _read_accounts_file(BACKUP_FILE)
                        _accounts = accounts
                        _fsync_write_text(
                            PLAYERS_FILE,
                            json.dumps(_accounts, ensure_ascii=False, separators=(",", ":")),
                        )
                        print("[저장소] players.bak.json 백업에서 유저 데이터를 복구했습니다.")
                        return
                    except Exception as bak_err:
                        print(f"[저장소] 백업 파일 복구 실패: {bak_err}")
                _load_failed = True
                raise RuntimeError(
                    "players.json 파일이 손상되었고 복구 가능한 백업도 없어 데이터 보호를 위해 봇 시작을 중단합니다."
                ) from err

        if BACKUP_FILE.is_file():
            try:
                accounts, _ = _read_accounts_file(BACKUP_FILE)
                _accounts = accounts
                _fsync_write_text(
                    PLAYERS_FILE,
                    json.dumps(_accounts, ensure_ascii=False, separators=(",", ":")),
                )
                print("[저장소] players.json이 없어 players.bak.json 백업에서 복구했습니다.")
                return
            except Exception as bak_err:
                _load_failed = True
                raise RuntimeError(
                    "players.json이 없고 players.bak.json도 손상되어 데이터 보호를 위해 봇 시작을 중단합니다."
                ) from bak_err

        _accounts = {}


def save_players() -> None:
    with _lock:
        if _load_failed:
            raise RuntimeError("데이터 로드 실패 상태라 덮어쓰기를 차단했습니다.")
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


def account_has_hidden_class(user_id: str | int, *, exclude_slot: int | None = None) -> bool:
    """계정 내(exclude_slot 제외) 이미 히든 직업을 보유한 슬롯이 있는지 확인한다."""
    with _lock:
        acc = _accounts.get(str(user_id))
        if not acc:
            return False
        for idx, slot_player in enumerate(acc.get("slots") or []):
            if exclude_slot is not None and idx == exclude_slot:
                continue
            if slot_player and slot_player.get("classId") in HIDDEN_CLASS_IDS:
                return True
        return False


def get_all_players() -> list[dict[str, Any]]:
    with _lock:
        out: list[dict[str, Any]] = []
        for acc in _accounts.values():
            for p in acc["slots"]:
                if p:
                    out.append(p)
        return out
