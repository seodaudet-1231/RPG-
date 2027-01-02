"""FANTASY — 스탯, 데미지, 경험치 공식."""

from __future__ import annotations

import math
import random
from typing import Any

from .game_data import (
    CLASS_EQUIP_COMPAT,
    CURRENT_LEVEL_CAP,
    DEFENSE_CURVE_CONSTANT,
    ENHANCE_LEVEL_PCT_PER_STEP,
    ENHANCE_SLOT_FLAT_BONUS,
    ENHANCE_TABLE,
    ENGRAVING_LEVEL_STEP,
    EQUIP_SLOTS,
    HIDDEN_CLASS_IDS,
    MAX_ENGRAVING_SLOTS,
    MAX_ENHANCE_LEVEL,
    MIMIC_CLASS,
    PARTY_BOT_NAMES,
    POISON_KING_CLASS,
    PREDATOR_CLASS,
    RARE_CLASS_IDS,
    HIDDEN_UNLOCK_REQ,
    RARE_UNLOCK_REQ,
    START_STAT_POINTS,
    STAT_POINTS_PER_LEVEL,
    STAT_RESET_COST_PER_LEVEL,
    STARTER_CLASS,
    find_advancement_node,
    get_all_classes,
    get_class_meta,
    get_engraving_by_id,
    get_equipment_by_id,
    get_equipment_set_by_id,
    get_material_by_id,
    get_monster_by_id,
    get_recipe_by_id,
    is_hidden_class,
    is_rare_class,
    make_item_ref,
    split_item_ref,
)
from .spirits import ensure_spiritist_fields, get_spirit_skills, snapshot_player_spirits


def get_exp_to_next(level: int) -> int:
    return round(50 + math.pow(level, 1.55) * 32)


def calc_damage_reduction(defense: float) -> float:
    """점진적으로 상승폭이 적어지는 방어력 피해 감소 공식: DEF / (DEF + 100)."""
    safe_def = max(0.0, defense)
    return min(0.95, safe_def / (safe_def + DEFENSE_CURVE_CONSTANT))


def calc_crit_chance(agi: float) -> float:
    return min(75.0, round(5.0 + max(0.0, agi) * 0.65, 1))


def calc_crit_damage(agi: float) -> float:
    return round(150.0 + max(0.0, agi) * 1.1, 1)


def get_active_advancement_nodes(player: dict[str, Any]) -> list[dict[str, Any]]:
    cid = player["classId"]
    if cid == STARTER_CLASS["id"]:
        return []
    nodes: list[dict[str, Any]] = []
    for tier_key, field in (
        ("tier1", "advancementTier1"),
        ("tier2", "advancementTier2"),
        ("tier3", "advancementTier3"),
    ):
        node = find_advancement_node(cid, tier_key, player.get(field))
        if node:
            nodes.append(node)
    return nodes


def get_active_advancement_names(player: dict[str, Any]) -> list[str]:
    cls = get_class_meta(player["classId"])
    nodes = get_active_advancement_nodes(player)
    if not nodes:
        return [cls["name"]]
    return [n["name"] for n in nodes]


def get_display_class_name(player: dict[str, Any]) -> str:
    return get_active_advancement_names(player)[-1]


def get_advancement_stat_bonus(player: dict[str, Any]) -> dict[str, int]:
    bonus = {"physAtk": 0, "magAtk": 0, "vit": 0, "def": 0, "agi": 0, "stm": 0}
    for node in get_active_advancement_nodes(player):
        for k, v in (node.get("statBonus") or {}).items():
            bonus[k] = bonus.get(k, 0) + v
    return bonus


def get_unlocked_skills(player_or_class_id: dict[str, Any] | str, level: int = 1) -> list[dict[str, Any]]:
    """현재 단계 직업(0차/1차/2차/희귀/히든)의 고유 스킬을 반환."""
    if isinstance(player_or_class_id, dict):
        player = player_or_class_id
        cid = player["classId"]
        if cid == "spiritist":
            return get_spirit_skills(player)
        if cid in HIDDEN_CLASS_IDS or cid in RARE_CLASS_IDS:
            return list(get_class_meta(cid)["skills"])[:3]
        nodes = get_active_advancement_nodes(player)
        # 가장 높은 전직 노드(예: 2차)에 전용 3스킬이 있으면 해당 3스킬로 교체
        for node in reversed(nodes):
            if node.get("skills"):
                return list(node["skills"])[:3]
    else:
        cid = player_or_class_id

    cls = get_class_meta(cid)
    return list(cls["skills"])[:3]


def get_engraving_slot_count(level: int) -> int:
    return min(MAX_ENGRAVING_SLOTS, max(0, int(level) // ENGRAVING_LEVEL_STEP))


def get_player_engravings(player: dict[str, Any]) -> list[dict[str, Any]]:
    res = []
    for eid in (player.get("engravings") or []):
        e = get_engraving_by_id(eid)
        if e:
            res.append(e)
    return res


def get_engraving_effects(player: dict[str, Any]) -> dict[str, Any]:
    agg: dict[str, Any] = {
        "maxHpPct": 0.0,
        "maxStmPct": 0.0,
        "defPct": 0.0,
        "physPowerPct": 0.0,
        "magPowerPct": 0.0,
        "agi": 0,
        "critChance": 0.0,
        "critDamage": 0.0,
        "burnProcChance": 0.0,
        "freezeProcChance": 0.0,
        "paralyzeProcChance": 0.0,
        "poisonProcChance": 0.0,
        "guardReflectPct": 0,
        "guardStmBonus": 0,
        "basicAtkBonusPct": 0.0,
        "basicAtkStmBonus": 0,
        "healBonusPct": 0.0,
        "lifestealBonusPct": 0.0,
        "ignoreDefBonusPct": 0.0,
        "regenPct": 0.0,
        "firstTurnPriority": False,
        "undying": False,
        "executeBonusPct": 0.0,
        "firstTurnDmgPct": 0.0,
        "stmCostReducePct": 0.0,
        "startShieldPct": 0.0,
        "turnStmRegen": 0,
        "lowHpDmgPct": 0.0,
    }
    for e in get_player_engravings(player):
        for k, v in (e.get("effects") or {}).items():
            if isinstance(v, bool):
                agg[k] = agg.get(k, False) or v
            else:
                agg[k] = agg.get(k, 0) + v
    return agg


def get_active_set_bonuses(player: dict[str, Any]) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    equipped = player.get("equipped") or {}
    for slot in EQUIP_SLOTS:
        item = get_equipment_by_id(equipped.get(slot))
        if item and item.get("setId"):
            sid = item["setId"]
            counts[sid] = counts.get(sid, 0) + 1

    active: list[dict[str, Any]] = []
    for sid, cnt in counts.items():
        sdef = get_equipment_set_by_id(sid)
        if not sdef:
            continue
        reached = [t for t in sorted((sdef.get("thresholds") or {}).keys()) if cnt >= t]
        if reached:
            tier = reached[-1]
            active.append({
                "id": sid,
                "name": sdef["name"],
                "count": cnt,
                "tier": tier,
                "bonuses": dict(sdef["thresholds"][tier]),
            })
    return active


def format_bonus_dict(b: dict[str, Any]) -> str:
    labels = (
        ("physAtk", "물공", "+d", ""),
        ("magAtk", "마공", "+d", ""),
        ("vit", "체력스탯", "+d", ""),
        ("def", "방어", "+d", ""),
        ("agi", "민첩", "+d", ""),
        ("stm", "기력스탯", "+d", ""),
        ("flatHp", "체력", "+d", ""),
        ("flatStm", "기력", "+d", ""),
        ("flatPhysPower", "물리피해", "+d", ""),
        ("flatMagPower", "마법피해", "+d", ""),
        ("maxHpPct", "최대 체력", "+g", "%"),
        ("maxStmPct", "최대 기력", "+g", "%"),
        ("defPct", "방어력", "+g", "%"),
        ("physPowerPct", "물리 공격력", "+g", "%"),
        ("magPowerPct", "마법 공격력", "+g", "%"),
        ("critChance", "치확", "+g", "%"),
        ("critDamage", "치피", "+g", "%"),
    )
    parts = []
    for k, label, fmt, unit in labels:
        val = b.get(k)
        if val:
            num_str = f"{int(val):+d}" if fmt == "+d" else f"{val:g}"
            if fmt == "+g" and val > 0:
                num_str = f"+{num_str}"
            parts.append(f"{label} {num_str}{unit}")
    return " · ".join(parts) or "-"


def compute_derived_stats(player: dict[str, Any]) -> dict[str, Any]:
    adv_bonus = get_advancement_stat_bonus(player)
    base = player["baseStats"]

    total: dict[str, int] = {
        "physAtk": max(1, base["physAtk"] + adv_bonus["physAtk"]),
        "magAtk": max(1, base["magAtk"] + adv_bonus["magAtk"]),
        "vit": max(1, base["vit"] + adv_bonus["vit"]),
        "def": max(1, base["def"] + adv_bonus["def"]),
        "agi": max(1, base["agi"] + adv_bonus["agi"]),
        "stm": max(1, base["stm"] + adv_bonus["stm"]),
    }

    flat_hp = 0
    flat_stm = 0
    flat_phys = 0
    flat_mag = 0
    hp_pct = 0.0
    stm_pct = 0.0
    def_pct = 0.0
    phys_pct = 0.0
    mag_pct = 0.0
    bonus_cc = 0.0
    bonus_cd = 0.0

    equipped = player.get("equipped") or {}
    for slot in EQUIP_SLOTS:
        item_ref = equipped.get(slot)
        item = get_equipment_by_id(item_ref)
        if not item:
            continue
        b = item.get("bonuses") or {}
        _, enh_lv = split_item_ref(item_ref)
        scale = 1.0 + (enh_lv * ENHANCE_LEVEL_PCT_PER_STEP) / 100.0
        total["physAtk"] += round(b.get("physAtk", 0) * scale)
        total["magAtk"] += round(b.get("magAtk", 0) * scale)
        flat_phys += round(b.get("flatPhysPower", 0) * scale)
        flat_mag += round(b.get("flatMagPower", 0) * scale)
        total["vit"] += round(b.get("vit", 0) * scale)
        total["def"] += round(b.get("def", 0) * scale)
        total["agi"] += round(b.get("agi", 0) * scale)
        total["stm"] += round(b.get("stm", 0) * scale)
        flat_hp += round(b.get("flatHp", 0) * scale)
        flat_stm += round(b.get("flatStm", 0) * scale)
        if enh_lv > 0:
            fb = ENHANCE_SLOT_FLAT_BONUS.get(slot) or {}
            total["physAtk"] += fb.get("physAtk", 0) * enh_lv
            total["magAtk"] += fb.get("magAtk", 0) * enh_lv
            total["vit"] += fb.get("vit", 0) * enh_lv
            total["def"] += fb.get("def", 0) * enh_lv
            total["agi"] += fb.get("agi", 0) * enh_lv
            total["stm"] += fb.get("stm", 0) * enh_lv
            flat_hp += fb.get("flatHp", 0) * enh_lv
            flat_stm += fb.get("flatStm", 0) * enh_lv
            flat_phys += fb.get("flatPhysPower", 0) * enh_lv
            flat_mag += fb.get("flatMagPower", 0) * enh_lv

    active_sets = get_active_set_bonuses(player)
    for st in active_sets:
        b = st["bonuses"]
        total["physAtk"] += b.get("physAtk", 0)
        total["magAtk"] += b.get("magAtk", 0)
        total["vit"] += b.get("vit", 0)
        total["def"] += b.get("def", 0)
        total["agi"] += b.get("agi", 0)
        total["stm"] += b.get("stm", 0)
        flat_hp += b.get("flatHp", 0)
        flat_stm += b.get("flatStm", 0)
        flat_phys += b.get("flatPhysPower", 0)
        flat_mag += b.get("flatMagPower", 0)
        hp_pct += float(b.get("maxHpPct", 0.0))
        stm_pct += float(b.get("maxStmPct", 0.0))
        def_pct += float(b.get("defPct", 0.0))
        phys_pct += float(b.get("physPowerPct", 0.0))
        mag_pct += float(b.get("magPowerPct", 0.0))
        bonus_cc += float(b.get("critChance", 0.0))
        bonus_cd += float(b.get("critDamage", 0.0))

    eng = get_engraving_effects(player)
    total["agi"] += int(eng["agi"])
    hp_pct += float(eng["maxHpPct"])
    stm_pct += float(eng["maxStmPct"])
    def_pct += float(eng["defPct"])
    phys_pct += float(eng["physPowerPct"])
    mag_pct += float(eng["magPowerPct"])
    bonus_cc += float(eng["critChance"])
    bonus_cd += float(eng["critDamage"])

    # 희귀 · 히든 직업 패시브 스탯 보정
    cid = player.get("classId")
    if cid == "undead":
        hp_pct += 15.0
        phys_pct += 12.0
        mag_pct += 12.0
    elif cid == "shaman":
        hp_pct -= 10.0
        mag_pct += 35.0
    elif cid == "predator":
        p_stacks = max(0, int((player.get("statsRecord") or {}).get("predatorStacks", 0)))
        if p_stacks > 0:
            hp_pct += p_stacks * 0.1
            phys_pct += p_stacks * 0.1
    elif cid == "brawler":
        if all(not equipped.get(s) for s in EQUIP_SLOTS):
            b_stacks = min(150, max(0, int((player.get("statsRecord") or {}).get("brawlerStacks", 0))))
            lv = max(1, int(player["level"]))
            phys_pct += 30.0 + b_stacks * 0.2
            hp_pct += 45.0 + b_stacks * 0.15
            bonus_cc += 8.0
            total["def"] += lv * 3 + round(b_stacks * 0.5)
            flat_phys += lv
    elif cid == "pirate":
        phys_pct += 15.0
        hp_pct += 15.0
    elif cid == "spiritist":
        mag_pct += 12.0
        stm_pct += 15.0

    # 대마도사 / 고행자 등 유리몸·약체 전직 페널티 안전 하한선
    is_golem = cid == "golem"
    vit_mult = 1.5 if is_golem else 1.0
    def_mult = 1.5 if is_golem else 1.0
    eff_vit = total["vit"] + total["stm"] if is_golem else total["vit"]
    eff_flat_hp = flat_hp + (flat_stm * 2 if is_golem else 0)
    eff_def = max(0, round(total["def"] * def_mult * (1.0 + def_pct / 100.0)))
    max_hp = max(35, round((80 + eff_vit * 14 * vit_mult + player["level"] * 10 + eff_flat_hp) * (1.0 + hp_pct / 100.0)))
    max_stm = 0 if is_golem else max(25, round((40 + total["stm"] * 6 + player["level"] * 3 + flat_stm) * (1.0 + stm_pct / 100.0)))
    phys_power = 0 if is_golem else max(1, round((total["physAtk"] * 2 + player["level"] * 2 + flat_phys) * (1.0 + phys_pct / 100.0)))
    mag_power = 0 if is_golem else max(1, round((total["magAtk"] * 2 + player["level"] * 2 + flat_mag) * (1.0 + mag_pct / 100.0)))
    dr = calc_damage_reduction(eff_def)

    return {
        "totalStats": total,
        "maxHp": max_hp,
        "maxStm": max_stm,
        "physPower": phys_power,
        "magPower": mag_power,
        "defense": eff_def,
        "damageReductionPct": round(dr * 100, 1),
        "initiative": round(total["agi"] + player["level"] * 0.5, 1),
        "critChance": min(95.0, round(calc_crit_chance(total["agi"]) + bonus_cc, 1)),
        "critDamage": round(calc_crit_damage(total["agi"]) + bonus_cd, 1),
        "activeSets": active_sets,
        "engravingEffects": eng,
    }


def create_new_player(user_id: str, display_name: str, slot_index: int = 0) -> dict[str, Any]:
    """시작 캐릭터: 0차 기본 직업 [모험가], Lv.1, 3스탯."""
    player: dict[str, Any] = {
        "userId": str(user_id),
        "slotIndex": slot_index,
        "name": display_name,
        "classId": STARTER_CLASS["id"],
        "level": 1,
        "exp": 0,
        "expToNext": get_exp_to_next(1),
        "gold": 120,
        "baseStats": dict(STARTER_CLASS["baseStats"]),
        "statPoints": START_STAT_POINTS,
        "equipped": {
            "weapon": STARTER_CLASS["starterEquipmentIds"]["weapon"],
            "helmet": None,
            "armor": STARTER_CLASS["starterEquipmentIds"]["armor"],
            "greaves": None,
            "boots": None,
        },
        "inventory": ["r_slime_charm"],
        "lockedItems": [],
        "consumables": {
            "pot_hp_small": 3,
            "pot_stm_small": 2,
            "pot_hp_mid": 0,
        },
        "materials": {},
        "engravings": [],
        "spirits": [],
        "spiritMaxSlots": 0,
        "advancementTier1": None,
        "advancementTier2": None,
        "advancementTier3": None,
        "dailyClaimedAt": 0,
        "statsRecord": {
            "monstersDefeated": 0,
            "dungeonsCleared": 0,
            "orcChieftainSolos": 0,
            "pvpWins": 0,
            "pvpLosses": 0,
            "hunterPoisonCount": 0,
            "berserkerKills": 0,
            "berserkerPvpWinStreak": 0,
            "predatorStacks": 0,
            "brawlerStacks": 0,
            "brawlerUnarmedKills": 0,
            "knightGolemKills": 0,
            "adventurerDeaths": 0,
        },
    }
    d = compute_derived_stats(player)
    player["hp"] = d["maxHp"]
    player["stm"] = d["maxStm"]
    return player


def _base_combatant_status() -> dict[str, Any]:
    return {
        "shield": 0,
        "tauntTurns": 0,
        "stunTurns": 0,
        "buffTurns": 0,
        "dodgeBonusPct": 0,
        "critChanceBonus": 0,
        "critDmgBonus": 0,
        "damageBuffPct": 0,
        "vulnPct": 0,
        "reflectTurns": 0,
        "reflectPct": 0,
        "parryTurns": 0,
        "parryReducePct": 0,
        "dmgTakenThisTurn": 0,
        "guardTurns": 0,
        "dmgReduceTurns": 0,
        "dmgReducePct": 0,
        "storeBlockedPct": 0,
        "storedOffenseDamage": 0,
        "atkDownTurns": 0,
        "atkDownPct": 0,
        "defDownTurns": 0,
        "defDownPct": 0,
        "poisonTurns": 0,
        "poisonDmg": 0,
        "poisonPct": 0.0,
        "poisonStacks": 0,
        "burnTurns": 0,
        "bleedTurns": 0,
        "freezeTurns": 0,
        "paralyzeTurns": 0,
        "tornSoulTurns": 0,
        "nextAtkModPct": 0,
        "goldBonusPct": 0.0,
        "critImmune": False,
        "statusImmune": False,
        "activeSpirit": None,
        "spiritTurns": 0,
        "cooldowns": {},
    }


def player_to_combatant(player: dict[str, Any], *, full_restore: bool = False) -> dict[str, Any]:
    d = compute_derived_stats(player)
    cls_name = get_display_class_name(player)
    eng = d["engravingEffects"]
    cid = player["classId"]
    heal_bonus = float(eng["healBonusPct"]) + (40.0 if cid == "saint" else 0.0)
    shield_bonus = 40.0 if cid == "saint" else 0.0
    stm_cost_reduce = float(eng["stmCostReducePct"])
    lifesteal_bonus = float(eng["lifestealBonusPct"]) + (12.0 if cid == "undead" else 0.0)
    undying = bool(eng["undying"]) or (cid == "undead")
    ignore_def_bonus = float(eng["ignoreDefBonusPct"]) + (10.0 if cid == "pirate" else 0.0)
    regen_pct = (
        float(eng["regenPct"])
        + (6.0 if cid == "saint" else 0.0)
        + (4.0 if cid == "pirate" else 0.0)
        + (7.5 if cid == "golem" else 0.0)
    )
    status_proc_bonus = 0.25 if cid == "shaman" else 0.15 if cid == "spiritist" else 0.0
    unarmed = all(not (player.get("equipped") or {}).get(s) for s in EQUIP_SLOTS)
    unit = {
        "id": f"user_{player['userId']}",
        "userId": str(player["userId"]),
        "name": f"{player['name']} ({cls_name})",
        "isPlayer": True,
        "isBot": False,
        "classId": cid,
        "advancementTier2": player.get("advancementTier2"),
        "gold": int(player.get("gold", 0)),
        "maxHp": d["maxHp"],
        "hp": d["maxHp"] if full_restore else min(d["maxHp"], max(1, int(player.get("hp", d["maxHp"])))),
        "maxStm": d["maxStm"],
        "stm": d["maxStm"] if full_restore else min(d["maxStm"], max(0, int(player.get("stm", d["maxStm"])))),
        "physPower": d["physPower"],
        "magPower": d["magPower"],
        "def": d["defense"],
        "agi": d["totalStats"]["agi"],
        "critChance": d["critChance"],
        "critDamage": d["critDamage"],
        "skills": get_unlocked_skills(player),
        "engravings": list(player.get("engravings") or []),
        "burnProcChance": float(eng["burnProcChance"]),
        "freezeProcChance": float(eng["freezeProcChance"]),
        "paralyzeProcChance": float(eng["paralyzeProcChance"]),
        "poisonProcChance": float(eng["poisonProcChance"]),
        "statusProcBonus": status_proc_bonus,
        "guardReflectPct": int(eng["guardReflectPct"]),
        "guardStmBonus": int(eng["guardStmBonus"]),
        "basicAtkBonusPct": float(eng["basicAtkBonusPct"]),
        "basicAtkStmBonus": int(eng["basicAtkStmBonus"]),
        "healBonusPct": heal_bonus,
        "shieldBonusPct": shield_bonus,
        "lifestealBonusPct": lifesteal_bonus,
        "ignoreDefBonusPct": ignore_def_bonus,
        "regenPct": regen_pct,
        "firstTurnPriority": bool(eng["firstTurnPriority"]),
        "alwaysPriority": bool(cid == "brawler" and unarmed),
        "passiveDmgReducePct": 15.0 if (cid == "brawler" and unarmed) else 0.0,
        "undying": undying,
        "undyingUsed": False,
        "executeBonusPct": float(eng["executeBonusPct"]),
        "firstTurnDmgPct": float(eng["firstTurnDmgPct"]),
        "stmCostReducePct": stm_cost_reduce,
        "startShieldPct": float(eng["startShieldPct"]),
        "turnStmRegen": int(eng["turnStmRegen"]) + (4 if cid == "spiritist" else 0),
        "lowHpDmgPct": float(eng["lowHpDmgPct"]),
        "combatTurn": 1,
        "seepingPoison": cid == "poison_king",
        "predatorStacks": max(0, int((player.get("statsRecord") or {}).get("predatorStacks", 0))),
        "brawlerStacks": min(150, max(0, int((player.get("statsRecord") or {}).get("brawlerStacks", 0)))),
        "unarmed": unarmed,
        "spiritMaxSlots": int(player.get("spiritMaxSlots", 0) or 0) if cid == "spiritist" else 0,
        "spirits": snapshot_player_spirits(player) if cid == "spiritist" else [],
    }
    unit.update(_base_combatant_status())
    unit["goldBonusPct"] = 30.0 if cid == "pirate" else 0.0
    unit["critImmune"] = cid == "golem"
    unit["statusImmune"] = cid == "golem"
    unit["baseDodgePct"] = 0.0
    if unit["startShieldPct"] > 0:
        unit["shield"] = max(1, round(d["maxHp"] * (unit["startShieldPct"] / 100.0)))
    return unit


def create_ai_ally_combatant(class_id: str, target_level: int) -> dict[str, Any]:
    cls = get_class_meta(class_id)
    lv = max(1, target_level)
    prim = cls.get("primaryStats") or []
    base = cls["baseStats"]
    stats = {
        "physAtk": base["physAtk"] + round((lv - 1) * (1.8 if "physAtk" in prim else 0.6)),
        "magAtk": base["magAtk"] + round((lv - 1) * (1.8 if "magAtk" in prim else 0.5)),
        "vit": base["vit"] + round((lv - 1) * (1.9 if "vit" in prim else 0.9)),
        "def": base["def"] + round((lv - 1) * (3.0 if "def" in prim else 1.1)),
        "agi": base["agi"] + round((lv - 1) * (1.8 if "agi" in prim else 0.8)),
        "stm": base["stm"] + round((lv - 1) * (1.8 if "stm" in prim else 0.7)),
    }
    max_hp = round(80 + stats["vit"] * 14 + lv * 10)
    max_stm = round(40 + stats["stm"] * 6 + lv * 3)
    unit = {
        "id": f"ai_{class_id}_{random.randint(1000, 9999)}",
        "name": PARTY_BOT_NAMES.get(class_id, cls["name"]),
        "isPlayer": True,
        "isBot": True,
        "classId": class_id,
        "maxHp": max_hp,
        "hp": max_hp,
        "maxStm": max_stm,
        "stm": max_stm,
        "physPower": round(stats["physAtk"] * 2 + lv * 3.0),
        "magPower": round(stats["magAtk"] * 2 + lv * 3.0),
        "def": stats["def"],
        "agi": stats["agi"],
        "critChance": calc_crit_chance(stats["agi"]),
        "critDamage": calc_crit_damage(stats["agi"]),
        "skills": get_unlocked_skills(class_id, lv + 1),
    }
    unit.update(_base_combatant_status())
    return unit


def monster_to_combatant(monster_id: str, idx: int = 0) -> dict[str, Any]:
    m = get_monster_by_id(monster_id)
    assert m is not None, f"Unknown monster: {monster_id}"
    unit = {
        "id": f"mob_{monster_id}_{idx}",
        "name": f"{m['name']} #{idx + 1}" if idx > 0 else m["name"],
        "isPlayer": False,
        "isBot": False,
        "monsterId": m["id"],
        "maxHp": m["hp"],
        "hp": m["hp"],
        "maxStm": 100,
        "stm": 100,
        "physPower": m["physPower"],
        "magPower": m["magPower"],
        "def": m["def"],
        "agi": m["agi"],
        "critChance": calc_crit_chance(m["agi"] * 0.5),
        "critDamage": 145.0,
    }
    unit.update(_base_combatant_status())
    return unit


def resolve_turn_order(allies: list[dict[str, Any]], enemies: list[dict[str, Any]], priority_ids: set[str] | None = None) -> list[str]:
    p_ids = priority_ids or set()
    units = [u for u in [*allies, *enemies] if u["hp"] > 0]
    units.sort(
        key=lambda u: (
            1 if (u.get("freezeTurns", 0) > 0 or u.get("tornSoulTurns", 0) > 0 or u.get("bleedTurns", 0) > 0) else 0,
            0 if (u["id"] in p_ids and u.get("freezeTurns", 0) <= 0 and u.get("tornSoulTurns", 0) <= 0 and u.get("bleedTurns", 0) <= 0) else 1,
            -u["agi"],
            0 if u["isPlayer"] else 1,
            u["id"],
        )
    )
    return [u["id"] for u in units]


def resolve_damage(
    *,
    raw_power: float,
    target_def: float,
    target_dodge_pct: float = 0,
    target_def_down_pct: float = 0,
    target_vuln_pct: float = 0,
    ignore_def_pct: float = 0,
    attacker_atk_down_pct: float = 0,
    crit_chance: float = 5,
    crit_damage: float = 150,
    extra_crit_chance: float = 0,
    extra_crit_damage: float = 0,
    crit_extra_bonus_pct: float = 0,
    attacker_dmg_buff_pct: float = 0,
    multiplier: float = 1.0,
    force_crit: bool = False,
    target_crit_immune: bool = False,
) -> dict[str, Any]:
    if target_dodge_pct > 0 and random.random() * 100 < target_dodge_pct:
        return {"dodged": True, "damage": 0, "isCrit": False, "reductionPct": 0.0}

    eff_def = max(0.0, target_def * (1.0 - target_def_down_pct / 100.0) * (1.0 - ignore_def_pct / 100.0))
    reduction = calc_damage_reduction(eff_def)
    variance = 0.92 + random.random() * 0.16

    is_crit = False if target_crit_immune else (True if force_crit else (random.random() * 100 < min(95.0, crit_chance + extra_crit_chance)))

    atk_factor = max(0.25, 1.0 - attacker_atk_down_pct / 100.0)
    vuln_factor = 1.0 + target_vuln_pct / 100.0
    total_mult = (
        (multiplier + (crit_extra_bonus_pct / 100.0 if (is_crit and crit_extra_bonus_pct) else 0.0))
        * (1.0 + attacker_dmg_buff_pct / 100.0)
        * atk_factor
        * vuln_factor
    )
    crit_mult = (crit_damage + extra_crit_damage) / 100.0 if is_crit else 1.0

    dmg = max(1, round(raw_power * total_mult * (1.0 - reduction) * crit_mult * variance))
    return {
        "dodged": False,
        "damage": dmg,
        "isCrit": is_crit,
        "reductionPct": round(reduction * 100, 1),
    }


def apply_damage_with_mitigation(target: dict[str, Any], incoming_damage: int) -> dict[str, int]:
    """패링/피해감소/보호막을 적용하고 실제 피해 및 막은 피해를 반환."""
    remaining = max(0, int(incoming_damage))
    reduced_by_skill = 0

    # 방어 태세 (40% 경감) / 패링 / 피해감소 / 빙하 정령 (15%)
    best_reduce = int(target.get("passiveDmgReducePct", 0))
    if target.get("activeSpirit") == "ice" and target.get("spiritTurns", 0) > 0:
        best_reduce = max(best_reduce, 15)
    if target.get("guardTurns", 0) > 0:
        best_reduce = max(best_reduce, 40)
    if target.get("dmgReduceTurns", 0) > 0:
        best_reduce = max(best_reduce, int(target.get("dmgReducePct", 0)))
    if target.get("parryTurns", 0) > 0:
        best_reduce = max(best_reduce, int(target.get("parryReducePct", 0)))
    if best_reduce > 0:
        after_reduce = max(0, round(remaining * (1.0 - best_reduce / 100.0)))
        reduced_by_skill = remaining - after_reduce
        remaining = after_reduce

    absorbed = 0
    if target.get("shield", 0) > 0 and remaining > 0:
        absorbed = min(int(target["shield"]), remaining)
        target["shield"] -= absorbed
        remaining -= absorbed

    prev_hp = target["hp"]
    target["hp"] = max(0, prev_hp - remaining)
    triggered_undying = False
    if target["hp"] == 0 and prev_hp > 0 and target.get("undying") and not target.get("undyingUsed"):
        target["hp"] = 1
        target["undyingUsed"] = True
        triggered_undying = True
    hp_lost = prev_hp - target["hp"]
    total_blocked = reduced_by_skill + absorbed

    target["dmgTakenThisTurn"] = target.get("dmgTakenThisTurn", 0) + hp_lost

    if target.get("storeBlockedPct", 0) > 0 and total_blocked > 0:
        stored = round(total_blocked * (float(target["storeBlockedPct"]) / 100.0))
        target["storedOffenseDamage"] = int(target.get("storedOffenseDamage", 0)) + stored

    return {
        "hpLost": hp_lost,
        "absorbedByShield": absorbed,
        "reducedBySkill": reduced_by_skill,
        "totalBlocked": total_blocked,
        "triggeredUndying": triggered_undying,
    }


def can_equip_item(player: dict[str, Any], item: dict[str, Any]) -> bool:
    allowed = item.get("allowedClasses")
    if not allowed:
        return True
    cid = player.get("classId", "")
    if cid in allowed:
        return True
    compat = CLASS_EQUIP_COMPAT.get(cid, ())
    return any(c in allowed for c in compat)


def _promote_player_record_hidden(player: dict[str, Any], new_meta: dict[str, Any]) -> None:
    prev_cid = player.get("classId")
    old_meta = get_class_meta(prev_cid)
    old_base = old_meta["baseStats"]
    new_base = new_meta["baseStats"]
    invested = {k: max(0, int((player.get("baseStats") or {}).get(k, 0)) - int(old_base.get(k, 0))) for k in new_base}
    player["classId"] = new_meta["id"]
    player["advancementTier1"] = None
    player["advancementTier2"] = None
    player["advancementTier3"] = None
    if new_meta["id"] == "golem":
        refund = invested.get("physAtk", 0) + invested.get("magAtk", 0)
        if refund > 0:
            player["statPoints"] = int(player.get("statPoints", 0)) + refund
        invested["physAtk"] = 0
        invested["magAtk"] = 0
        invested["vit"] = invested.get("vit", 0) + invested.get("stm", 0)
        invested["stm"] = 0
    player["baseStats"] = {k: int(new_base[k]) + invested[k] for k in new_base}
    if new_meta["id"] == "spiritist" and prev_cid != "spiritist":
        ensure_spiritist_fields(player, force_reroll_slots=True)


def admin_set_player_class(player: dict[str, Any], class_id: str) -> tuple[bool, str, str]:
    """관리자용 강제 직업 변경 (기본·1차·2차·희귀·히든 전체 허용)."""
    key = (class_id or "").strip()
    old_name = get_display_class_name(player)
    all_classes = get_all_classes()
    valid_map = {c["id"]: c for c in all_classes}

    # 1) 기본·1차·희귀·히든 직업 ID 매칭
    new_meta = valid_map.get(key)
    if new_meta:
        _promote_player_record_hidden(player, new_meta)
        d = compute_derived_stats(player)
        player["hp"] = d["maxHp"]
        player["stm"] = d["maxStm"]
        return True, old_name, new_meta["name"]

    # 2) 2차 전직 노드 ID 매칭
    for parent in all_classes:
        tier2_nodes = (parent.get("advancements") or {}).get("tier2") or []
        for node in tier2_nodes:
            if node.get("id") == key:
                _promote_player_record_hidden(player, parent)
                player["advancementTier2"] = node["id"]
                d = compute_derived_stats(player)
                player["hp"] = d["maxHp"]
                player["stm"] = d["maxStm"]
                return True, old_name, f"{node['name']} ({parent['name']} 2차)"

    # 3) 이름으로 직접 입력한 경우 보조 매칭
    for c in all_classes:
        if c.get("name") == key:
            _promote_player_record_hidden(player, c)
            d = compute_derived_stats(player)
            player["hp"] = d["maxHp"]
            player["stm"] = d["maxStm"]
            return True, old_name, c["name"]
    for parent in all_classes:
        tier2_nodes = (parent.get("advancements") or {}).get("tier2") or []
        for node in tier2_nodes:
            if node.get("name") == key:
                _promote_player_record_hidden(player, parent)
                player["advancementTier2"] = node["id"]
                d = compute_derived_stats(player)
                player["hp"] = d["maxHp"]
                player["stm"] = d["maxStm"]
                return True, old_name, f"{node['name']} ({parent['name']} 2차)"

    return False, "", "존재하지 않는 직업 ID입니다."


def _can_promote_to_hidden(player: dict[str, Any]) -> bool:
    """계정당 히든 직업은 1개만 보유할 수 있다."""
    if player.get("classId") in HIDDEN_CLASS_IDS:
        return False
    uid = player.get("userId")
    if not uid:
        return True
    from .storage import account_has_hidden_class
    slot_idx = int(player.get("slotIndex", 0))
    return not account_has_hidden_class(uid, exclude_slot=slot_idx)


def ensure_rare_promotions(player: dict[str, Any]) -> str | None:
    """모험가(0차) 특수 행동 조건을 달성했으면 히든 직업 [망자]로 자동 각성하고 직업명을 반환한다."""
    if player.get("classId") != STARTER_CLASS["id"]:
        return None
    if not _can_promote_to_hidden(player):
        return None
    rec = player.get("statsRecord") or {}
    if int(rec.get("adventurerDeaths", 0)) < RARE_UNLOCK_REQ["undead_deaths"]:
        return None
    new_meta = get_class_meta("undead")
    _promote_player_record_hidden(player, new_meta)
    d = compute_derived_stats(player)
    player["hp"] = d["maxHp"]
    player["stm"] = d["maxStm"]
    return new_meta["name"]


def ensure_mimic_promotion(player: dict[str, Any]) -> bool:
    """무직(모험가) Lv.30 도달 시 히든 직업 [흉내쟁이]로 승급한다."""
    if player.get("classId") == STARTER_CLASS["id"] and int(player.get("level", 1)) >= 30:
        if not _can_promote_to_hidden(player):
            return False
        _promote_player_record_hidden(player, MIMIC_CLASS)
        return True
    return False


def ensure_hidden_promotions(player: dict[str, Any]) -> bool:
    """누적 조건이 이미 충족된 히든/희귀 전직을 즉시 반영한다."""
    if not _can_promote_to_hidden(player):
        return False
    if ensure_mimic_promotion(player):
        return True
    if ensure_rare_promotions(player):
        return True
    rec = player.get("statsRecord") or {}
    if (
        player.get("classId") == "archer"
        and player.get("advancementTier2") == "arc_t2_hunter"
        and int(rec.get("hunterPoisonCount", 0)) >= 100
    ):
        _promote_player_record_hidden(player, POISON_KING_CLASS)
        return True
    if (
        player.get("classId") == "warrior"
        and player.get("advancementTier2") == "war_t2_berserker"
        and int(rec.get("berserkerPvpWinStreak", 0)) >= HIDDEN_UNLOCK_REQ["predator_pvp_streak"]
    ):
        _promote_player_record_hidden(player, PREDATOR_CLASS)
        return True
    if (
        player.get("classId") == "warrior"
        and player.get("advancementTier2") == "war_t2_knight"
        and int(rec.get("knightGolemKills", 0)) >= HIDDEN_UNLOCK_REQ["golem_knight_kills"]
    ):
        _promote_player_record_hidden(player, get_class_meta("golem"))
        return True
    return False


def grant_exp(player: dict[str, Any], gained_exp: int) -> int:
    if player["level"] >= CURRENT_LEVEL_CAP:
        player["exp"] = 0
        player["expToNext"] = get_exp_to_next(player["level"])
        if ensure_mimic_promotion(player):
            d = compute_derived_stats(player)
            player["hp"] = d["maxHp"]
            player["stm"] = d["maxStm"]
        return 0
    player["exp"] += gained_exp
    levels_gained = 0
    while player["exp"] >= player["expToNext"] and player["level"] < CURRENT_LEVEL_CAP:
        player["exp"] -= player["expToNext"]
        player["level"] += 1
        player["statPoints"] += STAT_POINTS_PER_LEVEL
        player["expToNext"] = get_exp_to_next(player["level"])
        levels_gained += 1
    if player["level"] >= CURRENT_LEVEL_CAP:
        player["exp"] = 0
    promoted = ensure_mimic_promotion(player)
    if levels_gained > 0 or promoted:
        d = compute_derived_stats(player)
        player["hp"] = d["maxHp"]
        player["stm"] = d["maxStm"]
    return levels_gained


def get_stat_reset_cost(player: dict[str, Any]) -> int:
    return max(1, int(player["level"])) * STAT_RESET_COST_PER_LEVEL


def reset_player_stats(player: dict[str, Any]) -> str | None:
    """직업은 유지한 채 투자 스탯만 초기화 (비용: 레벨 x 500 골드)."""
    cls = get_class_meta(player["classId"])
    default_base = dict(cls["baseStats"])
    expected_points = (int(player["level"]) - 1) * STAT_POINTS_PER_LEVEL + START_STAT_POINTS
    cur_base = player.get("baseStats") or {}
    if all(cur_base.get(k) == v for k, v in default_base.items()) and int(player.get("statPoints", 0)) == expected_points:
        return "초기화할 투자 스탯이 없습니다."
    cost = get_stat_reset_cost(player)
    if int(player.get("gold", 0)) < cost:
        return f"골드가 부족합니다. (필요: {cost:,} G / 보유: {int(player.get('gold', 0)):,} G)"
    player["gold"] = int(player["gold"]) - cost
    player["baseStats"] = default_base
    player["statPoints"] = expected_points
    d = compute_derived_stats(player)
    player["hp"] = min(d["maxHp"], max(1, int(player.get("hp", d["maxHp"]))))
    player["stm"] = min(d["maxStm"], max(0, int(player.get("stm", d["maxStm"]))))
    return None


def bar(current: int, maximum: int, length: int = 10) -> str:
    ratio = max(0.0, min(1.0, current / maximum)) if maximum > 0 else 0.0
    filled = round(ratio * length)
    return "█" * filled + "░" * (length - filled)


def format_equip_bonuses(item: dict[str, Any] | None, enh_level: int = 0) -> str:
    if not item or not item.get("bonuses"):
        return "-"
    b = item["bonuses"]
    scale = 1.0 + (enh_level * ENHANCE_LEVEL_PCT_PER_STEP) / 100.0
    fb = (ENHANCE_SLOT_FLAT_BONUS.get(item.get("slot", "")) or {}) if enh_level > 0 else {}
    parts = []
    for k, label in (
        ("physAtk", "물공"),
        ("magAtk", "마공"),
        ("vit", "체력"),
        ("def", "방어"),
        ("agi", "민첩"),
        ("stm", "기력"),
        ("flatPhysPower", "물리피해"),
        ("flatMagPower", "마법피해"),
    ):
        base_val = b.get(k, 0)
        flat_val = fb.get(k, 0) * enh_level if enh_level > 0 else 0
        val = (round(base_val * scale) if base_val else 0) + flat_val
        if val:
            parts.append(f"{label} {val:+d}")
    return " · ".join(parts) or "-"


def get_slot_enhance_level(player: dict[str, Any], slot: str) -> int:
    item_ref = (player.get("equipped") or {}).get(slot)
    if not item_ref:
        return 0
    _, lv = split_item_ref(item_ref)
    return lv


def get_enhance_flat_label(slot: str, level: int) -> str:
    if level <= 0:
        return "-"
    fb = ENHANCE_SLOT_FLAT_BONUS.get(slot) or {}
    scaled = {k: v * level for k, v in fb.items()}
    return format_bonus_dict(scaled)


def format_material_cost(cost: dict[str, int]) -> str:
    parts = []
    for mid, qty in cost.items():
        m = get_material_by_id(mid)
        parts.append(f"{m['name'] if m else mid} {qty}개")
    return " · ".join(parts) or "-"


def can_afford_materials(player: dict[str, Any], cost: dict[str, int]) -> bool:
    mats = player.get("materials") or {}
    return all(int(mats.get(mid, 0)) >= int(qty) for mid, qty in cost.items())


def craft_recipe(player: dict[str, Any], recipe_id: str) -> tuple[bool, str]:
    recipe = get_recipe_by_id(recipe_id)
    if not recipe:
        return False, "존재하지 않는 제작식입니다."
    gold_cost = int(recipe.get("goldCost", 0))
    if int(player.get("gold", 0)) < gold_cost:
        return False, f"골드가 부족합니다. (필요: {gold_cost:,} G / 보유: {int(player.get('gold', 0)):,} G)"
    mat_cost = recipe.get("materials") or {}
    mats = player.setdefault("materials", {})
    missing = []
    for mid, qty in mat_cost.items():
        have = int(mats.get(mid, 0))
        if have < qty:
            m = get_material_by_id(mid)
            missing.append(f"{m['name'] if m else mid} {qty - have}개 부족")
    if missing:
        return False, "재료가 부족합니다: " + ", ".join(missing)

    player["gold"] = int(player["gold"]) - gold_cost
    for mid, qty in mat_cost.items():
        mats[mid] = max(0, int(mats.get(mid, 0)) - qty)
        if mats[mid] == 0:
            mats.pop(mid, None)

    if recipe.get("outputKind") == "material":
        oid = recipe["outputId"]
        oqty = int(recipe.get("outputQty", 1))
        mats[oid] = int(mats.get(oid, 0)) + oqty
        m = get_material_by_id(oid)
        return True, f"**{m['name'] if m else oid} x{oqty}** 제작 완료!"

    item = get_equipment_by_id(recipe["outputId"])
    if not item:
        return False, "제작 결과 장비를 찾을 수 없습니다."
    player.setdefault("inventory", []).append(item["id"])
    return True, f"**{item['name']}** ({item['rarity']}) 제작 완료! 가방에 지급되었습니다."


def attempt_enhance_slot(player: dict[str, Any], slot: str) -> tuple[bool, str, str]:
    """(시도 성공 여부(실행됐는지), 결과 코드(success/keep/down/error), 메시지)."""
    if slot not in EQUIP_SLOTS:
        return False, "error", "올바르지 않은 장비 부위입니다."
    equipped = player.setdefault("equipped", {s: None for s in EQUIP_SLOTS})
    cur_ref = equipped.get(slot)
    base_id, cur = split_item_ref(cur_ref)
    item = get_equipment_by_id(base_id)
    if not base_id or not item:
        return False, "error", "해당 부위에 착용 중인 장비가 없습니다."
    if cur >= MAX_ENHANCE_LEVEL:
        return False, "error", f"**{item['name']}**은(는) 이미 최대 강화(+{MAX_ENHANCE_LEVEL})입니다."
    cfg = ENHANCE_TABLE.get(cur + 1)
    if not cfg:
        return False, "error", "강화 정보를 찾을 수 없습니다."
    gold_cost = int(cfg["goldCost"])
    if int(player.get("gold", 0)) < gold_cost:
        return False, "error", f"골드가 부족합니다. (필요: {gold_cost:,} G / 보유: {int(player.get('gold', 0)):,} G)"
    mats = player.setdefault("materials", {})
    mat_cost = cfg.get("materials") or {}
    missing = []
    for mid, qty in mat_cost.items():
        have = int(mats.get(mid, 0))
        if have < qty:
            m = get_material_by_id(mid)
            missing.append(f"{m['name'] if m else mid} {qty - have}개 부족")
    if missing:
        return False, "error", "재료가 부족합니다: " + ", ".join(missing)

    player["gold"] = int(player["gold"]) - gold_cost
    for mid, qty in mat_cost.items():
        mats[mid] = max(0, int(mats.get(mid, 0)) - qty)
        if mats[mid] == 0:
            mats.pop(mid, None)

    rolled = random.random() * 100.0
    if rolled < float(cfg["successPct"]):
        equipped[slot] = make_item_ref(base_id, cur + 1)
        d = compute_derived_stats(player)
        player["hp"] = min(d["maxHp"], max(1, int(player.get("hp", d["maxHp"]))))
        player["stm"] = min(d["maxStm"], max(0, int(player.get("stm", d["maxStm"]))))
        return True, "success", f"**{item['name']}** 강화 성공! **+{cur} → +{cur + 1}**"

    if cfg.get("downgradeOnFail") and cur > 0:
        equipped[slot] = make_item_ref(base_id, cur - 1)
        d = compute_derived_stats(player)
        player["hp"] = min(d["maxHp"], max(1, int(player.get("hp", d["maxHp"]))))
        player["stm"] = min(d["maxStm"], max(0, int(player.get("stm", d["maxStm"]))))
        return True, "down", f"**{item['name']}** 강화 실패... **+{cur} → +{cur - 1}** (1단계 하락)"

    return True, "keep", f"**{item['name']}** 강화 실패... **+{cur}** 유지"
