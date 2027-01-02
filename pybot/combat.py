"""FANTASY — 1~4인 실유저 파티 던전 & 1인 사냥 전투 엔진 (Python)."""

from __future__ import annotations

import random
import time
from typing import Any

from .formulas import (
    _promote_player_record_hidden,
    apply_damage_with_mitigation,
    compute_derived_stats,
    create_ai_ally_combatant,
    ensure_rare_promotions,
    grant_exp,
    monster_to_combatant,
    player_to_combatant,
    resolve_damage,
    resolve_turn_order,
)
from .game_data import (
    HIDDEN_CLASS_IDS,
    HIDDEN_UNLOCK_REQ,
    RARE_UNLOCK_REQ,
    SPIRIT_ELEMENTS,
    SPIRIT_LAKE_CHANCE,
    STARTER_CLASS,
    get_class_meta,
    get_consumable_by_id,
    get_dungeon_by_id,
    get_equipment_by_id,
    get_material_by_id,
    get_monster_by_id,
    is_rare_class,
)
from .spirits import ensure_spiritist_fields, get_spirit_slot_multiplier, grant_spirits_battle_exp
from .storage import account_has_hidden_class, get_player, set_player

_active_sessions: dict[str, dict[str, Any]] = {}
_user_to_session: dict[str, str] = {}
_party_rooms: dict[str, dict[str, Any]] = {}
_pvp_invites: dict[str, dict[str, Any]] = {}
_pvp_sessions: dict[str, dict[str, Any]] = {}
_spirit_lake_offers: dict[str, float] = {}

COMBAT_TIMEOUT_SEC = 10 * 60
ROOM_TIMEOUT_SEC = 15 * 60


def _prune_expired() -> None:
    now = _now()
    stale_sessions = [s for s in _active_sessions.values() if now - s["updatedAt"] > COMBAT_TIMEOUT_SEC]
    for s in stale_sessions:
        _unregister_session(s)
    stale_rooms = [rid for rid, r in _party_rooms.items() if now - r.get("updatedAt", r.get("createdAt", now)) > ROOM_TIMEOUT_SEC]
    for rid in stale_rooms:
        _party_rooms.pop(rid, None)
    stale_invites = [iid for iid, inv in _pvp_invites.items() if now - inv.get("updatedAt", now) > COMBAT_TIMEOUT_SEC]
    for iid in stale_invites:
        _pvp_invites.pop(iid, None)
    stale_lakes = [uid for uid, ts in _spirit_lake_offers.items() if now - ts > COMBAT_TIMEOUT_SEC]
    for uid in stale_lakes:
        _spirit_lake_offers.pop(uid, None)
    stale_pvp = [pid for pid, ps in _pvp_sessions.items() if now - ps.get("updatedAt", now) > COMBAT_TIMEOUT_SEC]
    for pid in stale_pvp:
        _pvp_sessions.pop(pid, None)


def accept_spirit_lake(user_id: str | int) -> tuple[bool, str, dict[str, Any] | None]:
    """정령의 호수에 진입해 정령사로 각성 (태생 최대 계약 정령 수 추첨)."""
    _prune_expired()
    uid = str(user_id)
    if uid not in _spirit_lake_offers:
        return False, "정령의 호수가 이미 자취를 감췄습니다.", None
    player = get_player(uid)
    if not player:
        _spirit_lake_offers.pop(uid, None)
        return False, "캐릭터 정보를 찾을 수 없습니다.", None
    if player.get("classId") != "mage":
        _spirit_lake_offers.pop(uid, None)
        return False, "마법사 계열 상태에서만 정령의 호수에 들어갈 수 있습니다.", None
    _spirit_lake_offers.pop(uid, None)
    meta = get_class_meta("spiritist")
    _promote_player_record_hidden(player, meta)
    ensure_spiritist_fields(player, force_reroll_slots=True)
    d = compute_derived_stats(player)
    player["hp"] = d["maxHp"]
    player["stm"] = d["maxStm"]
    set_player(player)
    slots = int(player.get("spiritMaxSlots", 1))
    mult = get_spirit_slot_multiplier(slots)
    return (
        True,
        f"✨ 신비한 **정령의 호수**가 당신을 받아들였습니다!\n**[희귀] 정령사**로 각성했습니다.\n• 태생 최대 계약 정령: **{slots}마리** (정령 위력 **x{mult:g}**)\n• `/정령` 명령어로 첫 정령과 계약하고 이름을 지어주세요!",
        player,
    )


def dismiss_spirit_lake(user_id: str | int) -> None:
    _spirit_lake_offers.pop(str(user_id), None)


def _now() -> float:
    return time.time()


def _register_session(session: dict[str, Any]) -> None:
    _active_sessions[session["id"]] = session
    for uid in session.get("participantIds") or [session["ownerId"]]:
        _user_to_session[str(uid)] = session["id"]


def _unregister_session(session: dict[str, Any]) -> None:
    _active_sessions.pop(session["id"], None)
    for uid in session.get("participantIds") or [session["ownerId"]]:
        if _user_to_session.get(str(uid)) == session["id"]:
            _user_to_session.pop(str(uid), None)


def get_session_by_id(session_id: str) -> dict[str, Any] | None:
    s = _active_sessions.get(session_id)
    if not s:
        return None
    if _now() - s["updatedAt"] > COMBAT_TIMEOUT_SEC:
        _unregister_session(s)
        return None
    return s


def get_active_combat(user_id: str | int) -> dict[str, Any] | None:
    sid = _user_to_session.get(str(user_id))
    if not sid:
        return None
    return get_session_by_id(sid)


def clear_active_combat(user_id: str | int) -> None:
    s = get_active_combat(user_id)
    if not s:
        return
    if s["mode"] == "dungeon" and len(s.get("participantIds") or []) > 1:
        return
    _unregister_session(s)


def clear_all_sessions() -> None:
    _active_sessions.clear()
    _user_to_session.clear()
    _party_rooms.clear()
    _pvp_invites.clear()
    _pvp_sessions.clear()


def create_solo_combat(player: dict[str, Any], monster_id: str) -> dict[str, Any] | None:
    _prune_expired()
    monster = get_monster_by_id(monster_id)
    if not monster:
        return None
    prev = get_active_combat(player["userId"])
    if prev and prev.get("mode") == "solo":
        _unregister_session(prev)
    hero = player_to_combatant(player)
    enemy = monster_to_combatant(monster["id"], 0)
    order = resolve_turn_order([hero], [enemy])
    session = {
        "id": f"solo_{player['userId']}_{int(_now() * 1000):x}",
        "mode": "solo",
        "ownerId": str(player["userId"]),
        "participantIds": [str(player["userId"])],
        "pendingActions": {},
        "targetMap": {str(player["userId"]): enemy["id"]},
        "stageIndex": 0,
        "totalStages": 1,
        "turn": 1,
        "allies": [hero],
        "enemies": [enemy],
        "logs": [
            f"{monster['name']} ({monster['levelRange']}) 등장!",
            f"선공: {hero['name'] if order[0] == hero['id'] else enemy['name']}",
        ],
        "updatedAt": _now(),
    }
    _roll_enemy_intents(session)
    _register_session(session)
    return session


def create_party_room(host_player: dict[str, Any], dungeon_id: str) -> dict[str, Any] | None:
    _prune_expired()
    dungeon = get_dungeon_by_id(dungeon_id)
    if not dungeon:
        return None
    room_id = f"{host_player['userId']}_{int(_now() * 1000):x}"
    room = {
        "id": room_id,
        "hostId": str(host_player["userId"]),
        "dungeonId": dungeon["id"],
        "humanMembers": [
            {
                "userId": str(host_player["userId"]),
                "name": host_player["name"],
                "classId": host_player["classId"],
            }
        ],
        "aiClasses": [],
        "createdAt": _now(),
    }
    _party_rooms[room_id] = room
    return room


def get_party_room(room_id: str) -> dict[str, Any] | None:
    return _party_rooms.get(room_id)


def delete_party_room(room_id: str) -> None:
    _party_rooms.pop(room_id, None)


def join_party_room(room: dict[str, Any], player: dict[str, Any]) -> str | None:
    dungeon = get_dungeon_by_id(room["dungeonId"])
    if not dungeon:
        return "던전을 찾을 수 없습니다."
    uid = str(player["userId"])
    if any(m["userId"] == uid for m in room["humanMembers"]):
        return "이미 파티에 참가 중입니다."
    if get_active_combat(uid):
        return "현재 다른 전투에 참여 중입니다. 전투를 마친 뒤 참가하세요."
    if len(room["humanMembers"]) + len(room["aiClasses"]) >= dungeon["maxPartySize"]:
        return "파티 인원이 가득 찼습니다."
    room["humanMembers"].append(
        {"userId": uid, "name": player["name"], "classId": player["classId"]}
    )
    return None


def leave_party_room(room: dict[str, Any], user_id: str | int) -> None:
    uid = str(user_id)
    room["humanMembers"] = [m for m in room["humanMembers"] if m["userId"] != uid]


def fill_party_with_ai(room: dict[str, Any]) -> None:
    dungeon = get_dungeon_by_id(room["dungeonId"])
    if not dungeon:
        return
    preferred = ["warrior", "priest", "mage", "archer"]
    existing = {m["classId"] for m in room["humanMembers"]} | set(room["aiClasses"])
    for cid in preferred:
        if len(room["humanMembers"]) + len(room["aiClasses"]) >= dungeon["maxPartySize"]:
            break
        if cid not in existing:
            room["aiClasses"].append(cid)
            existing.add(cid)


def start_dungeon_combat(room: dict[str, Any]) -> dict[str, Any] | None:
    dungeon = get_dungeon_by_id(room["dungeonId"])
    host = get_player(room["hostId"])
    if not dungeon or not host:
        return None
    for member in room["humanMembers"]:
        if get_active_combat(member["userId"]):
            return None

    allies: list[dict[str, Any]] = []
    for member in room["humanMembers"]:
        p = get_player(member["userId"])
        if p:
            allies.append(player_to_combatant(p))
    for cid in room["aiClasses"]:
        allies.append(create_ai_ally_combatant(cid, host["level"]))

    first_wave = [monster_to_combatant(mid, idx) for idx, mid in enumerate(dungeon["stages"][0])]
    session = {
        "id": f"dng_{room['hostId']}_{int(_now() * 1000):x}",
        "mode": "dungeon",
        "dungeonId": dungeon["id"],
        "ownerId": room["hostId"],
        "participantIds": [m["userId"] for m in room["humanMembers"]],
        "pendingActions": {},
        "targetMap": {m["userId"]: first_wave[0]["id"] for m in room["humanMembers"]},
        "stageIndex": 0,
        "totalStages": len(dungeon["stages"]),
        "turn": 1,
        "allies": allies,
        "enemies": first_wave,
        "logs": [
            f"[{dungeon['name']}] 1/{len(dungeon['stages'])} 구간 입장! (실유저 {len(room['humanMembers'])}명 · AI {len(room['aiClasses'])}명)",
            f"등장: {', '.join(e['name'] for e in first_wave)}",
        ],
        "updatedAt": _now(),
    }
    _roll_enemy_intents(session)
    delete_party_room(room["id"])
    _register_session(session)
    return session


def _roll_enemy_intents(session: dict[str, Any]) -> None:
    """각 적의 다음 행동 예고를 미리 결정해 플레이어가 방어/스턴/디버프를 전략적으로 선택할 수 있게 함."""
    for e in session["enemies"]:
        if e["hp"] <= 0:
            e["nextIntent"] = None
            continue
        m_def = get_monster_by_id(e["monsterId"])
        picked = None
        for sk in (m_def or {}).get("skills", []):
            if random.random() < sk["chance"]:
                picked = sk
                break
        if picked:
            e["nextIntent"] = {
                "name": picked["name"],
                "damageType": picked["damageType"],
                "multiplier": picked["multiplier"],
                "aoe": bool(picked.get("aoe")),
                "stunChance": float(picked.get("stunChance", 0)),
            }
        else:
            e["nextIntent"] = {
                "name": "일반 공격",
                "damageType": "physical",
                "multiplier": 1.0,
                "aoe": False,
                "stunChance": 0.0,
            }


def get_selected_target(session: dict[str, Any], user_id: str | int | None) -> dict[str, Any] | None:
    living = [e for e in session["enemies"] if e["hp"] > 0]
    if not living:
        return None
    if user_id is not None:
        tid = (session.get("targetMap") or {}).get(str(user_id))
        found = next((e for e in living if e["id"] == tid), None)
        if found:
            return found
    return living[0]


def cycle_combat_target(session: dict[str, Any], user_id: str | int) -> dict[str, Any] | None:
    living = [e for e in session["enemies"] if e["hp"] > 0]
    if not living:
        return None
    uid = str(user_id)
    session.setdefault("targetMap", {})
    cur = session["targetMap"].get(uid)
    idx = next((i for i, e in enumerate(living) if e["id"] == cur), -1)
    nxt = living[(idx + 1) % len(living)]
    session["targetMap"][uid] = nxt["id"]
    session["updatedAt"] = _now()
    return nxt


def get_living_human_allies(session: dict[str, Any]) -> list[dict[str, Any]]:
    return [a for a in session["allies"] if not a.get("isBot") and a.get("userId") and a["hp"] > 0]


def submit_party_action(session: dict[str, Any], user_id: str | int, action: str) -> dict[str, Any]:
    uid = str(user_id)
    ally = next((a for a in session["allies"] if a.get("userId") == uid), None)
    if not ally:
        return {"error": "이 파티의 참여자가 아닙니다."}
    if ally["hp"] <= 0:
        return {"error": "전투불능 상태에서는 행동할 수 없습니다."}
    session["pendingActions"][uid] = action
    session["updatedAt"] = _now()

    living = get_living_human_allies(session)
    ready_count = sum(1 for a in living if session["pendingActions"].get(a["userId"]))
    return {
        "error": None,
        "allReady": ready_count == len(living),
        "readyCount": ready_count,
        "totalLiving": len(living),
    }


def _get_atk_down_pct(unit: dict[str, Any], damage_type: str | None = None) -> float:
    pct = unit["atkDownPct"] if unit.get("atkDownTurns", 0) > 0 else 0
    if unit.get("freezeTurns", 0) > 0:
        pct += 20
    if unit.get("burnTurns", 0) > 0 and damage_type == "magical":
        pct += 20
    if unit.get("poisonTurns", 0) > 0 and damage_type == "physical":
        pct += 20
    return min(80.0, float(pct))


def _get_def_down_pct(target: dict[str, Any]) -> float:
    pct = float(target["defDownPct"]) if target.get("defDownTurns", 0) > 0 else 0.0
    if target.get("tornSoulTurns", 0) > 0:
        pct = max(pct, 50.0)
    return min(90.0, pct)


def _effective_dodge_pct(unit: dict[str, Any]) -> float:
    base = float(unit.get("baseDodgePct", 0.0))
    if unit.get("activeSpirit") == "storm" and unit.get("spiritTurns", 0) > 0:
        base += 12.0
    bonus = float(unit.get("dodgeBonusPct", 0.0)) if unit.get("buffTurns", 0) > 0 else 0.0
    return min(85.0, base + bonus)


_NEGATIVE_STATUS_FIELDS = (
    "stunTurns",
    "freezeTurns",
    "paralyzeTurns",
    "burnTurns",
    "bleedTurns",
    "poisonTurns",
    "poisonDmg",
    "poisonPct",
    "poisonStacks",
    "tornSoulTurns",
    "atkDownTurns",
    "atkDownPct",
    "defDownTurns",
    "defDownPct",
)


def _is_status_immune(unit: dict[str, Any]) -> bool:
    return bool(unit.get("statusImmune") or unit.get("classId") == "golem")


def _clear_negative_statuses(unit: dict[str, Any]) -> None:
    for f in _NEGATIVE_STATUS_FIELDS:
        if f in unit:
            unit[f] = 0.0 if isinstance(unit[f], float) else 0


def _try_apply_stun(target: dict[str, Any], chance: float, turns: int, logs: list[str], bonus: float = 0.0) -> None:
    if random.random() >= min(1.0, chance + bonus):
        return
    if _is_status_immune(target):
        logs.append(f"{target['name']} [부동(不動)] 스턴 면역!")
        return
    target["stunTurns"] = max(target.get("stunTurns", 0), turns)
    logs.append(f"{target['name']} {turns}턴 스턴!")


def _apply_debuffs(actor: dict[str, Any], target: dict[str, Any], skill: dict[str, Any], logs: list[str], *, is_pvp: bool = False) -> None:
    if _is_status_immune(target):
        if any(skill.get(k) for k in ("defDownTurns", "tornSoulTurns", "atkDownTurns", "poisonTurns")):
            logs.append(f"{target['name']} [부동(不動)] 상태이상 면역!")
        return

    if skill.get("defDownTurns") and skill.get("defDownPct"):
        target["defDownTurns"] = max(target.get("defDownTurns", 0), skill["defDownTurns"])
        target["defDownPct"] = max(target.get("defDownPct", 0), skill["defDownPct"])
        logs.append(f"{target['name']} 방어력 -{skill['defDownPct']}% ({skill['defDownTurns']}턴)")

    if skill.get("tornSoulTurns"):
        target["tornSoulTurns"] = max(target.get("tornSoulTurns", 0), int(skill["tornSoulTurns"]))
        logs.append(f"{target['name']} 뜯긴 영혼 ({skill['tornSoulTurns']}턴 · 방어력 -50% · 선공 불가)")

    if skill.get("atkDownTurns") and skill.get("atkDownPct"):
        target["atkDownTurns"] = max(target.get("atkDownTurns", 0), skill["atkDownTurns"])
        target["atkDownPct"] = max(target.get("atkDownPct", 0), skill["atkDownPct"])
        logs.append(f"{target['name']} 공격력 -{skill['atkDownPct']}% ({skill['atkDownTurns']}턴)")

    if skill.get("poisonTurns"):
        base_pow = actor["magPower"] if skill.get("scalingStat") == "magAtk" else actor["physPower"]
        p_dmg = max(5, round(base_pow * skill.get("poisonRatio", 0.45)))
        target["poisonTurns"] = max(target.get("poisonTurns", 0), skill["poisonTurns"])
        target["poisonDmg"] = max(target.get("poisonDmg", 0), p_dmg)
        logs.append(f"{target['name']} 중독 ({target['poisonDmg']}/턴 · {skill['poisonTurns']}턴)")
        _record_hunter_poison(actor, logs, is_pvp=is_pvp)


def _apply_buff_stats(unit: dict[str, Any], skill: dict[str, Any]) -> None:
    turns = skill.get("buffTurns", 2)
    unit["buffTurns"] = max(unit.get("buffTurns", 0), turns)
    unit["dodgeBonusPct"] = max(unit.get("dodgeBonusPct", 0), skill.get("dodgeBonusPct", 0))
    unit["critChanceBonus"] = max(unit.get("critChanceBonus", 0), skill.get("critChanceBonus", 0))
    unit["critDmgBonus"] = max(unit.get("critDmgBonus", 0), skill.get("critDmgBonus", 0))
    unit["damageBuffPct"] = max(unit.get("damageBuffPct", 0), skill.get("damageBuffPct", 0))
    unit["vulnPct"] = max(unit.get("vulnPct", 0), skill.get("vulnPct", 0))


def _can_actor_promote_hidden(actor: dict[str, Any]) -> bool:
    """계정당 히든 직업은 1개만 보유할 수 있다."""
    if actor.get("isBot") or not actor.get("userId"):
        return False
    if actor.get("classId") in HIDDEN_CLASS_IDS:
        return False
    tp = get_player(actor["userId"])
    slot_idx = int(tp.get("slotIndex", 0)) if tp else None
    return not account_has_hidden_class(actor["userId"], exclude_slot=slot_idx)


def _promote_hidden(actor: dict[str, Any], new_class_id: str, reason_text: str, logs: list[str]) -> None:
    if new_class_id in HIDDEN_CLASS_IDS and not _can_actor_promote_hidden(actor):
        return
    new_meta = get_class_meta(new_class_id)
    old_meta = get_class_meta(actor.get("classId"))
    actor["classId"] = new_class_id
    actor["advancementTier2"] = None
    actor["promotedTo"] = new_meta["name"]
    actor["promotedReason"] = reason_text
    actor["skills"] = list(new_meta["skills"])[:3]
    base_player_name = actor["name"].rsplit(" (", 1)[0] if " (" in actor.get("name", "") else actor.get("name", "")
    actor["name"] = f"{base_player_name} ({new_meta['name']})"
    if new_class_id == "saint":
        actor["healBonusPct"] = float(actor.get("healBonusPct", 0.0)) + 40.0
        actor["shieldBonusPct"] = float(actor.get("shieldBonusPct", 0.0)) + 40.0
        actor["regenPct"] = float(actor.get("regenPct", 0.0)) + 6.0
    elif new_class_id == "shaman":
        actor["statusProcBonus"] = float(actor.get("statusProcBonus", 0.0)) + 0.25
    elif new_class_id == "poison_king":
        actor["seepingPoison"] = True
    elif new_class_id == "predator":
        actor["predatorStacks"] = max(0, int(actor.get("predatorStacks", 0)))
    elif new_class_id == "undead":
        actor["lifestealBonusPct"] = float(actor.get("lifestealBonusPct", 0.0)) + 12.0
        actor["undying"] = True
    elif new_class_id == "brawler":
        is_unarmed = bool(actor.get("unarmed"))
        actor["alwaysPriority"] = is_unarmed
        actor["passiveDmgReducePct"] = 15.0 if is_unarmed else 0.0
    elif new_class_id == "pirate":
        actor["ignoreDefBonusPct"] = float(actor.get("ignoreDefBonusPct", 0.0)) + 10.0
        actor["regenPct"] = float(actor.get("regenPct", 0.0)) + 4.0
        actor["goldBonusPct"] = 30.0
    elif new_class_id == "spiritist":
        actor["statusProcBonus"] = float(actor.get("statusProcBonus", 0.0)) + 0.15
        actor["turnStmRegen"] = int(actor.get("turnStmRegen", 0)) + 4
    elif new_class_id == "golem":
        actor["physPower"] = 0
        actor["magPower"] = 0
        actor["maxStm"] = 0
        actor["stm"] = 0
        actor["critImmune"] = True
        actor["statusImmune"] = True
        actor["regenPct"] = float(actor.get("regenPct", 0.0)) + 7.5
        _clear_negative_statuses(actor)

    tp = get_player(actor["userId"])
    if tp:
        old_base = old_meta["baseStats"]
        new_base = new_meta["baseStats"]
        invested = {k: max(0, int(tp["baseStats"].get(k, 0)) - int(old_base.get(k, 0))) for k in new_base}
        tp["classId"] = new_class_id
        tp["advancementTier1"] = None
        tp["advancementTier2"] = None
        tp["advancementTier3"] = None
        if new_class_id == "golem":
            refund = invested.get("physAtk", 0) + invested.get("magAtk", 0)
            if refund > 0:
                tp["statPoints"] = int(tp.get("statPoints", 0)) + refund
            invested["physAtk"] = 0
            invested["magAtk"] = 0
            invested["vit"] = invested.get("vit", 0) + invested.get("stm", 0)
            invested["stm"] = 0
        tp["baseStats"] = {k: int(new_base[k]) + invested[k] for k in new_base}
        set_player(tp)
    if is_rare_class(new_class_id):
        logs.append(f"✨ {reason_text} — {actor['name']}이(가) 희귀 직업 [{new_meta['name']}](으)로 각성했습니다!")
    else:
        logs.append(f"★ {reason_text} — {actor['name']}이(가) 히든 직업 [{new_meta['name']}](으)로 전직했습니다!")


def _add_predator_stack(actor: dict[str, Any], amount: int, logs: list[str], *, source: str = "끝없는 포식") -> int:
    if amount <= 0 or actor.get("isBot") or not actor.get("userId") or actor.get("classId") != "predator":
        return 0
    tp = get_player(actor["userId"])
    if not tp or tp.get("classId") != "predator":
        return 0
    rec = tp.setdefault("statsRecord", {})
    prev = max(0, int(rec.get("predatorStacks", 0)))
    nxt = prev + amount
    rec["predatorStacks"] = nxt
    set_player(tp)
    actor["predatorStacks"] = nxt
    if nxt > prev:
        logs.append(f"{actor['name']} [{source}] 포식 스택 +{nxt - prev} (현재 {nxt} · 물공/체력 +{round(nxt * 0.1, 1):g}%)")
    return nxt - prev


def _add_poison_stack(target: dict[str, Any], amount: int, logs: list[str], *, max_stacks: int = 10, source: str = "") -> int:
    if target["hp"] <= 0 or amount <= 0:
        return 0
    if _is_status_immune(target):
        logs.append(f"{target['name']} [부동(不動)] 중독 면역!")
        return 0
    prev = int(target.get("poisonStacks", 0))
    nxt = min(max_stacks, prev + amount)
    target["poisonStacks"] = nxt
    target["poisonTurns"] = max(int(target.get("poisonTurns", 0)), 2)
    tag = f"[{source}] " if source else ""
    if nxt > prev:
        logs.append(f"{target['name']} {tag}중독 +{nxt - prev}스택 (현재 {nxt}/{max_stacks}스택 · 턴당 {nxt * 2.5:g}%)")
    else:
        logs.append(f"{target['name']} {tag}중독 최대 유지 ({max_stacks}/{max_stacks}스택)")
    return nxt - prev


def _record_hunter_poison(actor: dict[str, Any], logs: list[str], *, is_pvp: bool = False) -> None:
    if (
        is_pvp
        or actor.get("isBot")
        or not actor.get("userId")
        or actor.get("classId") != "archer"
        or actor.get("advancementTier2") != "arc_t2_hunter"
    ):
        return
    tp = get_player(actor["userId"])
    if not tp or tp.get("classId") != "archer" or tp.get("advancementTier2") != "arc_t2_hunter":
        return
    rec = tp.setdefault("statsRecord", {})
    cnt = int(rec.get("hunterPoisonCount", 0)) + 1
    rec["hunterPoisonCount"] = cnt
    set_player(tp)
    if cnt >= 100:
        _promote_hidden(actor, "poison_king", "사냥꾼 중독 100회 달성", logs)


def _check_hidden_unlocks_on_kill(
    actor: dict[str, Any],
    target: dict[str, Any],
    skill: dict[str, Any] | None,
    logs: list[str],
    *,
    is_pvp: bool = False,
    hp_snapshot: int | None = None,
) -> None:
    if is_pvp or actor.get("isBot") or not actor.get("userId") or target["hp"] > 0:
        return
    mob_id = target.get("monsterId")
    mob = get_monster_by_id(mob_id) if mob_id else None

    # 희귀 직업 무투가: 전사로 장비 없이 오크 처치
    if (
        actor.get("classId") == "warrior"
        and actor.get("unarmed")
        and mob_id in ("orc", "orc_chieftain", "orc_warlord")
    ):
        _promote_hidden(actor, "brawler", "맨손으로 강적 처치", logs)
        return

    is_boss = bool(mob and mob.get("isBoss"))
    if not is_boss:
        return

    # 주술사: 흑마법사 + 체력 5% 미만에서 보스 막타 (흡혈 전 체력 스냅샷 포함)
    hp_val = hp_snapshot if hp_snapshot is not None else actor["hp"]
    low_hp = (0 < hp_val < actor["maxHp"] * 0.05) or (0 < actor["hp"] < actor["maxHp"] * 0.05)
    if (
        actor.get("classId") == "mage"
        and actor.get("advancementTier2") == "mag_t2_warlock"
        and low_hp
    ):
        _promote_hidden(actor, "shaman", "흑마법사 체력 5% 미만 보스 처치", logs)
        return

    # 히든 직업 골렘: 기사로 잊혀진 골렘 25회 처치
    if (
        actor.get("classId") == "warrior"
        and actor.get("advancementTier2") == "war_t2_knight"
        and mob_id == "faded_ancient_golem"
    ):
        tp = get_player(actor["userId"])
        if tp and tp.get("classId") == "warrior" and tp.get("advancementTier2") == "war_t2_knight":
            rec = tp.setdefault("statsRecord", {})
            cnt = int(rec.get("knightGolemKills", 0)) + 1
            rec["knightGolemKills"] = cnt
            set_player(tp)
            req = HIDDEN_UNLOCK_REQ["golem_knight_kills"]
            if cnt >= req:
                _promote_hidden(actor, "golem", f"기사로 잊혀진 골렘 {req}회 처치", logs)
            else:
                logs.append(f"잊혀진 골렘 처치 기록 ({cnt}/{req})")
        return

    # 성자: 고행자로 신성의 대리인 처치
    if (
        actor.get("classId") == "priest"
        and actor.get("advancementTier2") == "pri_t2_ascetic"
        and mob_id == "divine_emissary"
    ):
        _promote_hidden(actor, "saint", "신성의 대리인 처치", logs)


_ARROW_ORDER = ("arrow_silver", "arrow_fire", "arrow_iron")
_BULLET_ORDER = ("bullet_shock", "bullet_ap", "bullet_lead")


def _consume_archer_ammo(actor: dict[str, Any], logs: list[str]) -> dict[str, Any] | None:
    """궁수/독왕 물리 공격 시 보유 중인 화살·총탄 1발을 자동 소모하고 효과를 반환."""
    if actor.get("isBot") or not actor.get("userId") or actor.get("classId") not in ("archer", "poison_king"):
        return None
    record = get_player(actor["userId"])
    if not record:
        return None
    cons = record.get("consumables") or {}
    order = (
        (*_BULLET_ORDER, *_ARROW_ORDER)
        if actor.get("advancementTier2") == "arc_t2_gunslinger"
        else (*_ARROW_ORDER, *_BULLET_ORDER)
    )
    for aid in order:
        if int(cons.get(aid, 0)) > 0:
            cons[aid] = int(cons[aid]) - 1
            record["consumables"] = cons
            set_player(record)
            item = get_consumable_by_id(aid)
            if item:
                logs.append(f"{actor['name']} [{item['name']}] 사용 (남은 {cons[aid]}발)")
            return item
    return None


def _apply_ammo_status(ammo: dict[str, Any] | None, target: dict[str, Any], logs: list[str], status_proc_bonus: float = 0.0) -> None:
    if not ammo or target["hp"] <= 0:
        return
    if _is_status_immune(target):
        return
    if ammo.get("burnProcChance") and random.random() < min(1.0, float(ammo["burnProcChance"]) + status_proc_bonus):
        target["burnTurns"] = max(target.get("burnTurns", 0), 2)
        logs.append(f"{target['name']} [{ammo['name']}] 화상 (2턴 · 턴당 5% + 마법 피해 -20%)")
    if ammo.get("paralyzeProcChance") and random.random() < min(1.0, float(ammo["paralyzeProcChance"]) + status_proc_bonus):
        target["paralyzeTurns"] = max(target.get("paralyzeTurns", 0), 2)
        logs.append(f"{target['name']} [{ammo['name']}] 마비 (2턴 · 30% 공격 불가)")


def _calc_stm_cost(actor: dict[str, Any], skill: dict[str, Any]) -> int:
    cost = int(skill.get("stmCost", 0))
    if cost <= 0:
        return 0
    red = float(actor.get("stmCostReducePct", 0.0))
    if red > 0:
        return max(1, round(cost * max(0.0, 1.0 - red / 100.0)))
    return cost


def _apply_conditional_dmg_mods(
    actor: dict[str, Any],
    target: dict[str, Any],
    dmg: int,
    skill: dict[str, Any] | None = None,
) -> int:
    if dmg <= 0:
        return dmg
    mult = 1.0
    if skill and skill.get("executeHpPct") and skill.get("executeBonusPct"):
        if target["maxHp"] > 0 and target["hp"] <= target["maxHp"] * (float(skill["executeHpPct"]) / 100.0):
            mult += float(skill["executeBonusPct"]) / 100.0
    if actor.get("executeBonusPct", 0.0) > 0 and target["maxHp"] > 0 and target["hp"] <= target["maxHp"] * 0.4:
        mult += float(actor["executeBonusPct"]) / 100.0
    if actor.get("firstTurnDmgPct", 0.0) > 0 and int(actor.get("combatTurn", 1)) == 1:
        mult += float(actor["firstTurnDmgPct"]) / 100.0
    if actor.get("lowHpDmgPct", 0.0) > 0 and actor["maxHp"] > 0 and actor["hp"] <= actor["maxHp"] * 0.5:
        mult += float(actor["lowHpDmgPct"]) / 100.0
    return max(1, round(dmg * mult)) if mult != 1.0 else dmg


def _lifesteal_tag(unit: dict[str, Any]) -> str:
    has_eng = "eng_leech" in (unit.get("engravings") or [])
    if unit.get("classId") == "undead":
        return "집념 · 흡혈 각인" if has_eng else "집념"
    return "흡혈 각인"


def _undying_tag(unit: dict[str, Any]) -> str:
    has_eng = "eng_undying" in (unit.get("engravings") or [])
    if unit.get("classId") == "undead":
        return "집념 · 불굴 각인" if has_eng else "집념"
    return "불굴 각인"


def _execute_skill(
    actor: dict[str, Any],
    skill: dict[str, Any],
    allies: list[dict[str, Any]],
    enemies: list[dict[str, Any]],
    logs: list[str],
    preferred_target_id: str | None = None,
    *,
    is_pvp: bool = False,
) -> None:
    kind = skill.get("kind")
    if kind == "tbd" or skill.get("disabled"):
        logs.append(f"{actor['name']} · 아직 미정인 스킬입니다.")
        return

    actor["stm"] = max(0, actor["stm"] - _calc_stm_cost(actor, skill))
    if skill.get("cooldown", 0) > 0:
        actor["cooldowns"][skill["id"]] = skill["cooldown"]

    # 체력 소모 (광전사 광란 / 고행자 고행의 매 등)
    if skill.get("hpCostPct"):
        cost = max(1, round(actor["maxHp"] * (skill["hpCostPct"] / 100.0)))
        actor["hp"] = max(1, actor["hp"] - cost)
        logs.append(f"{actor['name']} 체력 -{cost} 소모")

    def _calc_heal(unit: dict[str, Any], amount: float) -> int:
        mult = 1.0 + float(unit.get("healBonusPct", 0.0)) / 100.0
        return max(1, round(amount * mult))

    def _calc_shield(unit: dict[str, Any], amount: float) -> int:
        mult = 1.0 + float(unit.get("shieldBonusPct", 0.0)) / 100.0
        return max(1, round(amount * mult))

    def _on_hit_engravings(attacker: dict[str, Any], tgt: dict[str, Any], dealt: int) -> None:
        if dealt > 0 and attacker.get("lifestealBonusPct", 0.0) > 0:
            drain = max(1, round(dealt * (attacker["lifestealBonusPct"] / 100.0)))
            attacker["hp"] = min(attacker["maxHp"], attacker["hp"] + drain)
            logs.append(f"{attacker['name']} [{_lifesteal_tag(attacker)}] 체력 +{drain}")
        if tgt["hp"] <= 0:
            return
        sp_bonus = float(attacker.get("statusProcBonus", 0.0))
        if attacker.get("burnProcChance", 0.0) > 0 and random.random() < min(1.0, attacker["burnProcChance"] + sp_bonus):
            tgt["burnTurns"] = max(tgt.get("burnTurns", 0), 2)
            logs.append(f"{tgt['name']} [화염 각인] 화상 (2턴 · 턴당 5% + 마법 피해 -20%)")
        if attacker.get("freezeProcChance", 0.0) > 0 and random.random() < min(1.0, attacker["freezeProcChance"] + sp_bonus):
            tgt["freezeTurns"] = max(tgt.get("freezeTurns", 0), 2)
            logs.append(f"{tgt['name']} [빙결 각인] 빙결 (2턴)")
        if attacker.get("paralyzeProcChance", 0.0) > 0 and random.random() < min(1.0, attacker["paralyzeProcChance"] + sp_bonus):
            tgt["paralyzeTurns"] = max(tgt.get("paralyzeTurns", 0), 2)
            logs.append(f"{tgt['name']} [뇌전 각인] 마비 (2턴)")
        if attacker.get("poisonProcChance", 0.0) > 0 and random.random() < min(1.0, attacker["poisonProcChance"] + sp_bonus):
            base_pow = max(attacker["physPower"], attacker["magPower"])
            pdmg = max(5, round(base_pow * 0.35))
            tgt["poisonTurns"] = max(tgt.get("poisonTurns", 0), 2)
            tgt["poisonDmg"] = max(tgt.get("poisonDmg", 0), pdmg)
            logs.append(f"{tgt['name']} [맹독 각인] 중독 ({tgt['poisonDmg']}/턴 · 물리 피해 -20% · 2턴)")
            _record_hunter_poison(attacker, logs, is_pvp=is_pvp)

    def _hit_reactions(attacker: dict[str, Any], tgt: dict[str, Any], mit: dict[str, Any]) -> None:
        if mit.get("triggeredUndying"):
            logs.append(f"{tgt['name']} [{_undying_tag(tgt)}] 치명적인 피해를 버텨 체력 1로 생존!")
        if tgt.get("parryTurns", 0) > 0 and tgt.get("reflectPct", 0) > 0 and attacker["hp"] > 0:
            if tgt.get("reflectIncoming"):
                pre_mit = int(mit.get("hpLost", 0)) + int(mit.get("absorbedByShield", 0)) + int(mit.get("reducedBySkill", 0))
                reflected = max(1, round(pre_mit * (tgt["reflectPct"] / 100.0)))
                r_mit = apply_damage_with_mitigation(attacker, reflected)
                logs.append(f"{tgt['name']} [반격] -> {attacker['name']} {r_mit['hpLost']} 반사!")
                if r_mit.get("triggeredUndying"):
                    logs.append(f"{attacker['name']} [{_undying_tag(attacker)}] 체력 1로 생존!")
            else:
                counter_raw = max(1, round(tgt["physPower"] * (tgt["reflectPct"] / 100.0)))
                c_res = resolve_damage(
                    raw_power=counter_raw,
                    target_def=attacker["def"],
                    crit_chance=tgt["critChance"],
                    crit_damage=tgt["critDamage"],
                    target_crit_immune=bool(attacker.get("critImmune") or attacker.get("classId") == "golem"),
                )
                if not c_res["dodged"]:
                    c_mit = apply_damage_with_mitigation(attacker, c_res["damage"])
                    logs.append(f"{tgt['name']} [패링 반격] -> {attacker['name']} {c_mit['hpLost']}!")
                    if c_mit.get("triggeredUndying"):
                        logs.append(f"{attacker['name']} [{_undying_tag(attacker)}] 체력 1로 생존!")
        elif tgt.get("reflectTurns", 0) > 0 and tgt.get("reflectPct", 0) > 0 and mit["hpLost"] > 0 and attacker["hp"] > 0:
            reflected = max(1, round(mit["hpLost"] * (tgt["reflectPct"] / 100.0)))
            r_mit = apply_damage_with_mitigation(attacker, reflected)
            logs.append(f"{tgt['name']} [카운터] -> {attacker['name']} {r_mit['hpLost']} 반사!")
        elif tgt.get("guardTurns", 0) > 0 and tgt.get("guardReflectPct", 0) > 0 and mit["hpLost"] > 0 and attacker["hp"] > 0:
            reflected = max(1, round(mit["hpLost"] * (tgt["guardReflectPct"] / 100.0)))
            r_mit = apply_damage_with_mitigation(attacker, reflected)
            logs.append(f"{tgt['name']} [반격 각인] -> {attacker['name']} {r_mit['hpLost']} 반사!")

    # 흉내쟁이 고정 스킬: 4종 초월기 중 무작위 1종 발동
    if kind == "mimic":
        roll = random.choice(("strike", "rapid", "mana", "holy"))
        if roll == "holy":
            amt = _calc_heal(actor, actor["maxHp"] * 0.60)
            actor["hp"] = min(actor["maxHp"], actor["hp"] + amt)
            logs.append(f"{actor['name']} [흉내 → 초(超)-성광] -> 체력 +{amt}")
            return

        living = [e for e in enemies if e["hp"] > 0]
        target = next((e for e in living if e["id"] == preferred_target_id), None) or (living[0] if living else None)
        if not target:
            return
        raw_power = actor["physPower"] + actor["magPower"]
        phys_atk_down = _get_atk_down_pct(actor, "physical")
        mag_atk_down = _get_atk_down_pct(actor, "magical")
        target_def_down = _get_def_down_pct(target)
        target_dodge = _effective_dodge_pct(target)
        target_vuln = target["vulnPct"] if target.get("buffTurns", 0) > 0 else 0
        extra_cc = actor["critChanceBonus"] if actor.get("buffTurns", 0) > 0 else 0
        extra_cd = actor["critDmgBonus"] if actor.get("buffTurns", 0) > 0 else 0
        dmg_buff = actor["damageBuffPct"] if actor.get("buffTurns", 0) > 0 else 0
        ign_def = float(actor.get("ignoreDefBonusPct", 0.0))

        if roll == "strike":
            res = resolve_damage(
                raw_power=raw_power,
                target_def=target["def"],
                target_dodge_pct=target_dodge,
                target_def_down_pct=target_def_down,
                target_vuln_pct=target_vuln,
                ignore_def_pct=ign_def,
                attacker_atk_down_pct=phys_atk_down,
                crit_chance=actor["critChance"],
                crit_damage=actor["critDamage"],
                extra_crit_chance=extra_cc,
                extra_crit_damage=extra_cd,
                attacker_dmg_buff_pct=dmg_buff,
                multiplier=6.0,
                target_crit_immune=bool(target.get("critImmune") or target.get("classId") == "golem"),
            )
            if res["dodged"]:
                logs.append(f"{actor['name']} [흉내 → 초(超)-일격] -> {target['name']} 회피!")
            else:
                mit = apply_damage_with_mitigation(target, res["damage"])
                logs.append(f"{actor['name']} [흉내 → 초(超)-일격] -> {target['name']} {mit['hpLost']}{' 치명타!' if res['isCrit'] else ''}")
                _hit_reactions(actor, target, mit)
                _on_hit_engravings(actor, target, mit["hpLost"])
            return

        if roll == "rapid":
            hits = random.randint(3, 5)
            total_dmg = 0
            crits = 0
            dodges = 0
            for _ in range(hits):
                if target["hp"] <= 0:
                    break
                res = resolve_damage(
                    raw_power=raw_power,
                    target_def=target["def"],
                    target_dodge_pct=target_dodge,
                    target_def_down_pct=target_def_down,
                    target_vuln_pct=target_vuln,
                    ignore_def_pct=ign_def,
                    attacker_atk_down_pct=phys_atk_down,
                    crit_chance=actor["critChance"],
                    crit_damage=actor["critDamage"],
                    extra_crit_chance=extra_cc,
                    extra_crit_damage=extra_cd,
                    attacker_dmg_buff_pct=dmg_buff,
                    multiplier=1.25,
                    target_crit_immune=bool(target.get("critImmune") or target.get("classId") == "golem"),
                )
                if res["dodged"]:
                    dodges += 1
                    continue
                mit = apply_damage_with_mitigation(target, res["damage"])
                total_dmg += mit["hpLost"]
                if mit.get("triggeredUndying"):
                    logs.append(f"{target['name']} [{_undying_tag(target)}] 치명적인 피해를 버텨 체력 1로 생존!")
                if res["isCrit"]:
                    crits += 1
            crit_txt = f" (치명타 {crits})" if crits > 0 else ""
            dodge_txt = f" (회피 {dodges})" if dodges > 0 else ""
            logs.append(f"{actor['name']} [흉내 → 초(超)-속사] {hits}타 -> {target['name']} {total_dmg}{crit_txt}{dodge_txt}")
            _on_hit_engravings(actor, target, total_dmg)
            return

        # mana: 450% 마법 피해 + 화상/빙결/마비 중 1종 2턴
        res = resolve_damage(
            raw_power=raw_power,
            target_def=target["def"],
            target_dodge_pct=target_dodge,
            target_def_down_pct=target_def_down,
            target_vuln_pct=target_vuln,
            ignore_def_pct=ign_def,
            attacker_atk_down_pct=mag_atk_down,
            crit_chance=actor["critChance"],
            crit_damage=actor["critDamage"],
            extra_crit_chance=extra_cc,
            extra_crit_damage=extra_cd,
            attacker_dmg_buff_pct=dmg_buff,
            multiplier=4.5,
            target_crit_immune=bool(target.get("critImmune") or target.get("classId") == "golem"),
        )
        if res["dodged"]:
            logs.append(f"{actor['name']} [흉내 → 초(超)-마나샷] -> {target['name']} 회피!")
            return
        mit = apply_damage_with_mitigation(target, res["damage"])
        logs.append(f"{actor['name']} [흉내 → 초(超)-마나샷] -> {target['name']} {mit['hpLost']}{' 치명타!' if res['isCrit'] else ''}")
        _hit_reactions(actor, target, mit)
        if target["hp"] > 0:
            if _is_status_immune(target):
                logs.append(f"{target['name']} [부동(不動)] 상태이상 면역!")
            else:
                st = random.choice(("burn", "freeze", "paralyze"))
                if st == "burn":
                    target["burnTurns"] = max(target.get("burnTurns", 0), 2)
                    logs.append(f"{target['name']} 화상 (2턴 · 턴당 체력 5% + 마법 피해 -20%)")
                elif st == "freeze":
                    target["freezeTurns"] = max(target.get("freezeTurns", 0), 2)
                    logs.append(f"{target['name']} 빙결 (2턴 · 선공 불가/공격 -20%)")
                else:
                    target["paralyzeTurns"] = max(target.get("paralyzeTurns", 0), 2)
                    logs.append(f"{target['name']} 마비 (2턴 · 30% 공격 불가)")
            _on_hit_engravings(actor, target, mit["hpLost"])
        return

    # 자가 회복 (모험가 응급 처치 / 고행자 인내)
    if kind == "heal_pct":
        amt = _calc_heal(actor, actor["maxHp"] * (skill["healMaxHpPct"] / 100.0))
        actor["hp"] = min(actor["maxHp"], actor["hp"] + amt)
        extra = ""
        if skill.get("shieldMaxHpPct"):
            sh = round(actor["maxHp"] * (skill["shieldMaxHpPct"] / 100.0))
            actor["shield"] += sh
            extra = f", 보호막 +{sh}"
        logs.append(f"{actor['name']} [{skill['name']}] -> 체력 +{amt}{extra}")
        return

    # 사제 치유의 기도
    if kind == "heal_hybrid":
        alive = sorted([a for a in allies if a["hp"] > 0], key=lambda a: a["hp"] / a["maxHp"])
        if not alive:
            return
        t = alive[0]
        amt = _calc_heal(actor, t["maxHp"] * (skill["healMaxHpPct"] / 100.0) + actor["magPower"] * skill.get("multiplier", 1.0))
        t["hp"] = min(t["maxHp"], t["hp"] + amt)
        logs.append(f"{actor['name']} [{skill['name']}] -> {t['name']} 체력 +{amt}")
        return

    # 사제 축복 / 비숍 성광 치유 / 성자 구원의 빛
    if kind == "sanctuary":
        for a in [x for x in allies if x["hp"] > 0]:
            heal = _calc_heal(actor, a["maxHp"] * (skill["healMaxHpPct"] / 100.0) + actor["magPower"] * skill.get("magHealRatio", 0.0))
            a["hp"] = min(a["maxHp"], a["hp"] + heal)
            sh = 0
            if skill.get("shieldMaxHpPct"):
                sh = _calc_shield(actor, a["maxHp"] * (skill["shieldMaxHpPct"] / 100.0))
                a["shield"] += sh
            if skill.get("cleanse"):
                a["stunTurns"] = 0
                a["poisonTurns"] = 0
                a["poisonPct"] = 0.0
                a["poisonStacks"] = 0
                a["burnTurns"] = 0
                a["bleedTurns"] = 0
                a["freezeTurns"] = 0
                a["paralyzeTurns"] = 0
                a["tornSoulTurns"] = 0
                a["atkDownTurns"] = 0
                a["defDownTurns"] = 0
            logs.append(f"{actor['name']} [{skill['name']}] -> {a['name']} 회복+{heal}{f', 보호막+{sh}' if sh else ''}")
        return

    # 성자 기적 (전체 피해 +30%, 받는 피해 -35%, 체력 30% 회복)
    if kind == "saint_miracle":
        for a in [x for x in allies if x["hp"] > 0]:
            _apply_buff_stats(a, skill)
            a["dmgReduceTurns"] = max(a.get("dmgReduceTurns", 0), skill.get("dmgReduceTurns", 2))
            a["dmgReducePct"] = max(a.get("dmgReducePct", 0), skill.get("dmgReducePct", 35))
            heal = _calc_heal(actor, a["maxHp"] * (skill.get("healMaxHpPct", 30) / 100.0))
            a["hp"] = min(a["maxHp"], a["hp"] + heal)
            logs.append(f"{actor['name']} [{skill['name']}] -> {a['name']} 회복+{heal} · 피해+{skill.get('damageBuffPct', 30)}% · 받는피해-{skill.get('dmgReducePct', 35)}%")
        return

    # 주술사 오행진 (전체 적 340% 마법 피해 + 화상/빙결/마비/독 중 1종 2턴)
    if kind == "shaman_five_elements":
        living_enemies = [e for e in enemies if e["hp"] > 0]
        if not living_enemies:
            return
        mult = float(skill.get("multiplier", 3.4))
        logs.append(f"{actor['name']} [오행진] 발동! ({round(mult * 100)}% 전체 마법 피해)")
        for target in living_enemies:
            res = resolve_damage(
                raw_power=actor["magPower"],
                target_def=target["def"],
                target_dodge_pct=_effective_dodge_pct(target),
                target_def_down_pct=_get_def_down_pct(target),
                target_vuln_pct=target["vulnPct"] if target.get("buffTurns", 0) > 0 else 0,
                ignore_def_pct=float(actor.get("ignoreDefBonusPct", 0.0)),
                attacker_atk_down_pct=_get_atk_down_pct(actor, "magical"),
                crit_chance=actor["critChance"],
                crit_damage=actor["critDamage"],
                extra_crit_chance=actor["critChanceBonus"] if actor.get("buffTurns", 0) > 0 else 0,
                extra_crit_damage=actor["critDmgBonus"] if actor.get("buffTurns", 0) > 0 else 0,
                attacker_dmg_buff_pct=actor["damageBuffPct"] if actor.get("buffTurns", 0) > 0 else 0,
                multiplier=mult,
                target_crit_immune=bool(target.get("critImmune") or target.get("classId") == "golem"),
            )
            if res["dodged"]:
                logs.append(f"  └ {target['name']} 회피!")
                continue
            mit = apply_damage_with_mitigation(target, res["damage"])
            target["lastDamagedById"] = actor["id"]
            crit_txt = " 치명타!" if res["isCrit"] else ""
            st_name = ""
            if target["hp"] > 0:
                if _is_status_immune(target):
                    st_name = " · [부동(不動)] 상태이상 면역!"
                else:
                    elem = random.choice(("burn", "freeze", "paralyze", "poison"))
                    if elem == "burn":
                        target["burnTurns"] = max(target.get("burnTurns", 0), 2)
                        st_name = " · 화상 2턴(턴당 5% + 마법 피해 -20%)"
                    elif elem == "freeze":
                        target["freezeTurns"] = max(target.get("freezeTurns", 0), 2)
                        st_name = " · 빙결 2턴(선공 불가 + 공격력 -20%)"
                    elif elem == "paralyze":
                        target["paralyzeTurns"] = max(target.get("paralyzeTurns", 0), 2)
                        st_name = " · 마비 2턴(30% 공격 불가)"
                    else:
                        target["poisonTurns"] = max(target.get("poisonTurns", 0), 2)
                        target["poisonPct"] = max(float(target.get("poisonPct", 0.0)), 5.0)
                        st_name = " · 독 2턴(턴당 5% + 물리 피해 -20%)"
            logs.append(f"  └ {target['name']} {mit['hpLost']}{crit_txt}{st_name}")
            _hit_reactions(actor, target, mit)
            _on_hit_engravings(actor, target, mit["hpLost"])
            _check_hidden_unlocks_on_kill(actor, target, skill, logs, is_pvp=is_pvp)
        return

    # 망자 2스킬: 망령의 저주 (체력 20% 소모 + 상대에게 화상·빙결·마비·맹독 부여)
    if kind == "undead_curse":
        living_enemies = [e for e in enemies if e["hp"] > 0]
        target = next((e for e in living_enemies if e["id"] == preferred_target_id), None) or (living_enemies[0] if living_enemies else None)
        if not target:
            return
        if _is_status_immune(target):
            logs.append(f"{actor['name']} [망령의 저주] -> {target['name']} [부동(不動)] 상태이상 면역!")
            return
        turns = int(skill.get("durationTurns", 3))
        target["burnTurns"] = max(target.get("burnTurns", 0), turns)
        target["freezeTurns"] = max(target.get("freezeTurns", 0), turns)
        target["paralyzeTurns"] = max(target.get("paralyzeTurns", 0), turns)
        target["poisonTurns"] = max(target.get("poisonTurns", 0), turns)
        target["poisonPct"] = max(float(target.get("poisonPct", 0.0)), 5.0)
        target["lastDamagedById"] = actor["id"]
        logs.append(f"{actor['name']} [망령의 저주] -> {target['name']} 화상·빙결·마비·맹독 부여 (각 {turns}턴)")
        return

    # 망자 3스킬: 영혼 수확 (200% 물리 피해 + 상대 상태이상 1개당 +80%, 최대 600%)
    if kind == "undead_reap":
        living_enemies = [e for e in enemies if e["hp"] > 0]
        target = next((e for e in living_enemies if e["id"] == preferred_target_id), None) or (living_enemies[0] if living_enemies else None)
        if not target:
            return
        status_cnt = sum([
            1 if target.get("burnTurns", 0) > 0 else 0,
            1 if target.get("bleedTurns", 0) > 0 else 0,
            1 if target.get("freezeTurns", 0) > 0 else 0,
            1 if target.get("paralyzeTurns", 0) > 0 else 0,
            1 if (target.get("poisonTurns", 0) > 0 or int(target.get("poisonStacks", 0)) > 0) else 0,
            1 if target.get("tornSoulTurns", 0) > 0 else 0,
        ])
        base_mult = float(skill.get("multiplier", 2.0))
        bonus_mult = float(skill.get("bonusPerStatusPct", 80)) / 100.0
        mult = base_mult + status_cnt * bonus_mult
        pre_kill_hp = actor["hp"]
        res = resolve_damage(
            raw_power=actor["physPower"],
            target_def=target["def"],
            target_dodge_pct=_effective_dodge_pct(target),
            target_def_down_pct=_get_def_down_pct(target),
            target_vuln_pct=target["vulnPct"] if target.get("buffTurns", 0) > 0 else 0,
            ignore_def_pct=float(actor.get("ignoreDefBonusPct", 0.0)),
            attacker_atk_down_pct=_get_atk_down_pct(actor, "physical"),
            crit_chance=actor["critChance"],
            crit_damage=actor["critDamage"],
            extra_crit_chance=actor["critChanceBonus"] if actor.get("buffTurns", 0) > 0 else 0,
            extra_crit_damage=actor["critDmgBonus"] if actor.get("buffTurns", 0) > 0 else 0,
            attacker_dmg_buff_pct=actor["damageBuffPct"] if actor.get("buffTurns", 0) > 0 else 0,
            multiplier=mult,
            target_crit_immune=bool(target.get("critImmune") or target.get("classId") == "golem"),
        )
        if res["dodged"]:
            logs.append(f"{actor['name']} [영혼 수확] -> {target['name']} 회피!")
            return
        hit_dmg = _apply_conditional_dmg_mods(actor, target, res["damage"], skill)
        mit = apply_damage_with_mitigation(target, hit_dmg)
        target["lastDamagedById"] = actor["id"]
        crit_txt = " 치명타!" if res["isCrit"] else ""
        if status_cnt > 0:
            label = f"영혼 수확 · 상태이상 {status_cnt}개({round(mult * 100)}%)"
        else:
            label = f"영혼 수확 ({round(mult * 100)}%)"
        logs.append(f"{actor['name']} [{label}] -> {target['name']} {mit['hpLost']}{crit_txt}")
        _hit_reactions(actor, target, mit)
        _on_hit_engravings(actor, target, mit["hpLost"])
        if target["hp"] <= 0:
            _check_hidden_unlocks_on_kill(actor, target, skill, logs, is_pvp=is_pvp, hp_snapshot=pre_kill_hp)
        return

    # 비숍 신의 가호 / 주교 후보 격려의 기도
    if kind == "party_buff":
        stm_gain = int(skill.get("restoreStm", 0))
        for a in [x for x in allies if x["hp"] > 0]:
            _apply_buff_stats(a, skill)
            if skill.get("shieldMaxHpPct"):
                sh = _calc_shield(actor, a["maxHp"] * (skill["shieldMaxHpPct"] / 100.0))
                a["shield"] += sh
            if stm_gain > 0:
                a["stm"] = min(a["maxStm"], a["stm"] + stm_gain)
        extra = []
        if skill.get("damageBuffPct"):
            extra.append(f"피해+{skill['damageBuffPct']}%")
        if skill.get("critChanceBonus"):
            extra.append(f"치확+{skill['critChanceBonus']}%")
        if skill.get("shieldMaxHpPct"):
            extra.append(f"보호막+{skill['shieldMaxHpPct']}%")
        if stm_gain > 0:
            extra.append(f"기력+{stm_gain}")
        logs.append(f"{actor['name']} [{skill['name']}] 아군 전원 {skill.get('buffTurns', 2)}턴 버프 ({' '.join(extra)})")
        return

    # 독왕 1스킬: 독무보 (80% 회피 + 중독 1스택)
    if kind == "poison_step":
        actor["buffTurns"] = max(actor.get("buffTurns", 0), int(skill.get("buffTurns", 1)))
        actor["dodgeBonusPct"] = max(actor.get("dodgeBonusPct", 0), int(skill.get("dodgeBonusPct", 80)))
        living_enemies = [e for e in enemies if e["hp"] > 0]
        target = next((e for e in living_enemies if e["id"] == preferred_target_id), None) or (living_enemies[0] if living_enemies else None)
        logs.append(f"{actor['name']} [독무보] ({actor['buffTurns']}턴 회피 {actor['dodgeBonusPct']}%)")
        if target:
            _add_poison_stack(target, int(skill.get("poisonStacks", 1)), logs, source="독무보")
        return

    # 독왕 3스킬: 만개독화 (모든 중독 스택 제거 후 스택 × 100% 물리 피해)
    if kind == "poison_bloom":
        living_enemies = [e for e in enemies if e["hp"] > 0]
        target = next((e for e in living_enemies if e["id"] == preferred_target_id), None) or (living_enemies[0] if living_enemies else None)
        if not target:
            return
        stacks = int(target.get("poisonStacks", 0))
        if stacks <= 0:
            logs.append(f"{actor['name']} [만개독화] -> {target['name']} 중독 스택이 없습니다!")
            return
        target["poisonStacks"] = 0
        target["poisonTurns"] = 0
        target["poisonPct"] = 0.0
        target["poisonDmg"] = 0
        ammo = _consume_archer_ammo(actor, logs)
        ammo_ign = float(ammo.get("ignoreDefPct", 0.0)) if ammo else 0.0
        ammo_mult = 1.0 + (float(ammo.get("dmgBonusPct", 0.0)) / 100.0) if ammo else 1.0
        res = resolve_damage(
            raw_power=actor["physPower"],
            target_def=target["def"],
            target_dodge_pct=0,
            target_def_down_pct=_get_def_down_pct(target),
            target_vuln_pct=target["vulnPct"] if target.get("buffTurns", 0) > 0 else 0,
            ignore_def_pct=min(90.0, float(actor.get("ignoreDefBonusPct", 0.0)) + ammo_ign),
            attacker_atk_down_pct=_get_atk_down_pct(actor, "physical"),
            crit_chance=actor["critChance"],
            crit_damage=actor["critDamage"],
            extra_crit_chance=actor["critChanceBonus"] if actor.get("buffTurns", 0) > 0 else 0,
            extra_crit_damage=actor["critDmgBonus"] if actor.get("buffTurns", 0) > 0 else 0,
            attacker_dmg_buff_pct=actor["damageBuffPct"] if actor.get("buffTurns", 0) > 0 else 0,
            multiplier=float(stacks) * 0.8,
            target_crit_immune=bool(target.get("critImmune") or target.get("classId") == "golem"),
        )
        hit_dmg = max(1, round(res["damage"] * ammo_mult)) if ammo_mult > 1.0 else res["damage"]
        mit = apply_damage_with_mitigation(target, hit_dmg)
        target["lastDamagedById"] = actor["id"]
        crit_txt = " 치명타!" if res["isCrit"] else ""
        logs.append(f"{actor['name']} [만개독화 · {stacks}스택 폭발({stacks * 80}%)] -> {target['name']} {mit['hpLost']}{crit_txt}")
        _hit_reactions(actor, target, mit)
        if target["hp"] > 0:
            _apply_ammo_status(ammo, target, logs, float(actor.get("statusProcBonus", 0.0)))
            _on_hit_engravings(actor, target, mit["hpLost"])
        else:
            _check_hidden_unlocks_on_kill(actor, target, skill, logs, is_pvp=is_pvp)
        return

    # 포식자 2스킬: 포식의 피 (최대 체력 15% 회복 + 2턴 피해 +(20 + 스택//25)%)
    if kind == "predator_feast":
        p_stacks = max(0, int(actor.get("predatorStacks", 0)))
        dmg_buff = 20 + p_stacks // 25
        turns = int(skill.get("buffTurns", 2))
        heal = _calc_heal(actor, actor["maxHp"] * (float(skill.get("healMaxHpPct", 15)) / 100.0))
        actor["hp"] = min(actor["maxHp"], actor["hp"] + heal)
        actor["buffTurns"] = max(actor.get("buffTurns", 0), turns)
        actor["damageBuffPct"] = max(actor.get("damageBuffPct", 0), dmg_buff)
        logs.append(f"{actor['name']} [포식의 피] -> 체력 +{heal} · {turns}턴 피해 +{dmg_buff}%")
        return

    # 포식자 3스킬: 포식 폭주 ((200 + 스택)% 물리 피해 + 처치 시 영구 포식 스택 +1 추가)
    if kind == "predator_devour":
        living_enemies = [e for e in enemies if e["hp"] > 0]
        target = next((e for e in living_enemies if e["id"] == preferred_target_id), None) or (living_enemies[0] if living_enemies else None)
        if not target:
            return
        p_stacks = max(0, int(actor.get("predatorStacks", 0)))
        mult = 2.0 + p_stacks * 0.01
        pre_kill_hp = actor["hp"]
        res = resolve_damage(
            raw_power=actor["physPower"],
            target_def=target["def"],
            target_dodge_pct=_effective_dodge_pct(target),
            target_def_down_pct=_get_def_down_pct(target),
            target_vuln_pct=target["vulnPct"] if target.get("buffTurns", 0) > 0 else 0,
            ignore_def_pct=float(actor.get("ignoreDefBonusPct", 0.0)),
            attacker_atk_down_pct=_get_atk_down_pct(actor, "physical"),
            crit_chance=actor["critChance"],
            crit_damage=actor["critDamage"],
            extra_crit_chance=actor["critChanceBonus"] if actor.get("buffTurns", 0) > 0 else 0,
            extra_crit_damage=actor["critDmgBonus"] if actor.get("buffTurns", 0) > 0 else 0,
            attacker_dmg_buff_pct=actor["damageBuffPct"] if actor.get("buffTurns", 0) > 0 else 0,
            multiplier=mult,
            target_crit_immune=bool(target.get("critImmune") or target.get("classId") == "golem"),
        )
        if res["dodged"]:
            logs.append(f"{actor['name']} [포식 폭주] -> {target['name']} 회피!")
            return
        hit_dmg = _apply_conditional_dmg_mods(actor, target, res["damage"], skill)
        mit = apply_damage_with_mitigation(target, hit_dmg)
        target["lastDamagedById"] = actor["id"]
        crit_txt = " 치명타!" if res["isCrit"] else ""
        logs.append(f"{actor['name']} [포식 폭주 ({round(mult * 100)}%)] -> {target['name']} {mit['hpLost']}{crit_txt}")
        _hit_reactions(actor, target, mit)
        _on_hit_engravings(actor, target, mit["hpLost"])
        if target["hp"] <= 0:
            if not is_pvp:
                _add_predator_stack(actor, 1, logs, source="포식 폭주")
            _check_hidden_unlocks_on_kill(actor, target, skill, logs, is_pvp=is_pvp, hp_snapshot=pre_kill_hp)
        return

    # 해적 전용 스킬 3종 (백병전! / 포격전! / 『유령선』)
    if kind in ("pirate_boarding", "pirate_cannon", "pirate_ghostship"):
        living_enemies = [e for e in enemies if e["hp"] > 0]
        if not living_enemies:
            return
        pre_kill_hp = actor["hp"]
        extra_cc = actor["critChanceBonus"] if actor.get("buffTurns", 0) > 0 else 0
        extra_cd = actor["critDmgBonus"] if actor.get("buffTurns", 0) > 0 else 0
        dmg_buff = actor["damageBuffPct"] if actor.get("buffTurns", 0) > 0 else 0
        proc_bonus = float(actor.get("statusProcBonus", 0.0))

        if kind == "pirate_boarding":
            target = next((e for e in living_enemies if e["id"] == preferred_target_id), None) or living_enemies[0]
            hits = int(skill.get("hits", 4))
            total_dmg = 0
            crits = 0
            dodges = 0
            for _ in range(hits):
                if target["hp"] <= 0:
                    break
                res = resolve_damage(
                    raw_power=actor["physPower"],
                    target_def=target["def"],
                    target_dodge_pct=_effective_dodge_pct(target),
                    target_def_down_pct=_get_def_down_pct(target),
                    target_vuln_pct=target["vulnPct"] if target.get("buffTurns", 0) > 0 else 0,
                    ignore_def_pct=float(actor.get("ignoreDefBonusPct", 0.0)),
                    attacker_atk_down_pct=_get_atk_down_pct(actor, "physical"),
                    crit_chance=actor["critChance"],
                    crit_damage=actor["critDamage"],
                    extra_crit_chance=extra_cc,
                    extra_crit_damage=extra_cd,
                    attacker_dmg_buff_pct=dmg_buff,
                    multiplier=float(skill.get("multiplier", 0.9)),
                    target_crit_immune=bool(target.get("critImmune") or target.get("classId") == "golem"),
                )
                if res["dodged"]:
                    dodges += 1
                    continue
                hit_dmg = _apply_conditional_dmg_mods(actor, target, res["damage"], skill)
                mit = apply_damage_with_mitigation(target, hit_dmg)
                target["lastDamagedById"] = actor["id"]
                total_dmg += mit["hpLost"]
                if res["isCrit"]:
                    crits += 1
                if mit.get("triggeredUndying"):
                    logs.append(f"{target['name']} [{_undying_tag(target)}] 치명적인 피해를 버텨 체력 1로 생존!")
            heal_txt = ""
            if total_dmg > 0:
                drain = _calc_heal(actor, total_dmg * 0.15)
                actor["hp"] = min(actor["maxHp"], actor["hp"] + drain)
                heal_txt = f" (흡혈 +{drain})"
            crit_txt = f" (치명타 {crits})" if crits > 0 else ""
            dodge_txt = f" (회피 {dodges})" if dodges > 0 else ""
            logs.append(f"{actor['name']} [{skill['name']}] {hits}타 -> {target['name']} {total_dmg}{crit_txt}{dodge_txt}{heal_txt}")
            if target["hp"] > 0:
                if total_dmg > 0 and random.random() < min(1.0, 0.20 + proc_bonus):
                    if _is_status_immune(target):
                        logs.append(f"{target['name']} [부동(不動)] 출혈 면역!")
                    else:
                        target["bleedTurns"] = max(target.get("bleedTurns", 0), 2)
                        logs.append(f"{target['name']} 출혈 2턴! (턴당 체력 -7.5% · 선공 불가)")
                _on_hit_engravings(actor, target, total_dmg)
            else:
                _check_hidden_unlocks_on_kill(actor, target, skill, logs, is_pvp=is_pvp, hp_snapshot=pre_kill_hp)
            return

        if kind == "pirate_cannon":
            mult = float(skill.get("multiplier", 3.8))
            stun_chance = float(skill.get("stunChance", 0.25))
            stun_turns = int(skill.get("stunTurns", 1))
            logs.append(f"{actor['name']} [{skill['name']}] 일제 포격! (전체 {round(mult * 100)}% 물리 피해)")
            for e in living_enemies:
                res = resolve_damage(
                    raw_power=actor["physPower"],
                    target_def=e["def"],
                    target_dodge_pct=_effective_dodge_pct(e),
                    target_def_down_pct=_get_def_down_pct(e),
                    target_vuln_pct=e["vulnPct"] if e.get("buffTurns", 0) > 0 else 0,
                    ignore_def_pct=float(actor.get("ignoreDefBonusPct", 0.0)),
                    attacker_atk_down_pct=_get_atk_down_pct(actor, "physical"),
                    crit_chance=actor["critChance"],
                    crit_damage=actor["critDamage"],
                    extra_crit_chance=extra_cc,
                    extra_crit_damage=extra_cd,
                    attacker_dmg_buff_pct=dmg_buff,
                    multiplier=mult,
                    target_crit_immune=bool(e.get("critImmune") or e.get("classId") == "golem"),
                )
                if res["dodged"]:
                    logs.append(f"  └ {e['name']} 회피!")
                    continue
                hit_dmg = _apply_conditional_dmg_mods(actor, e, res["damage"], skill)
                mit = apply_damage_with_mitigation(e, hit_dmg)
                e["lastDamagedById"] = actor["id"]
                crit_txt = " 치명타!" if res["isCrit"] else ""
                logs.append(f"  └ {e['name']} {mit['hpLost']}{crit_txt}")
                _hit_reactions(actor, e, mit)
                if e["hp"] > 0:
                    if random.random() < min(1.0, 0.45 + proc_bonus):
                        if _is_status_immune(e):
                            logs.append(f"    └ {e['name']} [부동(不動)] 화상 면역!")
                        else:
                            e["burnTurns"] = max(e.get("burnTurns", 0), 2)
                            logs.append(f"    └ {e['name']} 화상 2턴!")
                    if stun_chance > 0:
                        _try_apply_stun(e, stun_chance, stun_turns, logs, proc_bonus)
                    _on_hit_engravings(actor, e, mit["hpLost"])
                else:
                    _check_hidden_unlocks_on_kill(actor, e, skill, logs, is_pvp=is_pvp, hp_snapshot=pre_kill_hp)
            return

        # pirate_ghostship 『유령선』 (3턴간 적 전원 공/방 -25% · 30% 스턴, 아군 전원 보호막 15% · 피해감소 30%)
        logs.append(f"{actor['name']} [{skill['name']}] 망령의 함대 출현! (3턴간 아군 보호막 15%·피감 30% / 적 공·방 -25%)")
        for a in [x for x in allies if x["hp"] > 0]:
            sh = _calc_shield(actor, a["maxHp"] * 0.15)
            a["shield"] += sh
            a["dmgReduceTurns"] = max(a.get("dmgReduceTurns", 0), 3)
            a["dmgReducePct"] = max(a.get("dmgReducePct", 0), 30)
            logs.append(f"  └ [아군] {a['name']} 보호막 +{sh} · 3턴 피해 감소 30%")
        for e in living_enemies:
            if _is_status_immune(e):
                logs.append(f"  └ [적] {e['name']} [부동(不動)] 상태이상 면역!")
                continue
            e["atkDownTurns"] = max(e.get("atkDownTurns", 0), 3)
            e["atkDownPct"] = max(e.get("atkDownPct", 0), 25)
            e["defDownTurns"] = max(e.get("defDownTurns", 0), 3)
            e["defDownPct"] = max(e.get("defDownPct", 0), 25)
            stun_txt = ""
            if random.random() < min(1.0, 0.30 + proc_bonus):
                e["stunTurns"] = max(e.get("stunTurns", 0), 1)
                stun_txt = " · 공포 1턴 스턴!"
            logs.append(f"  └ [적] {e['name']} 3턴 공격력/방어력 -25%{stun_txt}")
        return

    # 수호자 수호의 외침
    if kind == "party_guard":
        for a in [x for x in allies if x["hp"] > 0]:
            sh = round(a["maxHp"] * (skill.get("shieldMaxHpPct", 15) / 100.0))
            a["shield"] += sh
        for e in [x for x in enemies if x["hp"] > 0]:
            _apply_debuffs(actor, e, skill, logs)
        logs.append(f"{actor['name']} [{skill['name']}] 아군 전원 보호막 +{skill.get('shieldMaxHpPct', 15)}%")
        return

    # 자가 버프 (폭풍도약, 퀵 리로드, 광란, 집중 조준, 마력 폭주, 마력 부여)
    if kind == "buff":
        _apply_buff_stats(actor, skill)
        extra_parts = []
        if skill.get("shieldMaxHpPct"):
            sh = _calc_shield(actor, actor["maxHp"] * (skill["shieldMaxHpPct"] / 100.0))
            actor["shield"] += sh
            extra_parts.append(f"보호막+{sh}")
        if skill.get("restoreStm"):
            actor["stm"] = min(actor["maxStm"], actor["stm"] + skill["restoreStm"])
            extra_parts.append(f"기력+{skill['restoreStm']}")
        if skill.get("vulnPct"):
            extra_parts.append(f"받는피해+{skill['vulnPct']}%")
        logs.append(
            f"{actor['name']} [{skill['name']}] ({skill.get('buffTurns', 2)}턴) "
            f"회피+{actor['dodgeBonusPct']}% 치확+{actor['critChanceBonus']}% 치피+{actor['critDmgBonus']}% 피해+{actor['damageBuffPct']}%"
            + (f" · {' · '.join(extra_parts)}" if extra_parts else "")
        )
        return

    # 카운터 반사
    if kind == "counter":
        actor["reflectTurns"] = 1
        actor["reflectPct"] = skill.get("reflectPct", 80)
        if skill.get("tauntTurns"):
            actor["tauntTurns"] = skill["tauntTurns"]
        logs.append(f"{actor['name']} [{skill['name']}] 준비! (입은 피해 {actor['reflectPct']}% 반사 · 도발)")
        return

    # 패링 반격
    if kind == "parry":
        actor["parryTurns"] = 1
        actor["parryReducePct"] = skill.get("parryReducePct", 80)
        actor["reflectPct"] = skill.get("reflectPct", 120)
        actor["reflectIncoming"] = bool(skill.get("reflectIncoming"))
        if skill.get("tauntTurns"):
            actor["tauntTurns"] = skill["tauntTurns"]
        if actor["reflectIncoming"]:
            logs.append(f"{actor['name']} [{skill['name']}] 자세! (피해 -{actor['parryReducePct']}% · 공격 {actor['reflectPct']}% 반사)")
        else:
            logs.append(f"{actor['name']} [{skill['name']}] 자세! (피해 {actor['parryReducePct']}% 패링 · {actor['reflectPct']}% 반격)")
        return

    # 방어 태세 버프
    if kind == "defense_buff":
        sh = round(actor["maxHp"] * (skill.get("shieldMaxHpPct", 20) / 100.0))
        actor["shield"] += sh
        actor["dmgReduceTurns"] = skill.get("dmgReduceTurns", 1)
        actor["dmgReducePct"] = skill.get("dmgReducePct", 30)
        if skill.get("tauntTurns"):
            actor["tauntTurns"] = skill["tauntTurns"]
        logs.append(f"{actor['name']} [{skill['name']}] 보호막+{sh} · {actor['dmgReduceTurns']}턴 피해감소 {actor['dmgReducePct']}% · 도발")
        return

    # 골렘 1스킬: 디펜스
    if kind == "golem_defense":
        shield_amt = _calc_shield(actor, actor["maxHp"] * (float(skill.get("shieldMaxHpPct", 15)) / 100.0))
        actor["shield"] += shield_amt
        actor["dmgReduceTurns"] = max(actor.get("dmgReduceTurns", 0), 1)
        actor["dmgReducePct"] = max(actor.get("dmgReducePct", 0), int(skill.get("dmgReducePct", 50)))
        actor["storeBlockedPct"] = max(actor.get("storeBlockedPct", 0), int(skill.get("storeBlockedPct", 75)))
        logs.append(
            f"{actor['name']} [디펜스] 보호막 +{shield_amt} · 1턴 피해감소 {skill.get('dmgReducePct', 50)}% · 막은 피해 {skill.get('storeBlockedPct', 75)}% 저장"
        )
        return

    # 정령사 고유 정령 스킬 (정령 1마리 = 1스킬, 정령 위력 비례 + 속성별 핵심 효과)
    if kind == "custom_spirit_skill":
        living_enemies = [e for e in enemies if e["hp"] > 0]
        sp_id = skill.get("spiritId")
        sp = next((x for x in (actor.get("spirits") or []) if x.get("id") == sp_id), None)
        if not sp:
            logs.append(f"{actor['name']} [{skill['name']}] — 계약된 정령이 응답하지 않습니다.")
            return
        el = sp.get("element", skill.get("element", "fire"))
        el_meta = SPIRIT_ELEMENTS.get(el, SPIRIT_ELEMENTS["fire"])
        el_emoji = el_meta["emoji"]
        pw = float(sp.get("power", 1.0))
        tgt_type = skill.get("targetType", "single_enemy")
        hits = max(1, min(3, int(skill.get("hits", 1))))
        mult = float(skill.get("multiplier", 0.0))
        ign_def = min(90.0, float(actor.get("ignoreDefBonusPct", 0.0)) + float(skill.get("ignoreDefPct", 0.0)))
        dmg_buff = float(actor["damageBuffPct"] if actor.get("buffTurns", 0) > 0 else 0.0)
        proc_bonus = float(actor.get("statusProcBonus", 0.0))
        st_chance = min(1.0, float(skill.get("statusChance", 0.25)) + proc_bonus)
        st_turns = max(1, min(3, int(skill.get("statusTurns", 2))))
        pre_kill_hp = actor["hp"]

        def _apply_element_proc_enemy(tgt: dict[str, Any]) -> str:
            if el == "earth" or tgt["hp"] <= 0 or _is_status_immune(tgt):
                return ""
            if random.random() >= st_chance:
                return ""
            if el == "fire":
                tgt["burnTurns"] = max(tgt.get("burnTurns", 0), st_turns)
                return f"화상{st_turns}T"
            if el == "ice":
                tgt["freezeTurns"] = max(tgt.get("freezeTurns", 0), st_turns)
                return f"빙결{st_turns}T"
            if el == "lightning":
                tgt["paralyzeTurns"] = max(tgt.get("paralyzeTurns", 0), st_turns)
                return f"마비{st_turns}T"
            if el == "storm":
                tgt["bleedTurns"] = max(tgt.get("bleedTurns", 0), st_turns)
                return f"출혈{st_turns}T"
            return ""

        logs.append(f"{actor['name']} {el_emoji}[{sp['name']} · {skill['name']}] 발동!")
        total_dmg = 0
        if tgt_type == "all_enemies" and mult > 0 and living_enemies:
            for e in living_enemies:
                e_dmg = 0
                e_crit = False
                e_tags: list[str] = []
                for _ in range(hits):
                    if e["hp"] <= 0:
                        break
                    res = resolve_damage(
                        raw_power=actor["magPower"],
                        target_def=e["def"],
                        target_dodge_pct=_effective_dodge_pct(e),
                        target_def_down_pct=_get_def_down_pct(e),
                        target_vuln_pct=e["vulnPct"] if e.get("buffTurns", 0) > 0 else 0,
                        ignore_def_pct=ign_def,
                        attacker_atk_down_pct=_get_atk_down_pct(actor, "magical"),
                        crit_chance=actor["critChance"],
                        crit_damage=actor["critDamage"],
                        extra_crit_chance=actor["critChanceBonus"] if actor.get("buffTurns", 0) > 0 else 0,
                        extra_crit_damage=actor["critDmgBonus"] if actor.get("buffTurns", 0) > 0 else 0,
                        attacker_dmg_buff_pct=dmg_buff,
                        multiplier=mult * pw,
                        target_crit_immune=bool(e.get("critImmune") or e.get("classId") == "golem"),
                    )
                    if res["dodged"]:
                        continue
                    mit = apply_damage_with_mitigation(e, res["damage"])
                    e["lastDamagedById"] = actor["id"]
                    e_dmg += mit["hpLost"]
                    total_dmg += mit["hpLost"]
                    if res["isCrit"]:
                        e_crit = True
                    _hit_reactions(actor, e, mit)
                if e_dmg > 0 and e["hp"] > 0:
                    st = _apply_element_proc_enemy(e)
                    if st:
                        e_tags.append(st)
                    if skill.get("defDownPct", 0) > 0 and not _is_status_immune(e):
                        e["defDownTurns"] = max(e.get("defDownTurns", 0), 2)
                        e["defDownPct"] = max(e.get("defDownPct", 0), int(skill["defDownPct"]))
                        e_tags.append(f"방깎{int(skill['defDownPct'])}%")
                    if skill.get("atkDownPct", 0) > 0 and not _is_status_immune(e):
                        e["atkDownTurns"] = max(e.get("atkDownTurns", 0), 2)
                        e["atkDownPct"] = max(e.get("atkDownPct", 0), int(skill["atkDownPct"]))
                        e_tags.append(f"공깎{int(skill['atkDownPct'])}%")
                    _on_hit_engravings(actor, e, e_dmg)
                elif e["hp"] <= 0:
                    _check_hidden_unlocks_on_kill(actor, e, skill, logs, is_pvp=is_pvp, hp_snapshot=pre_kill_hp)
                tag_str = f" ({'/'.join(e_tags)})" if e_tags else ""
                logs.append(f"  └ {e['name']} {e_dmg}{' 치명!' if e_crit else ''}{tag_str}" if e_dmg > 0 else f"  └ {e['name']} 회피!")
        elif tgt_type == "single_enemy" and mult > 0 and living_enemies:
            target = next((e for e in living_enemies if e["id"] == preferred_target_id), None) or living_enemies[0]
            e_tags = []
            e_crit = False
            for _ in range(hits):
                if target["hp"] <= 0:
                    rem = [e for e in enemies if e["hp"] > 0]
                    if not rem:
                        break
                    target = rem[0]
                res = resolve_damage(
                    raw_power=actor["magPower"],
                    target_def=target["def"],
                    target_dodge_pct=_effective_dodge_pct(target),
                    target_def_down_pct=_get_def_down_pct(target),
                    target_vuln_pct=target["vulnPct"] if target.get("buffTurns", 0) > 0 else 0,
                    ignore_def_pct=ign_def,
                    attacker_atk_down_pct=_get_atk_down_pct(actor, "magical"),
                    crit_chance=actor["critChance"],
                    crit_damage=actor["critDamage"],
                    extra_crit_chance=actor["critChanceBonus"] if actor.get("buffTurns", 0) > 0 else 0,
                    extra_crit_damage=actor["critDmgBonus"] if actor.get("buffTurns", 0) > 0 else 0,
                    attacker_dmg_buff_pct=dmg_buff,
                    multiplier=mult * pw,
                    target_crit_immune=bool(target.get("critImmune") or target.get("classId") == "golem"),
                )
                if res["dodged"]:
                    logs.append(f"  └ {target['name']} 회피!")
                    continue
                mit = apply_damage_with_mitigation(target, res["damage"])
                target["lastDamagedById"] = actor["id"]
                total_dmg += mit["hpLost"]
                if res["isCrit"]:
                    e_crit = True
                _hit_reactions(actor, target, mit)
                if target["hp"] <= 0:
                    _check_hidden_unlocks_on_kill(actor, target, skill, logs, is_pvp=is_pvp, hp_snapshot=pre_kill_hp)
            if total_dmg > 0 and target["hp"] > 0:
                st = _apply_element_proc_enemy(target)
                if st:
                    e_tags.append(st)
                if skill.get("defDownPct", 0) > 0 and not _is_status_immune(target):
                    target["defDownTurns"] = max(target.get("defDownTurns", 0), 2)
                    target["defDownPct"] = max(target.get("defDownPct", 0), int(skill["defDownPct"]))
                    e_tags.append(f"방깎{int(skill['defDownPct'])}%")
                if skill.get("atkDownPct", 0) > 0 and not _is_status_immune(target):
                    target["atkDownTurns"] = max(target.get("atkDownTurns", 0), 2)
                    target["atkDownPct"] = max(target.get("atkDownPct", 0), int(skill["atkDownPct"]))
                    e_tags.append(f"공깎{int(skill['atkDownPct'])}%")
                _on_hit_engravings(actor, target, total_dmg)
            if total_dmg > 0:
                tag_str = f" ({'/'.join(e_tags)})" if e_tags else ""
                logs.append(f"  └ {target['name']} {total_dmg}{' 치명!' if e_crit else ''}{tag_str}")

        # 자가 효과: 대지는 확률 방어막(shield), 다른 속성은 지정된 보조 효과 적용
        self_parts: list[str] = []
        sh_pct = float(skill.get("shieldPct", 0) or 0)
        if el == "earth":
            if sh_pct <= 0:
                sh_pct = 12.0
            if random.random() < st_chance:
                sh_amt = max(1, round(actor["maxHp"] * min(0.35, (sh_pct / 100.0) * (0.75 + 0.25 * pw))))
                actor["shield"] += sh_amt
                self_parts.append(f"방어막 +{sh_amt}")
        elif sh_pct > 0:
            sh_amt = max(1, round(actor["maxHp"] * min(0.25, (sh_pct / 100.0) * (0.75 + 0.25 * pw))))
            actor["shield"] += sh_amt
            self_parts.append(f"방어막 +{sh_amt}")
        if skill.get("healPct", 0) > 0:
            hl = max(1, round(actor["maxHp"] * min(0.25, (float(skill["healPct"]) / 100.0) * (0.75 + 0.25 * pw))))
            actor["hp"] = min(actor["maxHp"], actor["hp"] + hl)
            self_parts.append(f"HP +{hl}")
        if skill.get("buffTurns", 0) > 0:
            bt = int(skill["buffTurns"])
            actor["buffTurns"] = max(actor.get("buffTurns", 0), bt)
            actor["damageBuffPct"] = max(actor.get("damageBuffPct", 0), min(40, round(12 * min(2.0, 0.7 + 0.3 * pw))))
            self_parts.append(f"공격 버프 {bt}T")
        if self_parts:
            logs.append(f"  └ 효과: {' · '.join(self_parts)}")
        return

    # 골렘 2스킬: 오펜스 (방어력 무시 +50%)
    if kind == "golem_offense":
        living_enemies = [e for e in enemies if e["hp"] > 0]
        target = next((e for e in living_enemies if e["id"] == preferred_target_id), None) or (living_enemies[0] if living_enemies else None)
        if not target:
            return
        stored = int(actor.get("storedOffenseDamage", 0))
        def_amp = 1.0 + float(actor["def"]) / 150.0
        base_from_def = round(float(actor["def"]) * 1.2)
        total_raw = max(1, round((stored + base_from_def) * def_amp))
        actor["storedOffenseDamage"] = 0
        pre_kill_hp = actor["hp"]
        ign_def = min(90.0, float(actor.get("ignoreDefBonusPct", 0.0)) + float(skill.get("ignoreDefPct", 50.0)))
        res = resolve_damage(
            raw_power=total_raw,
            target_def=target["def"],
            target_dodge_pct=_effective_dodge_pct(target),
            target_def_down_pct=_get_def_down_pct(target),
            target_vuln_pct=target["vulnPct"] if target.get("buffTurns", 0) > 0 else 0,
            ignore_def_pct=ign_def,
            crit_chance=actor["critChance"],
            crit_damage=actor["critDamage"],
            multiplier=1.0,
            target_crit_immune=bool(target.get("critImmune") or target.get("classId") == "golem"),
        )
        if res["dodged"]:
            logs.append(f"{actor['name']} [오펜스] (저장 {stored}) -> {target['name']} 회피!")
            return
        mit = apply_damage_with_mitigation(target, res["damage"])
        target["lastDamagedById"] = actor["id"]
        crit_txt = " 치명타!" if res["isCrit"] else ""
        logs.append(f"{actor['name']} [오펜스] (저장 {stored} 방출 · 방무 {ign_def:g}%) -> {target['name']} {mit['hpLost']}{crit_txt}")
        _hit_reactions(actor, target, mit)
        _on_hit_engravings(actor, target, mit["hpLost"])
        if target["hp"] <= 0:
            _check_hidden_unlocks_on_kill(actor, target, skill, logs, is_pvp=is_pvp, hp_snapshot=pre_kill_hp)
        return

    # 공격 스킬 공통 (attack / hybrid_attack / def_bonus_attack / paladin_shield)
    living_enemies = [e for e in enemies if e["hp"] > 0]
    chosen_single = next((e for e in living_enemies if e["id"] == preferred_target_id), None) or (living_enemies[0] if living_enemies else None)
    targets = living_enemies if skill.get("targetType") == "all_enemies" else ([chosen_single] if chosen_single else [])

    if skill.get("shieldMaxHpPct"):
        sh = round(actor["maxHp"] * (skill["shieldMaxHpPct"] / 100.0))
        actor["shield"] += sh
        logs.append(f"{actor['name']} 보호막 +{sh}")
    if skill.get("tauntTurns"):
        actor["tauntTurns"] = skill["tauntTurns"]
    if skill.get("healLowestPct"):
        alive = sorted([a for a in allies if a["hp"] > 0], key=lambda a: a["hp"] / a["maxHp"])
        if alive:
            amt = _calc_heal(actor, alive[0]["maxHp"] * (skill["healLowestPct"] / 100.0))
            alive[0]["hp"] = min(alive[0]["maxHp"], alive[0]["hp"] + amt)
            logs.append(f"{actor['name']} [{skill['name']}] -> {alive[0]['name']} 치유 +{amt}")

    if kind == "hybrid_attack":
        raw_power = actor["physPower"] + actor["magPower"]
    elif kind == "def_bonus_attack":
        base_pow = actor["magPower"] if skill.get("scalingStat") == "magAtk" else actor["physPower"]
        raw_power = base_pow + round(actor["def"] * skill.get("defScaleRatio", 0.5))
    else:
        raw_power = actor["magPower"] if skill.get("scalingStat") == "magAtk" else actor["physPower"]

    dmg_type = skill.get("damageType") or ("magical" if skill.get("scalingStat") == "magAtk" else "physical")
    ammo = _consume_archer_ammo(actor, logs) if dmg_type == "physical" else None
    ammo_ign = float(ammo.get("ignoreDefPct", 0.0)) if ammo else 0.0
    ammo_mult = 1.0 + (float(ammo.get("dmgBonusPct", 0.0)) / 100.0) if ammo else 1.0
    for target in targets:
        if skill.get("minHits") and skill.get("maxHits"):
            hit_count = random.randint(skill["minHits"], skill["maxHits"])
        else:
            hit_count = skill.get("hits", 1)

        total_dmg = 0
        crits = 0
        dodges = 0
        extra_stacks = 0
        pre_kill_hp = actor["hp"]
        for _ in range(hit_count):
            if target["hp"] <= 0:
                break
            res = resolve_damage(
                raw_power=raw_power,
                target_def=target["def"],
                target_dodge_pct=_effective_dodge_pct(target),
                target_def_down_pct=_get_def_down_pct(target),
                target_vuln_pct=target["vulnPct"] if target.get("buffTurns", 0) > 0 else 0,
                ignore_def_pct=min(90.0, float(skill.get("ignoreDefPct", 0)) + float(actor.get("ignoreDefBonusPct", 0.0)) + ammo_ign),
                attacker_atk_down_pct=_get_atk_down_pct(actor, dmg_type),
                crit_chance=actor["critChance"],
                crit_damage=actor["critDamage"],
                extra_crit_chance=skill.get("critBonus", 0) + (actor["critChanceBonus"] if actor.get("buffTurns", 0) > 0 else 0),
                extra_crit_damage=actor["critDmgBonus"] if actor.get("buffTurns", 0) > 0 else 0,
                crit_extra_bonus_pct=skill.get("critExtraBonusPct", 0),
                attacker_dmg_buff_pct=actor["damageBuffPct"] if actor.get("buffTurns", 0) > 0 else 0,
                multiplier=skill.get("multiplier", 1.0),
                force_crit=bool(skill.get("guaranteedCrit")),
                target_crit_immune=bool(target.get("critImmune") or target.get("classId") == "golem"),
            )
            if res["dodged"]:
                dodges += 1
                continue
            hit_dmg = res["damage"]
            if ammo_mult > 1.0:
                hit_dmg = max(1, round(hit_dmg * ammo_mult))
            final_dmg = _apply_conditional_dmg_mods(actor, target, hit_dmg, skill)
            mit = apply_damage_with_mitigation(target, final_dmg)
            target["lastDamagedById"] = actor["id"]
            total_dmg += mit["hpLost"]
            if res["isCrit"]:
                crits += 1
            if skill.get("poisonStackChancePerHit") and random.random() < float(skill["poisonStackChancePerHit"]):
                extra_stacks += 1
            if hit_count == 1:
                _hit_reactions(actor, target, mit)
            elif mit.get("triggeredUndying"):
                logs.append(f"{target['name']} [{_undying_tag(target)}] 치명적인 피해를 버텨 체력 1로 생존!")

        hit_txt = f" {hit_count}타" if hit_count > 1 else ""
        crit_txt = f" (치명타 {crits})" if crits > 0 else ""
        dodge_txt = f" (회피 {dodges})" if dodges > 0 else ""
        heal_txt = ""
        if skill.get("lifestealPct") and total_dmg > 0:
            drain = _calc_heal(actor, total_dmg * (skill["lifestealPct"] / 100.0))
            actor["hp"] = min(actor["maxHp"], actor["hp"] + drain)
            heal_txt = f" (흡혈 +{drain})"
        logs.append(f"{actor['name']} [{skill['name']}]{hit_txt} -> {target['name']} {total_dmg}{crit_txt}{dodge_txt}{heal_txt}")

        if target["hp"] > 0:
            _apply_debuffs(actor, target, skill, logs, is_pvp=is_pvp)
            proc_bonus = float(actor.get("statusProcBonus", 0.0))
            if skill.get("stunChance"):
                _try_apply_stun(target, skill["stunChance"], skill.get("stunTurns", 1), logs, proc_bonus)
            if skill.get("burnChance") and random.random() < min(1.0, float(skill["burnChance"]) + proc_bonus):
                if _is_status_immune(target):
                    logs.append(f"{target['name']} [부동(不動)] 화상 면역!")
                else:
                    bt = int(skill.get("burnTurns", 2))
                    target["burnTurns"] = max(target.get("burnTurns", 0), bt)
                    logs.append(f"{target['name']} 화상 {bt}턴!")
            if skill.get("freezeChance") and random.random() < min(1.0, float(skill["freezeChance"]) + proc_bonus):
                if _is_status_immune(target):
                    logs.append(f"{target['name']} [부동(不動)] 빙결 면역!")
                else:
                    ft = int(skill.get("freezeTurns", 2))
                    target["freezeTurns"] = max(target.get("freezeTurns", 0), ft)
                    logs.append(f"{target['name']} 빙결 {ft}턴!")
            if skill.get("paralyzeChance") and random.random() < min(1.0, float(skill["paralyzeChance"]) + proc_bonus):
                if _is_status_immune(target):
                    logs.append(f"{target['name']} [부동(不動)] 마비 면역!")
                else:
                    pt = int(skill.get("paralyzeTurns", 2))
                    target["paralyzeTurns"] = max(target.get("paralyzeTurns", 0), pt)
                    logs.append(f"{target['name']} 마비 {pt}턴!")
            if total_dmg > 0:
                if actor.get("seepingPoison"):
                    _add_poison_stack(target, 1, logs, source="스며드는 독")
                if extra_stacks > 0:
                    _add_poison_stack(target, extra_stacks, logs, source=skill["name"])
                _apply_ammo_status(ammo, target, logs, proc_bonus)
            _on_hit_engravings(actor, target, total_dmg)
        else:
            if skill.get("poisonTurns") and total_dmg > 0:
                _record_hunter_poison(actor, logs, is_pvp=is_pvp)
            if total_dmg > 0 and actor.get("lifestealBonusPct", 0.0) > 0:
                _on_hit_engravings(actor, target, total_dmg)
            _check_hidden_unlocks_on_kill(actor, target, skill, logs, is_pvp=is_pvp, hp_snapshot=pre_kill_hp)


def _execute_human_action(
    actor: dict[str, Any],
    action: str,
    allies: list[dict[str, Any]],
    enemies: list[dict[str, Any]],
    logs: list[str],
    preferred_target_id: str | None = None,
    *,
    is_pvp: bool = False,
) -> None:
    if actor["hp"] <= 0:
        return
    if actor.get("stunTurns", 0) > 0:
        logs.append(f"{actor['name']} 스턴으로 행동 불가!")
        return

    # 방어 태세: 1턴 피해 40% 경감 + 기력 +12 (+ 반격 각인 보너스)
    if action == "guard":
        if actor.get("classId") == "golem":
            logs.append(f"{actor['name']} 골렘은 기본 [방어]를 사용할 수 없습니다.")
            return
        stm_gain = 12 + int(actor.get("guardStmBonus", 0))
        actor["guardTurns"] = 1
        actor["stm"] = min(actor["maxStm"], actor["stm"] + stm_gain)
        extra = f" · 반사 {actor['guardReflectPct']}%" if actor.get("guardReflectPct", 0) > 0 else ""
        logs.append(f"{actor['name']} [방어] 태세! (피해 -40% · 기력 +{stm_gain}{extra})")
        return

    if not action or action == "attack":
        if actor.get("classId") == "golem":
            logs.append(f"{actor['name']} 골렘은 기본 공격을 사용할 수 없습니다.")
            return
        if actor.get("paralyzeTurns", 0) > 0 and random.random() < 0.30:
            logs.append(f"{actor['name']} 마비로 공격 불가!")
            return
        living = [e for e in enemies if e["hp"] > 0]
        target = next((e for e in living if e["id"] == preferred_target_id), None) or (living[0] if living else None)
        if not target:
            return
        stm_gain = 6 + int(actor.get("basicAtkStmBonus", 0))
        actor["stm"] = min(actor["maxStm"], actor["stm"] + stm_gain)
        raw_pow = actor["magPower"] if actor["magPower"] > actor["physPower"] else actor["physPower"]
        basic_dmg_type = "magical" if actor["magPower"] > actor["physPower"] else "physical"
        atk_mult = 1.0 + float(actor.get("basicAtkBonusPct", 0.0)) / 100.0
        ammo = _consume_archer_ammo(actor, logs) if basic_dmg_type == "physical" else None
        ammo_ign = float(ammo.get("ignoreDefPct", 0.0)) if ammo else 0.0
        ammo_mult = 1.0 + (float(ammo.get("dmgBonusPct", 0.0)) / 100.0) if ammo else 1.0
        res = resolve_damage(
            raw_power=raw_pow,
            target_def=target["def"],
            target_dodge_pct=_effective_dodge_pct(target),
            target_def_down_pct=_get_def_down_pct(target),
            target_vuln_pct=target["vulnPct"] if target.get("buffTurns", 0) > 0 else 0,
            ignore_def_pct=min(90.0, float(actor.get("ignoreDefBonusPct", 0.0)) + ammo_ign),
            attacker_atk_down_pct=_get_atk_down_pct(actor, basic_dmg_type),
            crit_chance=actor["critChance"],
            crit_damage=actor["critDamage"],
            extra_crit_chance=actor["critChanceBonus"] if actor.get("buffTurns", 0) > 0 else 0,
            extra_crit_damage=actor["critDmgBonus"] if actor.get("buffTurns", 0) > 0 else 0,
            attacker_dmg_buff_pct=actor["damageBuffPct"] if actor.get("buffTurns", 0) > 0 else 0,
            multiplier=atk_mult,
            target_crit_immune=bool(target.get("critImmune") or target.get("classId") == "golem"),
        )
        if res["dodged"]:
            logs.append(f"{actor['name']} 기본공격 -> {target['name']} 회피!")
        else:
            hit_dmg = res["damage"]
            if ammo_mult > 1.0:
                hit_dmg = max(1, round(hit_dmg * ammo_mult))
            final_dmg = _apply_conditional_dmg_mods(actor, target, hit_dmg)
            pre_kill_hp = actor["hp"]
            mit = apply_damage_with_mitigation(target, final_dmg)
            target["lastDamagedById"] = actor["id"]
            logs.append(f"{actor['name']} 기본공격 -> {target['name']} {mit['hpLost']}{' 치명타!' if res['isCrit'] else ''} (+{stm_gain} 기력)")
            _check_hidden_unlocks_on_kill(actor, target, None, logs, is_pvp=is_pvp, hp_snapshot=pre_kill_hp)
            if mit.get("triggeredUndying"):
                logs.append(f"{target['name']} [{_undying_tag(target)}] 치명적인 피해를 버텨 체력 1로 생존!")
            # PvP 등에서 상대가 패링/카운터/방어반사 중일 경우 반응
            if target.get("parryTurns", 0) > 0 and target.get("reflectPct", 0) > 0 and actor["hp"] > 0:
                if target.get("reflectIncoming"):
                    pre_mit = int(mit.get("hpLost", 0)) + int(mit.get("absorbedByShield", 0)) + int(mit.get("reducedBySkill", 0))
                    reflected = max(1, round(pre_mit * (target["reflectPct"] / 100.0)))
                    r_mit = apply_damage_with_mitigation(actor, reflected)
                    logs.append(f"{target['name']} [반격] -> {actor['name']} {r_mit['hpLost']} 반사!")
                    if r_mit.get("triggeredUndying"):
                        logs.append(f"{actor['name']} [{_undying_tag(actor)}] 치명적인 피해를 버텨 체력 1로 생존!")
                else:
                    counter_raw = max(1, round(target["physPower"] * (target["reflectPct"] / 100.0)))
                    c_res = resolve_damage(
                        raw_power=counter_raw,
                        target_def=actor["def"],
                        crit_chance=target["critChance"],
                        crit_damage=target["critDamage"],
                        target_crit_immune=bool(actor.get("critImmune") or actor.get("classId") == "golem"),
                    )
                    if not c_res["dodged"]:
                        c_mit = apply_damage_with_mitigation(actor, c_res["damage"])
                        logs.append(f"{target['name']} [패링 반격] -> {actor['name']} {c_mit['hpLost']}!")
                        if c_mit.get("triggeredUndying"):
                            logs.append(f"{actor['name']} [{_undying_tag(actor)}] 치명적인 피해를 버텨 체력 1로 생존!")
            elif target.get("reflectTurns", 0) > 0 and target.get("reflectPct", 0) > 0 and mit["hpLost"] > 0 and actor["hp"] > 0:
                reflected = max(1, round(mit["hpLost"] * (target["reflectPct"] / 100.0)))
                r_mit = apply_damage_with_mitigation(actor, reflected)
                logs.append(f"{target['name']} [카운터] -> {actor['name']} {r_mit['hpLost']} 반사!")
                if r_mit.get("triggeredUndying"):
                    logs.append(f"{actor['name']} [{_undying_tag(actor)}] 치명적인 피해를 버텨 체력 1로 생존!")
            elif target.get("guardTurns", 0) > 0 and target.get("guardReflectPct", 0) > 0 and mit["hpLost"] > 0 and actor["hp"] > 0:
                reflected = max(1, round(mit["hpLost"] * (target["guardReflectPct"] / 100.0)))
                r_mit = apply_damage_with_mitigation(actor, reflected)
                logs.append(f"{target['name']} [반격 각인] -> {actor['name']} {r_mit['hpLost']} 반사!")
                if r_mit.get("triggeredUndying"):
                    logs.append(f"{actor['name']} [{_undying_tag(actor)}] 치명적인 피해를 버텨 체력 1로 생존!")
            if mit["hpLost"] > 0:
                if actor.get("lifestealBonusPct", 0.0) > 0:
                    drain = max(1, round(mit["hpLost"] * (actor["lifestealBonusPct"] / 100.0)))
                    actor["hp"] = min(actor["maxHp"], actor["hp"] + drain)
                    logs.append(f"{actor['name']} [{_lifesteal_tag(actor)}] 체력 +{drain}")
                if target["hp"] > 0:
                    if actor.get("seepingPoison"):
                        _add_poison_stack(target, 1, logs, source="스며드는 독")
                    sp_bonus = float(actor.get("statusProcBonus", 0.0))
                    _apply_ammo_status(ammo, target, logs, sp_bonus)
                    if actor.get("burnProcChance", 0.0) > 0 and random.random() < min(1.0, actor["burnProcChance"] + sp_bonus):
                        target["burnTurns"] = max(target.get("burnTurns", 0), 2)
                        logs.append(f"{target['name']} [화염 각인] 화상 (2턴 · 턴당 5% + 마법 피해 -20%)")
                    if actor.get("freezeProcChance", 0.0) > 0 and random.random() < min(1.0, actor["freezeProcChance"] + sp_bonus):
                        target["freezeTurns"] = max(target.get("freezeTurns", 0), 2)
                        logs.append(f"{target['name']} [빙결 각인] 빙결 (2턴)")
                    if actor.get("paralyzeProcChance", 0.0) > 0 and random.random() < min(1.0, actor["paralyzeProcChance"] + sp_bonus):
                        target["paralyzeTurns"] = max(target.get("paralyzeTurns", 0), 2)
                        logs.append(f"{target['name']} [뇌전 각인] 마비 (2턴)")
                    if actor.get("poisonProcChance", 0.0) > 0 and random.random() < min(1.0, actor["poisonProcChance"] + sp_bonus):
                        pdmg = max(5, round(raw_pow * 0.35))
                        target["poisonTurns"] = max(target.get("poisonTurns", 0), 2)
                        target["poisonDmg"] = max(target.get("poisonDmg", 0), pdmg)
                        logs.append(f"{target['name']} [맹독 각인] 중독 ({target['poisonDmg']}/턴 · 물리 피해 -20% · 2턴)")
                        _record_hunter_poison(actor, logs, is_pvp=is_pvp)
        return

    if action.startswith("skill_"):
        sk_id = action[6:]
        sk = next((s for s in actor.get("skills", []) if s["id"] == sk_id), None)
        if sk and not sk.get("disabled") and actor["stm"] >= _calc_stm_cost(actor, sk) and not actor["cooldowns"].get(sk["id"], 0):
            if sk.get("targetType") == "enemy" and actor.get("paralyzeTurns", 0) > 0 and random.random() < 0.30:
                logs.append(f"{actor['name']} 마비로 공격 불가!")
                return
            _execute_skill(actor, sk, allies, enemies, logs, preferred_target_id, is_pvp=is_pvp)
        else:
            _execute_human_action(actor, "attack", allies, enemies, logs, preferred_target_id, is_pvp=is_pvp)
        return

    if action.startswith("item_"):
        item_id = action[5:]
        record = get_player(actor["userId"])
        pot = get_consumable_by_id(item_id)
        if record and pot and record["consumables"].get(item_id, 0) > 0:
            record["consumables"][item_id] -= 1
            if pot.get("restoreHp"):
                actor["hp"] = min(actor["maxHp"], actor["hp"] + pot["restoreHp"])
            if pot.get("restoreStm"):
                actor["stm"] = min(actor["maxStm"], actor["stm"] + pot["restoreStm"])
            set_player(record)
            logs.append(f"{actor['name']} [{pot['name']}] 사용!")


def _execute_ai_ally(bot: dict[str, Any], allies: list[dict[str, Any]], enemies: list[dict[str, Any]], logs: list[str]) -> None:
    if bot.get("stunTurns", 0) > 0:
        logs.append(f"{bot['name']} 스턴으로 행동 불가!")
        return
    if bot.get("paralyzeTurns", 0) > 0 and random.random() < 0.30:
        logs.append(f"{bot['name']} 마비로 공격 불가!")
        return
    skills = [s for s in bot.get("skills", []) if not s.get("disabled") and s.get("kind") != "tbd"]
    lowest = min((a["hp"] / a["maxHp"] for a in allies if a["hp"] > 0), default=1.0)

    if bot["classId"] == "priest" and lowest < 0.72:
        heal = next((s for s in skills if s.get("kind") in ("heal_hybrid", "sanctuary") and bot["stm"] >= s["stmCost"] and not bot["cooldowns"].get(s["id"], 0)), None)
        if heal:
            _execute_skill(bot, heal, allies, enemies, logs)
            return
    if bot["classId"] == "warrior" and bot.get("tauntTurns", 0) == 0:
        tank = next((s for s in skills if s.get("tauntTurns") and bot["stm"] >= s["stmCost"] and not bot["cooldowns"].get(s["id"], 0)), None)
        if tank:
            _execute_skill(bot, tank, allies, enemies, logs)
            return
    ready = next((s for s in skills if bot["stm"] >= s["stmCost"] and not bot["cooldowns"].get(s["id"], 0) and s.get("kind") not in ("heal_hybrid", "sanctuary")), None)
    if ready and random.random() < 0.6:
        _execute_skill(bot, ready, allies, enemies, logs)
        return

    target = next((e for e in enemies if e["hp"] > 0), None)
    if not target:
        return
    bot["stm"] = min(bot["maxStm"], bot["stm"] + 6)
    res = resolve_damage(
        raw_power=bot["magPower"] if bot["magPower"] > bot["physPower"] else bot["physPower"],
        target_def=target["def"],
        target_def_down_pct=_get_def_down_pct(target),
        attacker_atk_down_pct=_get_atk_down_pct(bot),
        crit_chance=bot["critChance"],
        crit_damage=bot["critDamage"],
        target_crit_immune=bool(target.get("critImmune") or target.get("classId") == "golem"),
    )
    if not res["dodged"]:
        apply_damage_with_mitigation(target, res["damage"])
        logs.append(f"{bot['name']} 기본공격 -> {target['name']} {res['damage']}{' 치명타!' if res['isCrit'] else ''}")


def _execute_enemy(enemy: dict[str, Any], allies: list[dict[str, Any]], logs: list[str]) -> None:
    if enemy.get("stunTurns", 0) > 0:
        logs.append(f"{enemy['name']} 스턴으로 행동 불가!")
        return
    if enemy.get("paralyzeTurns", 0) > 0 and random.random() < 0.30:
        logs.append(f"{enemy['name']} 마비로 공격 불가!")
        return
    alive = [a for a in allies if a["hp"] > 0]
    if not alive:
        return

    intent = enemy.get("nextIntent")
    skill = intent if intent and intent["name"] != "일반 공격" else None

    def hit_one(target: dict[str, Any], dmg_type: str, mult: float, label: str) -> None:
        res = resolve_damage(
            raw_power=enemy["magPower"] if dmg_type == "magical" else enemy["physPower"],
            target_def=target["def"],
            target_dodge_pct=_effective_dodge_pct(target),
            target_def_down_pct=_get_def_down_pct(target),
            target_vuln_pct=target["vulnPct"] if target.get("buffTurns", 0) > 0 else 0,
            attacker_atk_down_pct=_get_atk_down_pct(enemy),
            crit_chance=enemy["critChance"],
            crit_damage=enemy["critDamage"],
            multiplier=mult,
            target_crit_immune=bool(target.get("critImmune") or target.get("classId") == "golem"),
        )
        if res["dodged"]:
            logs.append(f"{enemy['name']} {label} -> {target['name']} 회피!")
            return
        mit = apply_damage_with_mitigation(target, res["damage"])
        note = f" (방어/감소 {mit['totalBlocked']})" if mit["totalBlocked"] > 0 else ""
        logs.append(f"{enemy['name']} {label} -> {target['name']} {mit['hpLost']}{' 치명타!' if res['isCrit'] else ''}{note}")
        if mit.get("triggeredUndying"):
            logs.append(f"{target['name']} [{_undying_tag(target)}] 치명적인 피해를 버텨 체력 1로 생존!")

        if skill and skill.get("stunChance") and target["hp"] > 0:
            _try_apply_stun(target, skill["stunChance"], 1, logs)

        # 패링 반격 / 카운터 / 반격 각인 (+ 반사 막타 시 히든 전직 판정)
        if target.get("parryTurns", 0) > 0 and target.get("reflectPct", 0) > 0 and enemy["hp"] > 0:
            if target.get("reflectIncoming"):
                pre_mit = int(mit.get("hpLost", 0)) + int(mit.get("absorbedByShield", 0)) + int(mit.get("reducedBySkill", 0))
                reflected = max(1, round(pre_mit * (target["reflectPct"] / 100.0)))
                r_mit = apply_damage_with_mitigation(enemy, reflected)
                enemy["lastDamagedById"] = target["id"]
                logs.append(f"{target['name']} [반격] -> {enemy['name']} {r_mit['hpLost']} 반사!")
                if enemy["hp"] <= 0:
                    _check_hidden_unlocks_on_kill(target, enemy, None, logs, is_pvp=False)
            else:
                counter_raw = max(1, round(target["physPower"] * (target["reflectPct"] / 100.0)))
                c_res = resolve_damage(
                    raw_power=counter_raw,
                    target_def=enemy["def"],
                    crit_chance=target["critChance"],
                    crit_damage=target["critDamage"],
                    target_crit_immune=bool(enemy.get("critImmune") or enemy.get("classId") == "golem"),
                )
                if not c_res["dodged"]:
                    c_mit = apply_damage_with_mitigation(enemy, c_res["damage"])
                    enemy["lastDamagedById"] = target["id"]
                    logs.append(f"{target['name']} [패링 반격] -> {enemy['name']} {c_mit['hpLost']}!")
                    if enemy["hp"] <= 0:
                        _check_hidden_unlocks_on_kill(target, enemy, None, logs, is_pvp=False)
        elif target.get("reflectTurns", 0) > 0 and target.get("reflectPct", 0) > 0 and mit["hpLost"] > 0 and enemy["hp"] > 0:
            reflected = max(1, round(mit["hpLost"] * (target["reflectPct"] / 100.0)))
            r_mit = apply_damage_with_mitigation(enemy, reflected)
            enemy["lastDamagedById"] = target["id"]
            logs.append(f"{target['name']} [카운터] -> {enemy['name']} {r_mit['hpLost']} 반사!")
            if enemy["hp"] <= 0:
                _check_hidden_unlocks_on_kill(target, enemy, None, logs, is_pvp=False)
        elif target.get("guardTurns", 0) > 0 and target.get("guardReflectPct", 0) > 0 and mit["hpLost"] > 0 and enemy["hp"] > 0:
            reflected = max(1, round(mit["hpLost"] * (target["guardReflectPct"] / 100.0)))
            r_mit = apply_damage_with_mitigation(enemy, reflected)
            enemy["lastDamagedById"] = target["id"]
            logs.append(f"{target['name']} [반격 각인] -> {enemy['name']} {r_mit['hpLost']} 반사!")
            if enemy["hp"] <= 0:
                _check_hidden_unlocks_on_kill(target, enemy, None, logs, is_pvp=False)

    if skill and skill.get("aoe"):
        for t in alive:
            hit_one(t, skill["damageType"], skill["multiplier"], f"[{skill['name']}]")
        return

    taunter = next((a for a in alive if a.get("tauntTurns", 0) > 0), None)
    target = taunter or random.choice(alive)
    hit_one(
        target,
        skill["damageType"] if skill else "physical",
        skill["multiplier"] if skill else 1.0,
        f"[{skill['name']}]" if skill else "공격",
    )


def resolve_combat_round(session: dict[str, Any], action_by_user: dict[str, str]) -> dict[str, Any]:
    session["updatedAt"] = _now()
    allies: list[dict[str, Any]] = session["allies"]
    enemies: list[dict[str, Any]] = session["enemies"]
    logs: list[str] = session["logs"]

    # 턴 시작: 쿨다운/도발 감소
    for unit in [*allies, *enemies]:
        for k in list(unit["cooldowns"].keys()):
            if unit["cooldowns"][k] > 0:
                unit["cooldowns"][k] -= 1
        if unit.get("tauntTurns", 0) > 0:
            unit["tauntTurns"] -= 1
        unit["dmgTakenThisTurn"] = 0
        unit["combatTurn"] = session["turn"]

    # 선공 우선권 (낭인 만월일섬, 기사 방패 돌파, 선제 각인 1턴)
    priority_ids: set[str] = set()
    for a in allies:
        if a.get("isBot") or not a.get("userId") or a["hp"] <= 0:
            continue
        if (a.get("alwaysPriority") or (session["turn"] == 1 and a.get("firstTurnPriority"))) and a.get("freezeTurns", 0) <= 0 and a.get("tornSoulTurns", 0) <= 0 and a.get("bleedTurns", 0) <= 0:
            priority_ids.add(a["id"])
        act = action_by_user.get(a["userId"], "attack")
        if act.startswith("skill_"):
            sk = next((s for s in a.get("skills", []) if s["id"] == act[6:]), None)
            if sk and sk.get("priorityMove") and a.get("freezeTurns", 0) <= 0 and a.get("tornSoulTurns", 0) <= 0 and a.get("bleedTurns", 0) <= 0:
                priority_ids.add(a["id"])

    order = resolve_turn_order(allies, enemies, priority_ids)
    logs.append(f"── 턴 {session['turn']} ──")
    target_map = session.get("targetMap") or {}

    for unit_id in order:
        if all(a["hp"] <= 0 for a in allies) or all(e["hp"] <= 0 for e in enemies):
            break
        ally = next((a for a in allies if a["id"] == unit_id), None)
        if ally:
            if not ally.get("isBot") and ally.get("userId"):
                _execute_human_action(
                    ally,
                    action_by_user.get(ally["userId"], "attack"),
                    allies,
                    enemies,
                    logs,
                    target_map.get(ally["userId"]),
                )
            elif ally["hp"] > 0:
                _execute_ai_ally(ally, allies, enemies, logs)
        else:
            enemy = next((e for e in enemies if e["id"] == unit_id), None)
            if enemy and enemy["hp"] > 0:
                _execute_enemy(enemy, allies, logs)

    # 턴 종료: 도트/재생 + 버프/디버프 1턴 감소 (+ 도트로 보스 처치 시 히든 해금 체크)
    for unit in [*allies, *enemies]:
        was_alive = unit["hp"] > 0
        _tick_unit_end_of_turn(unit, logs, opponents=(enemies if unit in allies else allies))
        if was_alive and unit["hp"] <= 0 and not unit.get("isPlayer"):
            killer_id = unit.get("lastDamagedById")
            killer = next((a for a in allies if a["id"] == killer_id), None)
            if killer:
                _check_hidden_unlocks_on_kill(killer, unit, None, logs, is_pvp=False)

    session["pendingActions"] = {}
    human_allies = [a for a in allies if not a.get("isBot") and a.get("userId")]

    # 전멸 체크
    if all(a["hp"] <= 0 for a in allies) or (human_allies and all(a["hp"] <= 0 for a in human_allies)):
        promoted_to: str | None = None
        for ha in human_allies:
            p = get_player(ha["userId"])
            if not p:
                continue
            d = compute_derived_stats(p)
            p["hp"] = max(1, round(d["maxHp"] * 0.25))
            p["stm"] = max(10, round(d["maxStm"] * 0.5))
            if p.get("classId") == STARTER_CLASS["id"]:
                rec = p.setdefault("statsRecord", {})
                rec["adventurerDeaths"] = int(rec.get("adventurerDeaths", 0)) + 1
                promoted_name = ensure_rare_promotions(p)
                if promoted_name:
                    logs.append(f"★ 모험가 패배 {RARE_UNLOCK_REQ['undead_deaths']}회 달성 — {p['name']}이(가) 히든 직업 [{promoted_name}](으)로 전직했습니다!")
                    if str(ha["userId"]) == str(session.get("ownerId")):
                        promoted_to = promoted_name
            set_player(p)
        _unregister_session(session)
        return {"status": "defeat", "logs": logs, "promotedTo": promoted_to}

    # 구간 클리어 / 최종 승리
    if all(e["hp"] <= 0 for e in enemies):
        if session["mode"] == "dungeon" and session["stageIndex"] + 1 < session["totalStages"]:
            dungeon = get_dungeon_by_id(session["dungeonId"])
            assert dungeon is not None
            session["stageIndex"] += 1
            session["turn"] += 1
            session["enemies"] = [monster_to_combatant(mid, idx) for idx, mid in enumerate(dungeon["stages"][session["stageIndex"]])]
            session["targetMap"] = {uid: session["enemies"][0]["id"] for uid in (session.get("participantIds") or [])}
            _roll_enemy_intents(session)
            for a in allies:
                if a["hp"] > 0:
                    a["stm"] = min(a["maxStm"], a["stm"] + 15)
            logs.append(f"--- {session['stageIndex'] + 1}/{session['totalStages']} 구간 돌입 (아군 기력 +15) ---")
            return {"status": "continue", "logs": logs}

        total_exp = 0
        total_gold = 0
        drop_ids: list[str] = []
        mat_drops: dict[str, int] = {}

        def _roll_mat_drops(monster_def: dict[str, Any]) -> None:
            for md in monster_def.get("materialDrops") or []:
                if random.random() < float(md.get("chance", 0.0)):
                    qty = random.randint(int(md.get("min", 1)), int(md.get("max", 1)))
                    if qty > 0:
                        mid = md["materialId"]
                        mat_drops[mid] = mat_drops.get(mid, 0) + qty

        if session["mode"] == "dungeon":
            dungeon = get_dungeon_by_id(session["dungeonId"])
            assert dungeon is not None
            for wave in dungeon["stages"]:
                for mid in wave:
                    m = get_monster_by_id(mid)
                    if not m:
                        continue
                    total_exp += m["expReward"]
                    total_gold += m["goldReward"]
                    for dr in m["drops"]:
                        if random.random() < dr["chance"]:
                            drop_ids.append(dr["itemId"])
                    _roll_mat_drops(m)
            total_exp = round(total_exp * 0.5) + dungeon["clearExpBonus"]
            total_gold = round(total_gold * 0.5) + dungeon["clearGoldBonus"]
            if dungeon["rewardItemIds"] and random.random() < 0.35:
                drop_ids.append(random.choice(dungeon["rewardItemIds"]))
            # 던전 클리어 확정 강화석 보너스
            if int(dungeon.get("minLevel", 1)) >= 16:
                mat_drops["mat_high_enhance_stone"] = mat_drops.get("mat_high_enhance_stone", 0) + 1
            else:
                mat_drops["mat_enhance_stone"] = mat_drops.get("mat_enhance_stone", 0) + 1
        else:
            for e in enemies:
                m = get_monster_by_id(e["monsterId"])
                if not m:
                    continue
                total_exp += m["expReward"]
                total_gold += m["goldReward"]
                for dr in m["drops"]:
                    if random.random() < dr["chance"]:
                        drop_ids.append(dr["itemId"])
                _roll_mat_drops(m)

        reward_targets = session.get("participantIds") or [session["ownerId"]]
        owner_levels_gained = 0
        promoted_to: str | None = None

        for uid in reward_targets:
            tp = get_player(uid)
            if not tp:
                continue
            combatant = next((a for a in allies if a.get("userId") == uid), None)
            gold_mult = 1.0 + (float(combatant.get("goldBonusPct", 0.0)) / 100.0 if combatant else 0.0)
            earned_gold = round(total_gold * gold_mult)
            tp["gold"] += earned_gold
            if earned_gold > total_gold:
                logs.append(f"{tp['name']} [대양의 패자] 골드 +{earned_gold - total_gold:,}G 보너스! (총 {earned_gold:,}G)")
            tp["hp"] = max(1, combatant["hp"] if combatant else tp["hp"])
            tp["stm"] = combatant["stm"] if combatant else tp["stm"]
            tp.setdefault("inventory", []).extend(drop_ids)
            tp_mats = tp.setdefault("materials", {})
            for mid, qty in mat_drops.items():
                tp_mats[mid] = int(tp_mats.get(mid, 0)) + qty
            kill_cnt = (
                sum(len(w) for w in (get_dungeon_by_id(session["dungeonId"]) or {}).get("stages", []))
                if session["mode"] == "dungeon"
                else len(enemies)
            )
            rec = tp.setdefault("statsRecord", {})
            rec["monstersDefeated"] = int(rec.get("monstersDefeated", 0)) + kill_cnt
            if session["mode"] == "dungeon":
                rec["dungeonsCleared"] = int(rec.get("dungeonsCleared", 0)) + 1

            if session["mode"] == "solo" and any(e["monsterId"] == "orc_chieftain" for e in enemies):
                rec["orcChieftainSolos"] = int(rec.get("orcChieftainSolos", 0)) + 1

            # 포식자는 영구 포식 스택 +1/마리 (상한 없음)
            if tp["classId"] == "predator":
                prev_st = max(0, int(rec.get("predatorStacks", 0)))
                nxt_st = prev_st + kill_cnt
                rec["predatorStacks"] = nxt_st
                if combatant:
                    combatant["predatorStacks"] = nxt_st
                if nxt_st > prev_st:
                    logs.append(f"{tp['name']} [끝없는 포식] 포식 스택 +{nxt_st - prev_st} (현재 {nxt_st} · 물공/체력 +{round(nxt_st * 0.1, 1):g}%)")

            # 무투가는 맨손 5마리 처치 시 단련 스택 +1 (최대 150)
            if tp["classId"] == "brawler" and combatant and combatant.get("unarmed"):
                prev_bt = min(150, max(0, int(rec.get("brawlerStacks", 0))))
                prev_k = max(prev_bt * 5, int(rec.get("brawlerUnarmedKills", 0)))
                nxt_k = prev_k + kill_cnt
                nxt_bt = min(150, nxt_k // 5)
                rec["brawlerUnarmedKills"] = nxt_k
                rec["brawlerStacks"] = nxt_bt
                combatant["brawlerStacks"] = nxt_bt
                if nxt_bt > prev_bt:
                    logs.append(f"{tp['name']} [단련] 단련 스택 +{nxt_bt - prev_bt} (현재 {nxt_bt}/150 · 물공 +{round(nxt_bt * 0.2, 1):g}% / 체력 +{round(nxt_bt * 0.15, 1):g}% / 방어 +{round(nxt_bt * 0.5, 1):g})")
                elif nxt_bt < 150:
                    logs.append(f"{tp['name']} [단련] 수련 진행 ({nxt_k % 5}/5 · 현재 {nxt_bt}/150)")

            # 정령사: 전투 승리 시 계약된 정령 전원 동반 성장 (EXP + 유대감)
            if tp["classId"] == "spiritist" and tp.get("spirits"):
                sp_exp = max(10, round(total_exp * 0.40))
                sp_notes = grant_spirits_battle_exp(tp, sp_exp, affinity_gain=3)
                if sp_notes:
                    logs.append(f"{tp['name']} [정령 성장] " + ", ".join(sp_notes))

            # 고행자 파티 승리 시 신성의 대리인 처치 보상으로도 성자 해금
            if (
                any(e.get("monsterId") == "divine_emissary" for e in enemies)
                and tp["classId"] == "priest"
                and tp.get("advancementTier2") == "pri_t2_ascetic"
                and combatant
                and not combatant.get("promotedTo")
            ):
                _promote_hidden(combatant, "saint", "신성의 대리인 처치", logs)
                tp = get_player(uid) or tp

            # 희귀 직업 해금 판정: 전사/궁수로 12,500 G 이상 보유 상태에서 고블린 처치 시 해적 각성 (히든 1개 제한 무관)
            if combatant and not combatant.get("promotedTo"):
                defeated_goblin = any(e.get("monsterId") == "goblin" for e in enemies)
                if not defeated_goblin and session["mode"] == "dungeon":
                    d_def = get_dungeon_by_id(session["dungeonId"]) or {}
                    defeated_goblin = any(
                        mid == "goblin"
                        for wave in d_def.get("stages", [])
                        for mid in wave
                    )
                if tp["classId"] in ("warrior", "archer") and defeated_goblin and int(tp.get("gold", 0)) >= 12500:
                    _promote_hidden(combatant, "pirate", "탐욕의 보물 수집", logs)
                    tp = get_player(uid) or tp

            prev_class = tp["classId"]
            gained = grant_exp(tp, total_exp)
            set_player(tp)
            if prev_class != tp["classId"] and tp["classId"] == "mimic":
                logs.append(f"★ Lv.30 무직 도달 — {tp['name']}이(가) 히든 직업 [흉내쟁이](으)로 전직했습니다!")
            if uid == session["ownerId"]:
                owner_levels_gained = gained
                if combatant and combatant.get("promotedTo"):
                    promoted_to = combatant["promotedTo"]
                elif prev_class != tp["classId"] and tp["classId"] == "mimic":
                    promoted_to = "흉내쟁이"

        # 정령의 호수: 마법사 계열 사냥 승리 후 1% 확률 등장
        spirit_lake_offer = False
        if session["mode"] == "solo":
            owner_p = get_player(session["ownerId"])
            if owner_p and owner_p.get("classId") == "mage" and random.random() < SPIRIT_LAKE_CHANCE:
                _spirit_lake_offers[str(session["ownerId"])] = _now()
                spirit_lake_offer = True

        mat_drop_names = [
            f"{get_material_by_id(mid)['name'] if get_material_by_id(mid) else mid} x{qty}"
            for mid, qty in mat_drops.items()
        ]
        _unregister_session(session)
        return {
            "status": "victory",
            "logs": logs,
            "rewards": {
                "exp": total_exp,
                "gold": total_gold,
                "dropNames": [get_equipment_by_id(i)["name"] if get_equipment_by_id(i) else i for i in drop_ids],
                "materialDropNames": mat_drop_names,
                "levelsGained": owner_levels_gained,
                "promotedTo": promoted_to,
                "spiritLakeOffer": spirit_lake_offer,
                "monsterId": enemies[0].get("monsterId") if enemies else None,
                "dungeonId": session.get("dungeonId"),
                "participantCount": len(reward_targets),
            },
        }

    session["turn"] += 1
    _roll_enemy_intents(session)
    for ha in human_allies:
        p = get_player(ha["userId"])
        if not p:
            continue
        p["hp"] = max(0, ha["hp"])
        p["stm"] = ha["stm"]
        set_player(p)
    return {"status": "continue", "logs": logs}


def flee_session(session: dict[str, Any]) -> dict[str, Any]:
    for ha in [a for a in session["allies"] if not a.get("isBot") and a.get("userId")]:
        p = get_player(ha["userId"])
        if not p:
            continue
        p["hp"] = max(1, ha["hp"])
        p["stm"] = ha["stm"]
        set_player(p)
    _unregister_session(session)
    return {"status": "fled", "logs": session["logs"]}


def _tick_unit_end_of_turn(
    unit: dict[str, Any],
    logs: list[str],
    opponents: list[dict[str, Any]] | None = None,
) -> None:
    if _is_status_immune(unit):
        _clear_negative_statuses(unit)
    if unit["hp"] > 0 and unit.get("regenPct", 0.0) > 0 and unit["hp"] < unit["maxHp"]:
        heal = max(1, round(unit["maxHp"] * (unit["regenPct"] / 100.0)))
        unit["hp"] = min(unit["maxHp"], unit["hp"] + heal)
        cid = unit.get("classId")
        regen_tag = (
            "부동(不動)" if cid == "golem"
            else "대양의 패자" if cid == "pirate"
            else "신성" if cid == "saint"
            else "재생 각인"
        )
        logs.append(f"{unit['name']} [{regen_tag}] 체력 +{heal}")

    if unit["hp"] > 0 and int(unit.get("turnStmRegen", 0)) > 0 and unit["stm"] < unit["maxStm"]:
        s_gain = int(unit["turnStmRegen"])
        unit["stm"] = min(unit["maxStm"], unit["stm"] + s_gain)
        cid = unit.get("classId")
        stm_tag = "정령 공명" if cid == "spiritist" else "신속 각인"
        logs.append(f"{unit['name']} [{stm_tag}] 기력 +{s_gain}")

    # 정령사: 계약된 모든 정령의 턴 종료 자동 행동 (화염=화상, 빙하=빙결, 뇌전=마비, 폭풍=출혈, 대지=방어막 확률)
    if unit["hp"] > 0 and unit.get("classId") == "spiritist" and unit.get("spirits"):
        living_opp = [o for o in (opponents or []) if o["hp"] > 0]
        proc_bonus = float(unit.get("statusProcBonus", 0.0))
        sp_parts = []
        for sp in unit["spirits"]:
            el = sp.get("element", "fire")
            pw = float(sp.get("power", 1.0))
            em = SPIRIT_ELEMENTS.get(el, SPIRIT_ELEMENTS["fire"])["emoji"]
            if el == "fire" and living_opp:
                tgt = random.choice(living_opp)
                r = resolve_damage(
                    raw_power=unit["magPower"],
                    target_def=tgt["def"],
                    target_dodge_pct=0.0,
                    target_def_down_pct=_get_def_down_pct(tgt),
                    target_vuln_pct=tgt["vulnPct"] if tgt.get("buffTurns", 0) > 0 else 0,
                    ignore_def_pct=float(unit.get("ignoreDefBonusPct", 0.0)),
                    attacker_atk_down_pct=_get_atk_down_pct(unit, "magical"),
                    crit_chance=unit["critChance"],
                    crit_damage=unit["critDamage"],
                    multiplier=0.22 * pw,
                    target_crit_immune=bool(tgt.get("critImmune") or tgt.get("classId") == "golem"),
                )
                m = apply_damage_with_mitigation(tgt, r["damage"])
                tgt["lastDamagedById"] = unit["id"]
                tag = ""
                if tgt["hp"] > 0 and not _is_status_immune(tgt) and random.random() < min(1.0, 0.22 + proc_bonus):
                    tgt["burnTurns"] = max(tgt.get("burnTurns", 0), 1)
                    tag = "(화상)"
                sp_parts.append(f"{em}{m['hpLost']}{tag}")
            elif el == "ice" and living_opp:
                tgt = random.choice(living_opp)
                r = resolve_damage(
                    raw_power=unit["magPower"],
                    target_def=tgt["def"],
                    target_dodge_pct=0.0,
                    target_def_down_pct=_get_def_down_pct(tgt),
                    target_vuln_pct=tgt["vulnPct"] if tgt.get("buffTurns", 0) > 0 else 0,
                    ignore_def_pct=float(unit.get("ignoreDefBonusPct", 0.0)),
                    attacker_atk_down_pct=_get_atk_down_pct(unit, "magical"),
                    crit_chance=unit["critChance"],
                    crit_damage=unit["critDamage"],
                    multiplier=0.20 * pw,
                    target_crit_immune=bool(tgt.get("critImmune") or tgt.get("classId") == "golem"),
                )
                m = apply_damage_with_mitigation(tgt, r["damage"])
                tgt["lastDamagedById"] = unit["id"]
                tag = ""
                if tgt["hp"] > 0 and not _is_status_immune(tgt) and random.random() < min(1.0, 0.20 + proc_bonus):
                    tgt["freezeTurns"] = max(tgt.get("freezeTurns", 0), 1)
                    tag = "(빙결)"
                sp_parts.append(f"{em}{m['hpLost']}{tag}")
            elif el == "lightning" and living_opp:
                tgt = random.choice(living_opp)
                r = resolve_damage(
                    raw_power=unit["magPower"],
                    target_def=tgt["def"],
                    target_dodge_pct=0.0,
                    target_def_down_pct=_get_def_down_pct(tgt),
                    target_vuln_pct=tgt["vulnPct"] if tgt.get("buffTurns", 0) > 0 else 0,
                    ignore_def_pct=min(90.0, float(unit.get("ignoreDefBonusPct", 0.0)) + 15.0),
                    attacker_atk_down_pct=_get_atk_down_pct(unit, "magical"),
                    crit_chance=unit["critChance"],
                    crit_damage=unit["critDamage"],
                    multiplier=0.24 * pw,
                    target_crit_immune=bool(tgt.get("critImmune") or tgt.get("classId") == "golem"),
                )
                m = apply_damage_with_mitigation(tgt, r["damage"])
                tgt["lastDamagedById"] = unit["id"]
                tag = ""
                if tgt["hp"] > 0 and not _is_status_immune(tgt) and random.random() < min(1.0, 0.18 + proc_bonus):
                    tgt["paralyzeTurns"] = max(tgt.get("paralyzeTurns", 0), 1)
                    tag = "(마비)"
                sp_parts.append(f"{em}{m['hpLost']}{tag}")
            elif el == "storm" and living_opp:
                tgt = random.choice(living_opp)
                r = resolve_damage(
                    raw_power=unit["magPower"],
                    target_def=tgt["def"],
                    target_dodge_pct=0.0,
                    target_def_down_pct=_get_def_down_pct(tgt),
                    target_vuln_pct=tgt["vulnPct"] if tgt.get("buffTurns", 0) > 0 else 0,
                    ignore_def_pct=float(unit.get("ignoreDefBonusPct", 0.0)),
                    attacker_atk_down_pct=_get_atk_down_pct(unit, "magical"),
                    crit_chance=unit["critChance"],
                    crit_damage=unit["critDamage"],
                    multiplier=0.20 * pw,
                    target_crit_immune=bool(tgt.get("critImmune") or tgt.get("classId") == "golem"),
                )
                m = apply_damage_with_mitigation(tgt, r["damage"])
                tgt["lastDamagedById"] = unit["id"]
                tag = ""
                if tgt["hp"] > 0 and not _is_status_immune(tgt) and random.random() < min(1.0, 0.22 + proc_bonus):
                    tgt["bleedTurns"] = max(tgt.get("bleedTurns", 0), 1)
                    tag = "(출혈)"
                sp_parts.append(f"{em}{m['hpLost']}{tag}")
            elif el == "earth":
                if random.random() < min(1.0, 0.32 + proc_bonus):
                    sh = max(1, round(unit["maxHp"] * min(0.12, 0.035 * pw)))
                    unit["shield"] += sh
                    sp_parts.append(f"{em}+{sh}보호막")
        if sp_parts:
            logs.append(f"{unit['name']} [정령 행동] " + " · ".join(sp_parts))

    if unit["hp"] > 0 and (unit.get("poisonTurns", 0) > 0 or unit.get("poisonStacks", 0) > 0):
        stacks = int(unit.get("poisonStacks", 0))
        pct_dmg = round(unit["maxHp"] * (float(unit.get("poisonPct", 0.0)) / 100.0)) if unit.get("poisonPct", 0.0) > 0 else 0
        stack_dmg = round(unit["maxHp"] * (0.025 * stacks)) if stacks > 0 else 0
        pdmg = max(1, max(int(unit.get("poisonDmg", 0)), pct_dmg, stack_dmg))
        apply_damage_with_mitigation(unit, pdmg)
        st_txt = f" ({stacks}스택)" if stacks > 0 else ""
        logs.append(f"{unit['name']} 중독 피해 -{pdmg}{st_txt}")
        if unit.get("poisonTurns", 0) > 0:
            unit["poisonTurns"] -= 1
            if unit["poisonTurns"] == 0:
                unit["poisonDmg"] = 0
                unit["poisonPct"] = 0.0

    if unit["hp"] > 0 and unit.get("burnTurns", 0) > 0:
        bdmg = max(1, round(unit["maxHp"] * 0.05))
        apply_damage_with_mitigation(unit, bdmg)
        logs.append(f"{unit['name']} 화상 피해 -{bdmg}")
        unit["burnTurns"] -= 1

    if unit["hp"] > 0 and unit.get("bleedTurns", 0) > 0:
        bl_dmg = max(1, round(unit["maxHp"] * 0.075))
        apply_damage_with_mitigation(unit, bl_dmg)
        logs.append(f"{unit['name']} 출혈 피해 -{bl_dmg}")
        unit["bleedTurns"] -= 1

    for field in ("stunTurns", "freezeTurns", "paralyzeTurns", "tornSoulTurns", "atkDownTurns", "defDownTurns"):
        if unit.get(field, 0) > 0:
            unit[field] -= 1
            if unit[field] == 0:
                if field == "atkDownTurns":
                    unit["atkDownPct"] = 0
                elif field == "defDownTurns":
                    unit["defDownPct"] = 0

    if unit.get("buffTurns", 0) > 0:
        unit["buffTurns"] -= 1
        if unit["buffTurns"] == 0:
            unit["dodgeBonusPct"] = 0
            unit["critChanceBonus"] = 0
            unit["critDmgBonus"] = 0
            unit["damageBuffPct"] = 0
            unit["vulnPct"] = 0

    if unit.get("reflectTurns", 0) > 0:
        unit["reflectTurns"] -= 1
        unit["reflectPct"] = 0
    if unit.get("parryTurns", 0) > 0:
        unit["parryTurns"] -= 1
        unit["parryReducePct"] = 0
        unit["reflectPct"] = 0
        unit["reflectIncoming"] = False
    if unit.get("guardTurns", 0) > 0:
        unit["guardTurns"] -= 1
    if unit.get("dmgReduceTurns", 0) > 0:
        unit["dmgReduceTurns"] -= 1
        if unit["dmgReduceTurns"] == 0:
            unit["dmgReducePct"] = 0
            unit["storeBlockedPct"] = 0


def step_combat_turn(player: dict[str, Any], session: dict[str, Any], action: str) -> dict[str, Any]:
    if action == "flee":
        return flee_session(session)
    return resolve_combat_round(session, {str(player["userId"]): action})


# ── PvP 1:1 턴제 결투 ────────────────────────────────────────────────

def create_pvp_invite(challenger: dict[str, Any], target: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    _prune_expired()
    uid1, uid2 = str(challenger["userId"]), str(target["userId"])
    if uid1 == uid2:
        return None, "자기 자신과는 대결할 수 없습니다."
    inv_id = f"pvp_{int(time.time() * 1000)}_{random.randint(100, 999)}"
    invite: dict[str, Any] = {
        "id": inv_id,
        "challengerId": uid1,
        "targetId": uid2,
        "challengerName": challenger["name"],
        "targetName": target["name"],
        "challengerLevel": challenger["level"],
        "targetLevel": target["level"],
        "updatedAt": _now(),
    }
    _pvp_invites[inv_id] = invite
    return invite, None


def get_pvp_invite(inv_id: str) -> dict[str, Any] | None:
    _prune_expired()
    return _pvp_invites.get(inv_id)


def decline_pvp_invite(inv_id: str) -> None:
    _pvp_invites.pop(inv_id, None)


def accept_pvp_invite(inv_id: str, user_id: str | int) -> tuple[dict[str, Any] | None, str | None]:
    inv = get_pvp_invite(inv_id)
    if not inv:
        return None, "만료되었거나 취소된 대결 신청입니다."
    if str(user_id) != inv["targetId"]:
        return None, "도전받은 유저만 수락할 수 있습니다."
    p1 = get_player(inv["challengerId"])
    p2 = get_player(inv["targetId"])
    if not p1 or not p2:
        decline_pvp_invite(inv_id)
        return None, "참여자 캐릭터를 찾을 수 없습니다."
    _pvp_invites.pop(inv_id, None)

    u1 = player_to_combatant(p1, full_restore=True)
    u2 = player_to_combatant(p2, full_restore=True)
    session: dict[str, Any] = {
        "id": f"pvps_{int(time.time() * 1000)}_{random.randint(100, 999)}",
        "mode": "pvp",
        "turn": 1,
        "fighters": [u1, u2],
        "participantIds": [u1["userId"], u2["userId"]],
        "pendingActions": {},
        "logs": [f"{u1['name']} vs {u2['name']} — 결투 시작! (실제 체력·물약 소모 없음)"],
        "updatedAt": _now(),
        "channelId": None,
        "messageId": None,
    }
    _pvp_sessions[session["id"]] = session
    return session, None


def get_pvp_session(session_id: str) -> dict[str, Any] | None:
    _prune_expired()
    return _pvp_sessions.get(session_id)


def submit_pvp_action(session: dict[str, Any], user_id: str | int, action: str) -> dict[str, Any]:
    uid = str(user_id)
    fighter = next((f for f in session["fighters"] if f["userId"] == uid), None)
    if not fighter:
        return {"error": "이 결투의 참여자가 아닙니다."}
    if action.startswith("item_"):
        return {"error": "결투에서는 물약을 사용할 수 없습니다."}
    session["pendingActions"][uid] = action
    session["updatedAt"] = _now()
    ready_count = sum(1 for f in session["fighters"] if session["pendingActions"].get(f["userId"]))
    return {"error": None, "allReady": ready_count == 2, "readyCount": ready_count}


def _record_pvp_result(
    winner_uid: str | None,
    loser_uid: str | None,
    *,
    winner_combatant: dict[str, Any] | None = None,
    logs: list[str] | None = None,
) -> None:
    req_streak = HIDDEN_UNLOCK_REQ["predator_pvp_streak"]
    if winner_uid:
        wp = get_player(winner_uid)
        if wp:
            wrec = wp.setdefault("statsRecord", {})
            wrec["pvpWins"] = wrec.get("pvpWins", 0) + 1
            if wp.get("classId") == "warrior" and wp.get("advancementTier2") == "war_t2_berserker":
                streak = max(0, int(wrec.get("berserkerPvpWinStreak", 0))) + 1
                wrec["berserkerPvpWinStreak"] = streak
                set_player(wp)
                if streak >= req_streak:
                    if winner_combatant is not None and logs is not None:
                        _promote_hidden(winner_combatant, "predator", f"광전사 PvP {req_streak}연승 달성", logs)
                    else:
                        from .formulas import ensure_hidden_promotions
                        if ensure_hidden_promotions(wp):
                            set_player(wp)
                elif logs is not None:
                    logs.append(f"{wp['name']} 광전사 PvP 연승: {streak}/{req_streak}")
            else:
                set_player(wp)
    if loser_uid:
        lp = get_player(loser_uid)
        if lp:
            lrec = lp.setdefault("statsRecord", {})
            lrec["pvpLosses"] = lrec.get("pvpLosses", 0) + 1
            if lp.get("classId") == "warrior" and lp.get("advancementTier2") == "war_t2_berserker":
                if int(lrec.get("berserkerPvpWinStreak", 0)) > 0 and logs is not None:
                    logs.append(f"{lp['name']} 광전사 PvP 연승이 초기화되었습니다.")
                lrec["berserkerPvpWinStreak"] = 0
            set_player(lp)


def resolve_pvp_round(session: dict[str, Any]) -> dict[str, Any]:
    session["updatedAt"] = _now()
    f1, f2 = session["fighters"]
    logs: list[str] = session["logs"]
    actions = dict(session["pendingActions"])

    for u in (f1, f2):
        for k in list(u["cooldowns"].keys()):
            if u["cooldowns"][k] > 0:
                u["cooldowns"][k] -= 1
        u["dmgTakenThisTurn"] = 0
        u["combatTurn"] = session["turn"]

    priority_ids: set[str] = set()
    for u in (f1, f2):
        if u["hp"] <= 0 or u.get("freezeTurns", 0) > 0 or u.get("tornSoulTurns", 0) > 0 or u.get("bleedTurns", 0) > 0:
            continue
        if u.get("alwaysPriority") or (session["turn"] == 1 and u.get("firstTurnPriority")):
            priority_ids.add(u["id"])
        act = actions.get(u["userId"], "attack")
        if act.startswith("skill_"):
            sk = next((s for s in u.get("skills", []) if s["id"] == act[6:]), None)
            if sk and sk.get("priorityMove"):
                priority_ids.add(u["id"])

    order = resolve_turn_order([f1], [f2], priority_ids)
    logs.append(f"── 턴 {session['turn']} ──")
    for uid in order:
        if f1["hp"] <= 0 or f2["hp"] <= 0:
            break
        actor = f1 if f1["id"] == uid else f2
        opp = f2 if actor is f1 else f1
        _execute_human_action(actor, actions.get(actor["userId"], "attack"), [actor], [opp], logs, opp["id"], is_pvp=True)

    _tick_unit_end_of_turn(f1, logs, opponents=[f2])
    _tick_unit_end_of_turn(f2, logs, opponents=[f1])
    session["pendingActions"] = {}

    if f1["hp"] <= 0 or f2["hp"] <= 0:
        _pvp_sessions.pop(session["id"], None)
        if f1["hp"] <= 0 and f2["hp"] <= 0:
            return {"status": "draw", "winner": None, "loser": None, "logs": logs}
        winner, loser = (f1, f2) if f1["hp"] > 0 else (f2, f1)
        _record_pvp_result(winner["userId"], loser["userId"], winner_combatant=winner, logs=logs)
        return {"status": "finished", "winner": winner, "loser": loser, "logs": logs}

    session["turn"] += 1
    return {"status": "continue", "logs": logs}


def forfeit_pvp_session(session: dict[str, Any], user_id: str | int) -> dict[str, Any]:
    uid = str(user_id)
    f1, f2 = session["fighters"]
    loser = f1 if f1["userId"] == uid else f2
    winner = f2 if loser is f1 else f1
    session["logs"].append(f"{loser['name']} 기권!")
    _pvp_sessions.pop(session["id"], None)
    _record_pvp_result(winner["userId"], loser["userId"], winner_combatant=winner, logs=session["logs"])
    return {"status": "finished", "winner": winner, "loser": loser, "logs": session["logs"]}
