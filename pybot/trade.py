"""FANTASY — 유저 간 거래 시스템 (레벨 차이 10 이상 거래 불가)."""

from __future__ import annotations

import time
import uuid
from typing import Any

from .game_data import format_item_name, get_equipment_by_id, split_item_ref
from .storage import get_player_in_slot, set_player

MAX_TRADE_LEVEL_GAP = 10
TRADE_TIMEOUT_SEC = 10 * 60

_trades: dict[str, dict[str, Any]] = {}


def _now() -> float:
    return time.time()


def _prune_expired() -> None:
    cutoff = _now() - TRADE_TIMEOUT_SEC
    for tid in [k for k, v in _trades.items() if v.get("updatedAt", 0) < cutoff]:
        _trades.pop(tid, None)


def get_trade(trade_id: str) -> dict[str, Any] | None:
    _prune_expired()
    return _trades.get(trade_id)


def clear_all_trades() -> None:
    _trades.clear()


def cancel_trade(trade_id: str) -> None:
    _trades.pop(trade_id, None)


def has_active_trade(user_id: str | int) -> bool:
    _prune_expired()
    uid = str(user_id)
    return any(
        t.get("status") in ("pending", "active") and uid in (t.get("userA"), t.get("userB"))
        for t in _trades.values()
    )


def get_trade_player(trade: dict[str, Any], user_id: str | int) -> dict[str, Any] | None:
    uid = str(user_id)
    if uid == trade.get("userA"):
        slot = int(trade.get("slotA", 0))
    elif uid == trade.get("userB"):
        slot = int(trade.get("slotB", 0))
    else:
        return None
    return get_player_in_slot(uid, slot)


def _check_level_gap(p1: dict[str, Any], p2: dict[str, Any]) -> str | None:
    diff = abs(int(p1["level"]) - int(p2["level"]))
    if diff >= MAX_TRADE_LEVEL_GAP:
        return f"레벨 차이가 {MAX_TRADE_LEVEL_GAP} 이상({p1['name']} Lv.{p1['level']} ↔ {p2['name']} Lv.{p2['level']})인 유저와는 거래할 수 없습니다."
    return None


def create_trade(sender: dict[str, Any], target: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    _prune_expired()
    uid1, uid2 = str(sender["userId"]), str(target["userId"])
    if uid1 == uid2:
        return None, "자기 자신과는 거래할 수 없습니다."
    gap_err = _check_level_gap(sender, target)
    if gap_err:
        return None, gap_err

    trade_id = f"trd_{uuid.uuid4().hex[:8]}"
    trade: dict[str, Any] = {
        "id": trade_id,
        "status": "pending",  # pending -> active -> done
        "userA": uid1,
        "userB": uid2,
        "slotA": int(sender.get("slotIndex", 0)),
        "slotB": int(target.get("slotIndex", 0)),
        "nameA": sender["name"],
        "nameB": target["name"],
        "offers": {
            uid1: {"gold": 0, "items": []},
            uid2: {"gold": 0, "items": []},
        },
        "confirmed": {uid1: False, uid2: False},
        "updatedAt": _now(),
    }
    _trades[trade_id] = trade
    return trade, None


def accept_trade(trade_id: str, user_id: str | int) -> tuple[dict[str, Any] | None, str | None]:
    trade = get_trade(trade_id)
    if not trade or trade["status"] != "pending":
        return None, "만료되었거나 이미 종료된 거래 요청입니다."
    if str(user_id) != trade["userB"]:
        return None, "거래 대상자만 수락할 수 있습니다."
    p1 = get_trade_player(trade, trade["userA"])
    p2 = get_trade_player(trade, trade["userB"])
    if not p1 or not p2:
        cancel_trade(trade_id)
        return None, "참여자 캐릭터를 찾을 수 없습니다."
    gap_err = _check_level_gap(p1, p2)
    if gap_err:
        cancel_trade(trade_id)
        return None, gap_err
    trade["status"] = "active"
    trade["updatedAt"] = _now()
    return trade, None


def _reset_confirmations(trade: dict[str, Any]) -> None:
    trade["confirmed"][trade["userA"]] = False
    trade["confirmed"][trade["userB"]] = False
    trade["updatedAt"] = _now()


def adjust_trade_gold(trade: dict[str, Any], user_id: str | int, delta: int) -> str | None:
    uid = str(user_id)
    if uid not in trade["offers"] or trade["status"] != "active":
        return "진행 중인 거래의 참여자가 아닙니다."
    player = get_trade_player(trade, uid)
    if not player:
        return "캐릭터를 찾을 수 없습니다."
    cur = trade["offers"][uid]["gold"]
    nxt = max(0, cur + delta)
    if nxt > player["gold"]:
        return f"보유 골드({player['gold']} G)보다 많이 올릴 수 없습니다."
    trade["offers"][uid]["gold"] = nxt
    _reset_confirmations(trade)
    return None


def set_trade_gold(trade: dict[str, Any], user_id: str | int, amount: int) -> str | None:
    uid = str(user_id)
    if uid not in trade["offers"] or trade["status"] != "active":
        return "진행 중인 거래의 참여자가 아닙니다."
    player = get_trade_player(trade, uid)
    if not player:
        return "캐릭터를 찾을 수 없습니다."
    if amount < 0:
        return "올바른 골드 수량을 입력해 주세요."
    if amount > player["gold"]:
        return f"보유 골드({player['gold']} G)보다 많이 올릴 수 없습니다."
    trade["offers"][uid]["gold"] = amount
    _reset_confirmations(trade)
    return None


def add_trade_item(trade: dict[str, Any], user_id: str | int, item_id: str) -> str | None:
    uid = str(user_id)
    if uid not in trade["offers"] or trade["status"] != "active":
        return "진행 중인 거래의 참여자가 아닙니다."
    player = get_trade_player(trade, uid)
    if not player:
        return "캐릭터를 찾을 수 없습니다."
    item = get_equipment_by_id(item_id)
    if not item:
        return "존재하지 않는 장비입니다."
    offer_items: list[str] = trade["offers"][uid]["items"]
    if len(offer_items) >= 5:
        return "한 번의 거래에 최대 5개까지 올릴 수 있습니다."
    owned = player["inventory"].count(item_id)
    locked_cnt = (player.get("lockedItems") or []).count(item_id)
    available = max(0, owned - locked_cnt)
    offered = offer_items.count(item_id)
    _, enh = split_item_ref(item_id)
    if offered >= available:
        if locked_cnt > 0 and offered < owned:
            return f"잠금된 {format_item_name(item, enh)}은(는) 거래에 올릴 수 없습니다."
        return f"가방에 남은 {format_item_name(item, enh)}이(가) 없습니다."
    offer_items.append(item_id)
    _reset_confirmations(trade)
    return None


def clear_trade_offer(trade: dict[str, Any], user_id: str | int) -> str | None:
    uid = str(user_id)
    if uid not in trade["offers"] or trade["status"] != "active":
        return "진행 중인 거래의 참여자가 아닙니다."
    trade["offers"][uid] = {"gold": 0, "items": []}
    _reset_confirmations(trade)
    return None


def _unlocked_inventory(player: dict[str, Any]) -> list[str]:
    inv = list(player.get("inventory") or [])
    locks = list(player.get("lockedItems") or [])
    for ref in locks:
        if ref in inv:
            inv.remove(ref)
    return inv


def _has_items(inventory: list[str], needed: list[str]) -> bool:
    counts: dict[str, int] = {}
    for iid in inventory:
        counts[iid] = counts.get(iid, 0) + 1
    for iid in needed:
        if counts.get(iid, 0) <= 0:
            return False
        counts[iid] -= 1
    return True


def confirm_trade(trade: dict[str, Any], user_id: str | int) -> tuple[bool, str | None]:
    """(완료 여부, 오류 메시지). 양측 모두 확인 시 원자적으로 교환 실행."""
    uid = str(user_id)
    if uid not in trade["confirmed"] or trade["status"] != "active":
        return False, "진행 중인 거래의 참여자가 아닙니다."

    trade["confirmed"][uid] = True
    trade["updatedAt"] = _now()

    uid_a, uid_b = trade["userA"], trade["userB"]
    if not (trade["confirmed"][uid_a] and trade["confirmed"][uid_b]):
        return False, None

    p_a = get_trade_player(trade, uid_a)
    p_b = get_trade_player(trade, uid_b)
    if not p_a or not p_b:
        cancel_trade(trade["id"])
        return False, "참여자 캐릭터를 찾을 수 없어 거래가 취소되었습니다."

    gap_err = _check_level_gap(p_a, p_b)
    if gap_err:
        cancel_trade(trade["id"])
        return False, gap_err

    off_a = trade["offers"][uid_a]
    off_b = trade["offers"][uid_b]

    if p_a["gold"] < off_a["gold"] or p_b["gold"] < off_b["gold"]:
        _reset_confirmations(trade)
        return False, "보유 골드가 부족해 거래 확인이 초기화되었습니다."
    if not _has_items(_unlocked_inventory(p_a), off_a["items"]) or not _has_items(_unlocked_inventory(p_b), off_b["items"]):
        _reset_confirmations(trade)
        return False, "가방에 없거나 잠금된 장비가 포함되어 거래 확인이 초기화되었습니다."

    # 원자적 교환
    p_a["gold"] = p_a["gold"] - off_a["gold"] + off_b["gold"]
    p_b["gold"] = p_b["gold"] - off_b["gold"] + off_a["gold"]
    for iid in off_a["items"]:
        p_a["inventory"].remove(iid)
        p_b["inventory"].append(iid)
    for iid in off_b["items"]:
        p_b["inventory"].remove(iid)
        p_a["inventory"].append(iid)

    set_player(p_a)
    set_player(p_b)
    trade["status"] = "done"
    cancel_trade(trade["id"])
    return True, None
