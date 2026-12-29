"""FANTASY — 1~4인 실유저 파티 던전 & 1인 사냥 전투 엔진 (Python)."""

from __future__ import annotations

import random
import time
from typing import Any

from .formulas import (
    apply_damage_with_mitigation,
    compute_derived_stats,
    create_ai_ally_combatant,
    grant_exp,
    monster_to_combatant,
    player_to_combatant,
    resolve_damage,
    resolve_turn_order,
)
from .game_data import (
    STARTER_CLASS,
    get_consumable_by_id,
    get_dungeon_by_id,
    get_equipment_by_id,
    get_monster_by_id,
)
from .storage import get_player, set_player

_active_sessions: dict[str, dict[str, Any]] = {}
_user_to_session: dict[str, str] = {}
_party_rooms: dict[str, dict[str, Any]] = {}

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


def create_solo_combat(player: dict[str, Any], monster_id: str) -> dict[str, Any] | None:
    _prune_expired()
    monster = get_monster_by_id(monster_id)
    if not monster:
        return None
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


def _get_atk_down_pct(unit: dict[str, Any]) -> float:
    pct = unit["atkDownPct"] if unit.get("atkDownTurns", 0) > 0 else 0
    if unit.get("freezeTurns", 0) > 0:
        pct += 20
    return min(80.0, float(pct))


def _try_apply_stun(target: dict[str, Any], chance: float, turns: int, logs: list[str]) -> None:
    if random.random() >= chance:
        return
    target["stunTurns"] = max(target.get("stunTurns", 0), turns)
    logs.append(f"{target['name']} {turns}턴 스턴!")


def _apply_debuffs(actor: dict[str, Any], target: dict[str, Any], skill: dict[str, Any], logs: list[str]) -> None:
    if skill.get("defDownTurns") and skill.get("defDownPct"):
        target["defDownTurns"] = max(target.get("defDownTurns", 0), skill["defDownTurns"])
        target["defDownPct"] = max(target.get("defDownPct", 0), skill["defDownPct"])
        logs.append(f"{target['name']} 방어력 -{skill['defDownPct']}% ({skill['defDownTurns']}턴)")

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


def _apply_buff_stats(unit: dict[str, Any], skill: dict[str, Any]) -> None:
    turns = skill.get("buffTurns", 2)
    unit["buffTurns"] = max(unit.get("buffTurns", 0), turns)
    unit["dodgeBonusPct"] = max(unit.get("dodgeBonusPct", 0), skill.get("dodgeBonusPct", 0))
    unit["critChanceBonus"] = max(unit.get("critChanceBonus", 0), skill.get("critChanceBonus", 0))
    unit["critDmgBonus"] = max(unit.get("critDmgBonus", 0), skill.get("critDmgBonus", 0))
    unit["damageBuffPct"] = max(unit.get("damageBuffPct", 0), skill.get("damageBuffPct", 0))
    unit["vulnPct"] = max(unit.get("vulnPct", 0), skill.get("vulnPct", 0))


def _execute_skill(
    actor: dict[str, Any],
    skill: dict[str, Any],
    allies: list[dict[str, Any]],
    enemies: list[dict[str, Any]],
    logs: list[str],
    preferred_target_id: str | None = None,
) -> None:
    kind = skill.get("kind")
    if kind == "tbd" or skill.get("disabled"):
        logs.append(f"{actor['name']} · 아직 미정인 스킬입니다.")
        return

    actor["stm"] = max(0, actor["stm"] - skill.get("stmCost", 0))
    if skill.get("cooldown", 0) > 0:
        actor["cooldowns"][skill["id"]] = skill["cooldown"]

    # 체력 소모 (광전사 광란 / 고행자 고행의 매 등)
    if skill.get("hpCostPct"):
        cost = max(1, round(actor["maxHp"] * (skill["hpCostPct"] / 100.0)))
        actor["hp"] = max(1, actor["hp"] - cost)
        logs.append(f"{actor['name']} 체력 -{cost} 소모")

    # 흉내쟁이 고정 스킬: 4종 초월기 중 무작위 1종 발동
    if kind == "mimic":
        roll = random.choice(("strike", "rapid", "mana", "holy"))
        if roll == "holy":
            amt = round(actor["maxHp"] * 0.60)
            actor["hp"] = min(actor["maxHp"], actor["hp"] + amt)
            logs.append(f"{actor['name']} [흉내 → 초(超)-성광] -> 체력 +{amt}")
            return

        living = [e for e in enemies if e["hp"] > 0]
        target = next((e for e in living if e["id"] == preferred_target_id), None) or (living[0] if living else None)
        if not target:
            return
        raw_power = max(actor["physPower"], actor["magPower"])
        atk_down = _get_atk_down_pct(actor)
        target_def_down = target["defDownPct"] if target.get("defDownTurns", 0) > 0 else 0
        target_dodge = target["dodgeBonusPct"] if target.get("buffTurns", 0) > 0 else 0
        target_vuln = target["vulnPct"] if target.get("buffTurns", 0) > 0 else 0
        extra_cc = actor["critChanceBonus"] if actor.get("buffTurns", 0) > 0 else 0
        extra_cd = actor["critDmgBonus"] if actor.get("buffTurns", 0) > 0 else 0
        dmg_buff = actor["damageBuffPct"] if actor.get("buffTurns", 0) > 0 else 0

        if roll == "strike":
            res = resolve_damage(
                raw_power=raw_power,
                target_def=target["def"],
                target_dodge_pct=target_dodge,
                target_def_down_pct=target_def_down,
                target_vuln_pct=target_vuln,
                attacker_atk_down_pct=atk_down,
                crit_chance=actor["critChance"],
                crit_damage=actor["critDamage"],
                extra_crit_chance=extra_cc,
                extra_crit_damage=extra_cd,
                attacker_dmg_buff_pct=dmg_buff,
                multiplier=6.0,
            )
            if res["dodged"]:
                logs.append(f"{actor['name']} [흉내 → 초(超)-일격] -> {target['name']} 회피!")
            else:
                apply_damage_with_mitigation(target, res["damage"])
                logs.append(f"{actor['name']} [흉내 → 초(超)-일격] -> {target['name']} {res['damage']}{' 치명타!' if res['isCrit'] else ''}")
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
                    attacker_atk_down_pct=atk_down,
                    crit_chance=actor["critChance"],
                    crit_damage=actor["critDamage"],
                    extra_crit_chance=extra_cc,
                    extra_crit_damage=extra_cd,
                    attacker_dmg_buff_pct=dmg_buff,
                    multiplier=1.25,
                )
                if res["dodged"]:
                    dodges += 1
                    continue
                apply_damage_with_mitigation(target, res["damage"])
                total_dmg += res["damage"]
                if res["isCrit"]:
                    crits += 1
            crit_txt = f" (치명타 {crits})" if crits > 0 else ""
            dodge_txt = f" (회피 {dodges})" if dodges > 0 else ""
            logs.append(f"{actor['name']} [흉내 → 초(超)-속사] {hits}타 -> {target['name']} {total_dmg}{crit_txt}{dodge_txt}")
            return

        # mana: 450% 피해 + 화상/빙결/마비 중 1종 2턴
        res = resolve_damage(
            raw_power=raw_power,
            target_def=target["def"],
            target_dodge_pct=target_dodge,
            target_def_down_pct=target_def_down,
            target_vuln_pct=target_vuln,
            attacker_atk_down_pct=atk_down,
            crit_chance=actor["critChance"],
            crit_damage=actor["critDamage"],
            extra_crit_chance=extra_cc,
            extra_crit_damage=extra_cd,
            attacker_dmg_buff_pct=dmg_buff,
            multiplier=4.5,
        )
        if res["dodged"]:
            logs.append(f"{actor['name']} [흉내 → 초(超)-마나샷] -> {target['name']} 회피!")
            return
        apply_damage_with_mitigation(target, res["damage"])
        logs.append(f"{actor['name']} [흉내 → 초(超)-마나샷] -> {target['name']} {res['damage']}{' 치명타!' if res['isCrit'] else ''}")
        if target["hp"] > 0:
            st = random.choice(("burn", "freeze", "paralyze"))
            if st == "burn":
                target["burnTurns"] = max(target.get("burnTurns", 0), 2)
                logs.append(f"{target['name']} 화상 (2턴 · 턴당 체력 5%)")
            elif st == "freeze":
                target["freezeTurns"] = max(target.get("freezeTurns", 0), 2)
                logs.append(f"{target['name']} 빙결 (2턴 · 선공 불가/공격 -20%)")
            else:
                target["paralyzeTurns"] = max(target.get("paralyzeTurns", 0), 2)
                logs.append(f"{target['name']} 마비 (2턴 · 30% 공격 불가)")
        return

    # 자가 회복 (모험가 응급 처치 / 고행자 인내)
    if kind == "heal_pct":
        amt = round(actor["maxHp"] * (skill["healMaxHpPct"] / 100.0))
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
        amt = round(t["maxHp"] * (skill["healMaxHpPct"] / 100.0) + actor["magPower"] * skill.get("multiplier", 1.0))
        t["hp"] = min(t["maxHp"], t["hp"] + amt)
        logs.append(f"{actor['name']} [{skill['name']}] -> {t['name']} 체력 +{amt}")
        return

    # 사제 축복 / 비숍 성광 치유
    if kind == "sanctuary":
        for a in [x for x in allies if x["hp"] > 0]:
            heal = round(a["maxHp"] * (skill["healMaxHpPct"] / 100.0) + actor["magPower"] * skill.get("magHealRatio", 0.0))
            a["hp"] = min(a["maxHp"], a["hp"] + heal)
            sh = 0
            if skill.get("shieldMaxHpPct"):
                sh = round(a["maxHp"] * (skill["shieldMaxHpPct"] / 100.0))
                a["shield"] += sh
            if skill.get("cleanse"):
                a["stunTurns"] = 0
                a["poisonTurns"] = 0
                a["burnTurns"] = 0
                a["freezeTurns"] = 0
                a["paralyzeTurns"] = 0
                a["atkDownTurns"] = 0
                a["defDownTurns"] = 0
            logs.append(f"{actor['name']} [{skill['name']}] -> {a['name']} 회복+{heal}{f', 보호막+{sh}' if sh else ''}")
        return

    # 비숍 신의 가호 / 주교 후보 격려의 기도
    if kind == "party_buff":
        for a in [x for x in allies if x["hp"] > 0]:
            _apply_buff_stats(a, skill)
            sh = 0
            if skill.get("shieldMaxHpPct"):
                sh = round(a["maxHp"] * (skill["shieldMaxHpPct"] / 100.0))
                a["shield"] += sh
        logs.append(
            f"{actor['name']} [{skill['name']}] 아군 전원 {skill.get('buffTurns', 2)}턴 버프 "
            f"(피해+{skill.get('damageBuffPct', 0)}% 치확+{skill.get('critChanceBonus', 0)}% 보호막+{skill.get('shieldMaxHpPct', 0)}%)"
        )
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
            sh = round(actor["maxHp"] * (skill["shieldMaxHpPct"] / 100.0))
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
        if skill.get("tauntTurns"):
            actor["tauntTurns"] = skill["tauntTurns"]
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
            amt = round(alive[0]["maxHp"] * (skill["healLowestPct"] / 100.0))
            alive[0]["hp"] = min(alive[0]["maxHp"], alive[0]["hp"] + amt)
            logs.append(f"{actor['name']} [{skill['name']}] -> {alive[0]['name']} 치유 +{amt}")

    if kind == "hybrid_attack":
        raw_power = actor["physPower"] + actor["magPower"]
    elif kind == "def_bonus_attack":
        base_pow = actor["magPower"] if skill.get("scalingStat") == "magAtk" else actor["physPower"]
        raw_power = base_pow + round(actor["def"] * skill.get("defScaleRatio", 0.5))
    else:
        raw_power = actor["magPower"] if skill.get("scalingStat") == "magAtk" else actor["physPower"]

    for target in targets:
        if skill.get("minHits") and skill.get("maxHits"):
            hit_count = random.randint(skill["minHits"], skill["maxHits"])
        else:
            hit_count = skill.get("hits", 1)

        total_dmg = 0
        crits = 0
        dodges = 0
        for _ in range(hit_count):
            if target["hp"] <= 0:
                break
            res = resolve_damage(
                raw_power=raw_power,
                target_def=target["def"],
                target_dodge_pct=target["dodgeBonusPct"] if target.get("buffTurns", 0) > 0 else 0,
                target_def_down_pct=target["defDownPct"] if target.get("defDownTurns", 0) > 0 else 0,
                target_vuln_pct=target["vulnPct"] if target.get("buffTurns", 0) > 0 else 0,
                ignore_def_pct=skill.get("ignoreDefPct", 0),
                attacker_atk_down_pct=_get_atk_down_pct(actor),
                crit_chance=actor["critChance"],
                crit_damage=actor["critDamage"],
                extra_crit_chance=skill.get("critBonus", 0) + (actor["critChanceBonus"] if actor.get("buffTurns", 0) > 0 else 0),
                extra_crit_damage=actor["critDmgBonus"] if actor.get("buffTurns", 0) > 0 else 0,
                crit_extra_bonus_pct=skill.get("critExtraBonusPct", 0),
                attacker_dmg_buff_pct=actor["damageBuffPct"] if actor.get("buffTurns", 0) > 0 else 0,
                multiplier=skill.get("multiplier", 1.0),
            )
            if res["dodged"]:
                dodges += 1
                continue
            apply_damage_with_mitigation(target, res["damage"])
            total_dmg += res["damage"]
            if res["isCrit"]:
                crits += 1

        hit_txt = f" {hit_count}타" if hit_count > 1 else ""
        crit_txt = f" (치명타 {crits})" if crits > 0 else ""
        dodge_txt = f" (회피 {dodges})" if dodges > 0 else ""
        heal_txt = ""
        if skill.get("lifestealPct") and total_dmg > 0:
            drain = max(1, round(total_dmg * (skill["lifestealPct"] / 100.0)))
            actor["hp"] = min(actor["maxHp"], actor["hp"] + drain)
            heal_txt = f" (흡혈 +{drain})"
        logs.append(f"{actor['name']} [{skill['name']}]{hit_txt} -> {target['name']} {total_dmg}{crit_txt}{dodge_txt}{heal_txt}")

        if target["hp"] > 0:
            _apply_debuffs(actor, target, skill, logs)
            if skill.get("stunChance"):
                _try_apply_stun(target, skill["stunChance"], skill.get("stunTurns", 1), logs)


def _execute_human_action(
    actor: dict[str, Any],
    action: str,
    allies: list[dict[str, Any]],
    enemies: list[dict[str, Any]],
    logs: list[str],
    preferred_target_id: str | None = None,
) -> None:
    if actor["hp"] <= 0:
        return
    if actor.get("stunTurns", 0) > 0:
        logs.append(f"{actor['name']} 스턴으로 행동 불가!")
        return

    # 방어 태세: 1턴 피해 40% 경감 + 기력 +12 회복
    if action == "guard":
        actor["guardTurns"] = 1
        actor["stm"] = min(actor["maxStm"], actor["stm"] + 12)
        logs.append(f"{actor['name']} [방어] 태세! (피해 -40% · 기력 +12)")
        return

    if not action or action == "attack":
        if actor.get("paralyzeTurns", 0) > 0 and random.random() < 0.30:
            logs.append(f"{actor['name']} 마비로 공격 불가!")
            return
        living = [e for e in enemies if e["hp"] > 0]
        target = next((e for e in living if e["id"] == preferred_target_id), None) or (living[0] if living else None)
        if not target:
            return
        actor["stm"] = min(actor["maxStm"], actor["stm"] + 6)
        raw_pow = actor["magPower"] if actor["magPower"] > actor["physPower"] else actor["physPower"]
        res = resolve_damage(
            raw_power=raw_pow,
            target_def=target["def"],
            target_def_down_pct=target["defDownPct"] if target.get("defDownTurns", 0) > 0 else 0,
            attacker_atk_down_pct=_get_atk_down_pct(actor),
            crit_chance=actor["critChance"],
            crit_damage=actor["critDamage"],
            extra_crit_chance=actor["critChanceBonus"] if actor.get("buffTurns", 0) > 0 else 0,
            extra_crit_damage=actor["critDmgBonus"] if actor.get("buffTurns", 0) > 0 else 0,
            attacker_dmg_buff_pct=actor["damageBuffPct"] if actor.get("buffTurns", 0) > 0 else 0,
        )
        if res["dodged"]:
            logs.append(f"{actor['name']} 기본공격 -> {target['name']} 회피!")
        else:
            apply_damage_with_mitigation(target, res["damage"])
            logs.append(f"{actor['name']} 기본공격 -> {target['name']} {res['damage']}{' 치명타!' if res['isCrit'] else ''} (+6 기력)")
        return

    if action.startswith("skill_"):
        sk_id = action[6:]
        sk = next((s for s in actor.get("skills", []) if s["id"] == sk_id), None)
        if sk and not sk.get("disabled") and actor["stm"] >= sk.get("stmCost", 0) and not actor["cooldowns"].get(sk["id"], 0):
            if sk.get("targetType") == "enemy" and actor.get("paralyzeTurns", 0) > 0 and random.random() < 0.30:
                logs.append(f"{actor['name']} 마비로 공격 불가!")
                return
            _execute_skill(actor, sk, allies, enemies, logs, preferred_target_id)
        else:
            _execute_human_action(actor, "attack", allies, enemies, logs, preferred_target_id)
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
        target_def_down_pct=target["defDownPct"] if target.get("defDownTurns", 0) > 0 else 0,
        attacker_atk_down_pct=_get_atk_down_pct(bot),
        crit_chance=bot["critChance"],
        crit_damage=bot["critDamage"],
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
            target_dodge_pct=target["dodgeBonusPct"] if target.get("buffTurns", 0) > 0 else 0,
            target_def_down_pct=target["defDownPct"] if target.get("defDownTurns", 0) > 0 else 0,
            target_vuln_pct=target["vulnPct"] if target.get("buffTurns", 0) > 0 else 0,
            attacker_atk_down_pct=_get_atk_down_pct(enemy),
            crit_chance=enemy["critChance"],
            crit_damage=enemy["critDamage"],
            multiplier=mult,
        )
        if res["dodged"]:
            logs.append(f"{enemy['name']} {label} -> {target['name']} 회피!")
            return
        mit = apply_damage_with_mitigation(target, res["damage"])
        note = f" (방어/감소 {mit['totalBlocked']})" if mit["totalBlocked"] > 0 else ""
        logs.append(f"{enemy['name']} {label} -> {target['name']} {mit['hpLost']}{' 치명타!' if res['isCrit'] else ''}{note}")

        if skill and skill.get("stunChance") and target["hp"] > 0:
            _try_apply_stun(target, skill["stunChance"], 1, logs)

        # 패링 반격 또는 카운터 반사
        if target.get("parryTurns", 0) > 0 and target.get("reflectPct", 0) > 0 and enemy["hp"] > 0:
            counter_raw = max(1, round(target["physPower"] * (target["reflectPct"] / 100.0)))
            c_res = resolve_damage(raw_power=counter_raw, target_def=enemy["def"], crit_chance=target["critChance"], crit_damage=target["critDamage"])
            if not c_res["dodged"]:
                apply_damage_with_mitigation(enemy, c_res["damage"])
                logs.append(f"{target['name']} [패링 반격] -> {enemy['name']} {c_res['damage']}!")
        elif target.get("reflectTurns", 0) > 0 and target.get("reflectPct", 0) > 0 and mit["hpLost"] > 0 and enemy["hp"] > 0:
            reflected = max(1, round(mit["hpLost"] * (target["reflectPct"] / 100.0)))
            apply_damage_with_mitigation(enemy, reflected)
            logs.append(f"{target['name']} [카운터] -> {enemy['name']} {reflected} 반사!")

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

    # 선공 우선권 (낭인 만월일섬, 기사 방패 돌파)
    priority_ids: set[str] = set()
    for a in allies:
        if a.get("isBot") or not a.get("userId") or a["hp"] <= 0:
            continue
        act = action_by_user.get(a["userId"], "attack")
        if act.startswith("skill_"):
            sk = next((s for s in a.get("skills", []) if s["id"] == act[6:]), None)
            if sk and sk.get("priorityMove") and a.get("freezeTurns", 0) <= 0:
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

    # 턴 종료: 중독 틱 + 버프/디버프 1턴 감소
    for unit in [*allies, *enemies]:
        if unit["hp"] > 0 and unit.get("poisonTurns", 0) > 0:
            pdmg = unit.get("poisonDmg", 5)
            apply_damage_with_mitigation(unit, pdmg)
            logs.append(f"{unit['name']} 중독 피해 -{pdmg}")
            unit["poisonTurns"] -= 1
            if unit["poisonTurns"] == 0:
                unit["poisonDmg"] = 0

        if unit["hp"] > 0 and unit.get("burnTurns", 0) > 0:
            bdmg = max(1, round(unit["maxHp"] * 0.05))
            apply_damage_with_mitigation(unit, bdmg)
            logs.append(f"{unit['name']} 화상 피해 -{bdmg}")
            unit["burnTurns"] -= 1

        for field in ("stunTurns", "freezeTurns", "paralyzeTurns", "atkDownTurns", "defDownTurns"):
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
        if unit.get("guardTurns", 0) > 0:
            unit["guardTurns"] -= 1
        if unit.get("dmgReduceTurns", 0) > 0:
            unit["dmgReduceTurns"] -= 1
            unit["dmgReducePct"] = 0
            unit["storeBlockedPct"] = 0

    session["pendingActions"] = {}
    human_allies = [a for a in allies if not a.get("isBot") and a.get("userId")]

    # 전멸 체크
    if all(a["hp"] <= 0 for a in allies) or (human_allies and all(a["hp"] <= 0 for a in human_allies)):
        for ha in human_allies:
            p = get_player(ha["userId"])
            if not p:
                continue
            d = compute_derived_stats(p)
            p["hp"] = max(1, round(d["maxHp"] * 0.25))
            p["stm"] = max(10, round(d["maxStm"] * 0.5))
            set_player(p)
        _unregister_session(session)
        return {"status": "defeat", "logs": logs}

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
            total_exp += dungeon["clearExpBonus"]
            total_gold += dungeon["clearGoldBonus"]
            if dungeon["rewardItemIds"] and random.random() < 0.7:
                drop_ids.append(random.choice(dungeon["rewardItemIds"]))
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

        reward_targets = session.get("participantIds") or [session["ownerId"]]
        owner_levels_gained = 0
        promoted_to: str | None = None

        for uid in reward_targets:
            tp = get_player(uid)
            if not tp:
                continue
            combatant = next((a for a in allies if a.get("userId") == uid), None)
            tp["gold"] += total_gold
            tp["hp"] = max(1, combatant["hp"] if combatant else tp["hp"])
            tp["stm"] = combatant["stm"] if combatant else tp["stm"]
            tp["inventory"].extend(drop_ids)
            tp["statsRecord"]["monstersDefeated"] += 3 if session["mode"] == "dungeon" else len(enemies)
            if session["mode"] == "dungeon":
                tp["statsRecord"]["dungeonsCleared"] += 1

            if session["mode"] == "solo" and any(e["monsterId"] == "orc_chieftain" for e in enemies):
                tp["statsRecord"]["orcChieftainSolos"] += 1

            prev_class = tp["classId"]
            gained = grant_exp(tp, total_exp)
            set_player(tp)
            if uid == session["ownerId"]:
                owner_levels_gained = gained
                if prev_class != tp["classId"] and tp["classId"] == "mimic":
                    promoted_to = "흉내쟁이"

        _unregister_session(session)
        return {
            "status": "victory",
            "logs": logs,
            "rewards": {
                "exp": total_exp,
                "gold": total_gold,
                "dropNames": [get_equipment_by_id(i)["name"] if get_equipment_by_id(i) else i for i in drop_ids],
                "levelsGained": owner_levels_gained,
                "promotedTo": promoted_to,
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


def step_combat_turn(player: dict[str, Any], session: dict[str, Any], action: str) -> dict[str, Any]:
    if action == "flee":
        return flee_session(session)
    return resolve_combat_round(session, {str(player["userId"]): action})
