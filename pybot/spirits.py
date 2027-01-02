"""FANTASY — 정령사 정령 계약 · 이름 짓기 · 성장 · 승급 시스템."""

from __future__ import annotations

import json
import os
import random
import urllib.error
import urllib.request
import uuid
from typing import Any

from .game_data import (
    SPIRIT_CONTRACT_GOLD_COST,
    SPIRIT_ELEMENT_IDS,
    SPIRIT_ELEMENTS,
    SPIRIT_GRADES,
    SPIRIT_MAX_LEVEL,
    SPIRIT_PROMOTE_BONUS_PER_STEP,
    SPIRIT_SLOT_MULTIPLIERS,
    SPIRIT_SLOT_ROLLS,
)

GEMINI_SKILL_MODEL = "gemini-helium"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

ELEMENT_STATUS_LABELS: dict[str, str] = {
    "fire": "화상",
    "ice": "빙결",
    "lightning": "마비",
    "storm": "출혈",
    "earth": "방어막",
}

_DEFAULT_SKILL_TEMPLATES: dict[str, dict[str, Any]] = {
    "fire": {
        "name": "화염의 불꽃",
        "targetType": "single_enemy",
        "multiplier": 1.35,
        "hits": 1,
        "ignoreDefPct": 0,
        "statusChance": 0.30,
        "statusTurns": 2,
        "shieldPct": 0,
        "healPct": 0,
        "defDownPct": 0,
        "atkDownPct": 0,
        "buffTurns": 0,
    },
    "ice": {
        "name": "빙하의 창",
        "targetType": "single_enemy",
        "multiplier": 1.25,
        "hits": 1,
        "ignoreDefPct": 5,
        "statusChance": 0.28,
        "statusTurns": 2,
        "shieldPct": 0,
        "healPct": 0,
        "defDownPct": 0,
        "atkDownPct": 0,
        "buffTurns": 0,
    },
    "lightning": {
        "name": "뇌전의 일격",
        "targetType": "single_enemy",
        "multiplier": 0.65,
        "hits": 2,
        "ignoreDefPct": 10,
        "statusChance": 0.25,
        "statusTurns": 2,
        "shieldPct": 0,
        "healPct": 0,
        "defDownPct": 0,
        "atkDownPct": 0,
        "buffTurns": 0,
    },
    "storm": {
        "name": "폭풍의 칼날",
        "targetType": "all_enemies",
        "multiplier": 0.95,
        "hits": 1,
        "ignoreDefPct": 0,
        "statusChance": 0.28,
        "statusTurns": 2,
        "shieldPct": 0,
        "healPct": 0,
        "defDownPct": 0,
        "atkDownPct": 0,
        "buffTurns": 0,
    },
    "earth": {
        "name": "대지의 장벽",
        "targetType": "single_enemy",
        "multiplier": 1.00,
        "hits": 1,
        "ignoreDefPct": 0,
        "statusChance": 0.45,
        "statusTurns": 1,
        "shieldPct": 14,
        "healPct": 0,
        "defDownPct": 0,
        "atkDownPct": 0,
        "buffTurns": 0,
    },
}


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        n = int(round(float(val)))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def _clamp_float(val: Any, lo: float, hi: float, default: float) -> float:
    try:
        n = float(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def _unique_skill_name(name: str, existing_names: set[str] | None, fallback: str) -> str:
    clean = " ".join((name or "").strip().split())[:14]
    if len(clean) < 2:
        clean = fallback[:14]
    if not existing_names or clean not in existing_names:
        return clean
    for n in range(2, 20):
        cand = f"{clean[:11]} {n}"
        if cand not in existing_names:
            return cand
    return f"{clean[:10]} {uuid.uuid4().hex[:3]}"


def _build_skill_description(sk: dict[str, Any]) -> str:
    el = sk.get("element", "fire")
    st_lbl = ELEMENT_STATUS_LABELS.get(el, "화상")
    tgt = sk.get("targetType", "single_enemy")
    hits = int(sk.get("hits", 1))
    mult = float(sk.get("multiplier", 0.0))
    parts: list[str] = []
    if tgt == "all_enemies" and mult > 0:
        parts.append(f"적 전체 {round(mult * 100)}%" + (f"×{hits}타" if hits > 1 else "") + " 마법 피해")
    elif tgt == "single_enemy" and mult > 0:
        parts.append(f"단일 {round(mult * 100)}%" + (f"×{hits}타" if hits > 1 else "") + " 마법 피해")
    if sk.get("ignoreDefPct", 0) > 0:
        parts.append(f"방무 {int(sk['ignoreDefPct'])}%")
    if sk.get("statusChance", 0) > 0:
        pct = round(float(sk["statusChance"]) * 100)
        if el == "earth":
            sh_pct = max(6, int(sk.get("shieldPct", 14) or 14))
            parts.append(f"{pct}% 확률 보호막 {sh_pct}%")
        else:
            parts.append(f"{pct}% 확률 {st_lbl} {int(sk.get('statusTurns', 2))}T")
    elif el != "earth" and sk.get("shieldPct", 0) > 0:
        parts.append(f"보호막 {int(sk['shieldPct'])}%")
    if el != "earth" and sk.get("shieldPct", 0) > 0 and sk.get("statusChance", 0) > 0:
        parts.append(f"보호막 {int(sk['shieldPct'])}%")
    if sk.get("healPct", 0) > 0:
        parts.append(f"HP 회복 {int(sk['healPct'])}%")
    if sk.get("defDownPct", 0) > 0:
        parts.append(f"방깎 {int(sk['defDownPct'])}%")
    if sk.get("atkDownPct", 0) > 0:
        parts.append(f"공깎 {int(sk['atkDownPct'])}%")
    if sk.get("buffTurns", 0) > 0:
        parts.append(f"공격 버프 {int(sk['buffTurns'])}T")
    parts.append("(정령 위력 비례)")
    return " · ".join(parts)[:180]


def sanitize_spirit_skill(
    spirit: dict[str, Any],
    raw: dict[str, Any],
    *,
    user_prompt: str = "",
    existing_names: set[str] | None = None,
    ai_generated: bool = False,
) -> dict[str, Any]:
    """AI 또는 기본 템플릿 스킬을 정령 등급·속성 밸런스 범위 내로 엄격히 정규화."""
    el = spirit.get("element", "fire")
    if el not in SPIRIT_ELEMENTS:
        el = "fire"
    grade = max(0, min(len(SPIRIT_GRADES) - 1, int(spirit.get("grade", 0))))
    tpl = _DEFAULT_SKILL_TEMPLATES[el]

    tgt = str(raw.get("targetType") or tpl["targetType"]).strip().lower()
    if tgt not in ("single_enemy", "all_enemies", "self"):
        tgt = tpl["targetType"]

    # 등급이 높을수록 스킬 기본 상한이 약간 여유로움 (최종 피해는 combat에서 spirit.power로 재증폭)
    grade_bonus = grade * 0.08
    hits = 1 if tgt == "self" else _clamp_int(raw.get("hits", tpl["hits"]), 1, 3, int(tpl["hits"]))

    if tgt == "self":
        mult = 0.0
    elif tgt == "all_enemies":
        total_cap = 1.65 + grade_bonus * 2.0
        raw_m = _clamp_float(raw.get("multiplier", tpl["multiplier"]), 0.35, 2.0, float(tpl["multiplier"]))
        mult = round(min(raw_m, total_cap / hits), 2)
    else:
        total_cap = 2.35 + grade_bonus * 2.5
        raw_m = _clamp_float(raw.get("multiplier", tpl["multiplier"]), 0.45, 2.6, float(tpl["multiplier"]))
        mult = round(min(raw_m, total_cap / hits), 2)

    ignore_def = 0 if tgt == "self" else _clamp_int(raw.get("ignoreDefPct", 0), 0, 30 + grade * 2, 0)
    status_chance = round(_clamp_float(raw.get("statusChance", tpl["statusChance"]), 0.15, 0.50 + grade * 0.03, float(tpl["statusChance"])), 2)
    status_turns = _clamp_int(raw.get("statusTurns", tpl["statusTurns"]), 1, 3, 2)

    shield_cap = 26 + grade * 2 if el == "earth" or tgt == "self" else 14
    shield_pct = _clamp_int(raw.get("shieldPct", tpl["shieldPct"]), 0, shield_cap, int(tpl["shieldPct"]))
    if el == "earth" and shield_pct < 8:
        shield_pct = 12
    heal_pct = _clamp_int(raw.get("healPct", 0), 0, 16 + grade * 1, 0)
    def_down = 0 if tgt == "self" else _clamp_int(raw.get("defDownPct", 0), 0, 20, 0)
    atk_down = 0 if tgt == "self" else _clamp_int(raw.get("atkDownPct", 0), 0, 20, 0)
    buff_turns = _clamp_int(raw.get("buffTurns", 0), 0, 2, 0)

    # 총 파워 점수 기반 서버 측 기력/쿨타임 자동 책정 (프롬프트 인젝션으로 0코스트 사기 스킬 방지)
    total_dmg = mult * hits * (1.28 if tgt == "all_enemies" else 1.0)
    power_score = (
        total_dmg
        + ignore_def * 0.015
        + status_chance * 0.65
        + shield_pct * 0.03
        + heal_pct * 0.04
        + (def_down + atk_down) * 0.015
        + buff_turns * 0.35
    )
    stm_cost = _clamp_int(round(8 + power_score * 5.2), 10, 28, 14)
    if power_score >= 3.2:
        cooldown = 3
    elif power_score >= 2.3:
        cooldown = 2
    elif power_score >= 1.6:
        cooldown = 1
    else:
        cooldown = 0

    name = _unique_skill_name(str(raw.get("name") or ""), existing_names, tpl["name"])
    sk: dict[str, Any] = {
        "id": f"sk_sp_{spirit['id']}",
        "spiritId": spirit["id"],
        "name": name,
        "kind": "custom_spirit_skill",
        "element": el,
        "statusKey": SPIRIT_ELEMENTS[el].get("statusKey", "burn"),
        "damageType": "magical",
        "targetType": tgt,
        "multiplier": mult,
        "hits": hits,
        "ignoreDefPct": ignore_def,
        "statusChance": status_chance,
        "statusTurns": status_turns,
        "shieldPct": shield_pct,
        "healPct": heal_pct,
        "defDownPct": def_down,
        "atkDownPct": atk_down,
        "buffTurns": buff_turns,
        "stmCost": stm_cost,
        "cooldown": cooldown,
        "scalingStat": "magAtk",
        "unlockLevel": 1,
        "userPrompt": (user_prompt or "").strip()[:240],
        "aiGenerated": bool(ai_generated),
    }
    sk["description"] = _build_skill_description(sk)
    return sk


def make_default_spirit_skill(spirit: dict[str, Any], existing_names: set[str] | None = None) -> dict[str, Any]:
    el = spirit.get("element", "fire")
    if el not in _DEFAULT_SKILL_TEMPLATES:
        el = "fire"
    return sanitize_spirit_skill(
        spirit,
        dict(_DEFAULT_SKILL_TEMPLATES[el]),
        existing_names=existing_names,
        ai_generated=False,
    )


def _other_skill_names(player: dict[str, Any], exclude_spirit_id: str) -> set[str]:
    names: set[str] = set()
    for sp in player.get("spirits") or []:
        if sp.get("id") != exclude_spirit_id and isinstance(sp.get("skill"), dict) and sp["skill"].get("name"):
            names.add(str(sp["skill"]["name"]))
    return names


def roll_spirit_max_slots() -> int:
    """태생 최대 계약 가능 정령 수 추첨 (1:35% / 2:30% / 3:20% / 4:12% / 5:3%)."""
    r = random.random()
    acc = 0.0
    for count, chance, _ in SPIRIT_SLOT_ROLLS:
        acc += chance
        if r < acc:
            return count
    return SPIRIT_SLOT_ROLLS[-1][0]


def get_spirit_slot_multiplier(max_slots: int) -> float:
    return float(SPIRIT_SLOT_MULTIPLIERS.get(int(max_slots), 1.0))


def roll_spirit_origin_grade() -> int:
    """계약 시 태생 등급 추첨 (최하급 40 / 하급 30 / 중급 18 / 상급 9 / 최상급 3%)."""
    r = random.random()
    acc = 0.0
    for idx, g in enumerate(SPIRIT_GRADES):
        acc += float(g["contractChance"])
        if r < acc:
            return idx
    return 0


def spirit_exp_to_next(level: int) -> int:
    lv = max(1, int(level))
    return round(35 + lv * lv * 10 + lv * 20)


def spirit_train_cost(spirit: dict[str, Any]) -> int:
    lv = max(1, int(spirit.get("level", 1)))
    grade = max(0, min(len(SPIRIT_GRADES) - 1, int(spirit.get("grade", 0))))
    return round(250 + lv * 90 + grade * 300)


def ensure_spiritist_fields(player: dict[str, Any], *, force_reroll_slots: bool = False) -> bool:
    """정령사 관련 필드 정규화. 변경 발생 시 True 반환."""
    changed = False
    if not isinstance(player.get("spirits"), list):
        player["spirits"] = []
        changed = True
    cur_slots = int(player.get("spiritMaxSlots", 0) or 0)
    if force_reroll_slots or (player.get("classId") == "spiritist" and cur_slots not in SPIRIT_SLOT_MULTIPLIERS):
        player["spiritMaxSlots"] = roll_spirit_max_slots()
        changed = True
    elif "spiritMaxSlots" not in player:
        player["spiritMaxSlots"] = 0
        changed = True

    for sp in player["spirits"]:
        if not isinstance(sp, dict):
            continue
        if sp.get("element") not in SPIRIT_ELEMENTS:
            sp["element"] = "fire"
            changed = True
        g = max(0, min(len(SPIRIT_GRADES) - 1, int(sp.get("grade", 0))))
        og = max(0, min(g, int(sp.get("originGrade", g))))
        if sp.get("grade") != g:
            sp["grade"] = g
            changed = True
        if sp.get("originGrade") != og:
            sp["originGrade"] = og
            changed = True
        steps = max(0, g - og)
        if sp.get("promotedSteps") != steps:
            sp["promotedSteps"] = steps
            changed = True
        lv = max(1, min(SPIRIT_MAX_LEVEL, int(sp.get("level", 1))))
        if sp.get("level") != lv:
            sp["level"] = lv
            changed = True
        if "exp" not in sp:
            sp["exp"] = 0
            changed = True
        if "expToNext" not in sp or int(sp.get("expToNext", 0) or 0) <= 0:
            sp["expToNext"] = spirit_exp_to_next(lv)
            changed = True
        if "affinity" not in sp:
            sp["affinity"] = 0
            changed = True
        if not sp.get("id"):
            sp["id"] = f"sp_{uuid.uuid4().hex[:8]}"
            changed = True
        if not sp.get("name"):
            em = SPIRIT_ELEMENTS[sp["element"]]["name"]
            sp["name"] = f"{SPIRIT_GRADES[g]['name']} {em} 정령"
            changed = True
        if "skillDesignCharges" not in sp:
            sp["skillDesignCharges"] = 1
            changed = True
        if not isinstance(sp.get("skill"), dict) or sp["skill"].get("kind") != "custom_spirit_skill":
            other_names = {
                str(o["skill"]["name"])
                for o in player["spirits"]
                if o is not sp and isinstance(o, dict) and isinstance(o.get("skill"), dict) and o["skill"].get("name")
            }
            sp["skill"] = make_default_spirit_skill(sp, existing_names=other_names)
            changed = True
        elif sp["skill"].get("spiritId") != sp["id"] or sp["skill"].get("element") != sp["element"]:
            other_names = {
                str(o["skill"]["name"])
                for o in player["spirits"]
                if o is not sp and isinstance(o, dict) and isinstance(o.get("skill"), dict) and o["skill"].get("name")
            }
            sp["skill"] = sanitize_spirit_skill(
                sp,
                sp["skill"],
                user_prompt=sp["skill"].get("userPrompt", ""),
                existing_names=other_names,
                ai_generated=bool(sp["skill"].get("aiGenerated")),
            )
            changed = True
    return changed


def compute_spirit_power(spirit: dict[str, Any], max_slots: int) -> float:
    """정령 최종 위력 배율.

    - 최하급부터 최상급까지 승급하면 steps=4 -> +0.48 보너스(2.08x)로
      태생 최상급(steps=0 -> 1.60x)보다 +30% 더 강해진다.
    - 태생 계약 한도 배율(1마리 1.8x ~ 5마리 1.0x)이 곱해진다.
    """
    grade = max(0, min(len(SPIRIT_GRADES) - 1, int(spirit.get("grade", 0))))
    origin_grade = max(0, min(grade, int(spirit.get("originGrade", grade))))
    steps = max(0, grade - origin_grade)
    base = float(SPIRIT_GRADES[grade]["basePower"])
    growth_bonus = steps * SPIRIT_PROMOTE_BONUS_PER_STEP
    lv = max(1, int(spirit.get("level", 1)))
    lv_mult = 1.0 + (lv - 1) * 0.015
    aff = min(100, max(0, int(spirit.get("affinity", 0))))
    aff_mult = 1.0 + aff * 0.002
    slot_mult = get_spirit_slot_multiplier(max_slots)
    return round((base + growth_bonus) * lv_mult * aff_mult * slot_mult, 3)


def format_spirit_badge(spirit: dict[str, Any]) -> str:
    el = SPIRIT_ELEMENTS.get(spirit.get("element", "fire"), SPIRIT_ELEMENTS["fire"])
    g = max(0, min(len(SPIRIT_GRADES) - 1, int(spirit.get("grade", 0))))
    og = max(0, min(g, int(spirit.get("originGrade", g))))
    g_name = SPIRIT_GRADES[g]["name"]
    og_name = SPIRIT_GRADES[og]["name"]
    grade_txt = f"{g_name}" if og == g else f"{g_name}(태생 {og_name})"
    return f"{el['emoji']} **{spirit['name']}** [{el['name']} · {grade_txt}]"


def format_spirit_line(spirit: dict[str, Any], max_slots: int) -> str:
    pw = compute_spirit_power(spirit, max_slots)
    lv = int(spirit.get("level", 1))
    exp = int(spirit.get("exp", 0))
    need = int(spirit.get("expToNext", spirit_exp_to_next(lv)))
    aff = int(spirit.get("affinity", 0))
    lv_txt = f"Lv.{lv} (MAX)" if lv >= SPIRIT_MAX_LEVEL else f"Lv.{lv} ({exp}/{need})"
    return f"{format_spirit_badge(spirit)}\n  └ {lv_txt} · 유대 **{aff}** · 위력 **x{pw:.2f}**"


def contract_new_spirit(player: dict[str, Any]) -> tuple[bool, str, dict[str, Any] | None]:
    if player.get("classId") != "spiritist":
        return False, "정령사만 정령과 계약할 수 있습니다.", None
    ensure_spiritist_fields(player)
    max_slots = int(player.get("spiritMaxSlots", 1))
    spirits: list[dict[str, Any]] = player["spirits"]
    if len(spirits) >= max_slots:
        return False, f"계약 한도({len(spirits)}/{max_slots})가 가득 찼습니다. 먼저 정령을 방생해 주세요.", None
    if int(player.get("gold", 0)) < SPIRIT_CONTRACT_GOLD_COST:
        return False, f"계약 비용({SPIRIT_CONTRACT_GOLD_COST:,} G)이 부족합니다. (보유 {int(player.get('gold', 0)):,} G)", None

    player["gold"] = int(player["gold"]) - SPIRIT_CONTRACT_GOLD_COST
    elem_id = random.choice(SPIRIT_ELEMENT_IDS)
    origin_grade = roll_spirit_origin_grade()
    el_meta = SPIRIT_ELEMENTS[elem_id]
    g_meta = SPIRIT_GRADES[origin_grade]
    sp: dict[str, Any] = {
        "id": f"sp_{uuid.uuid4().hex[:8]}",
        "name": f"{g_meta['name']} {el_meta['name']} 정령",
        "element": elem_id,
        "grade": origin_grade,
        "originGrade": origin_grade,
        "promotedSteps": 0,
        "level": 1,
        "exp": 0,
        "expToNext": spirit_exp_to_next(1),
        "affinity": 0,
        "growthCount": 0,
        "skillDesignCharges": 1,
    }
    other_names = _other_skill_names(player, sp["id"])
    sp["skill"] = make_default_spirit_skill(sp, existing_names=other_names)
    spirits.append(sp)
    pw = compute_spirit_power(sp, max_slots)
    return (
        True,
        (
            f"{el_meta['emoji']} **[{g_meta['name']}] {el_meta['name']} 정령**과 계약했습니다! (위력 x{pw:.2f})\n"
            f"• 기본 스킬: **{sp['skill']['name']}** — 아래 **[✨ 스킬 개화]** 버튼으로 원하는 스킬을 설명해 개화시켜 보세요!"
        ),
        sp,
    )


def rename_spirit(player: dict[str, Any], spirit_id: str, new_name: str) -> tuple[bool, str]:
    clean = " ".join((new_name or "").strip().split())
    if not clean or len(clean) > 16:
        return False, "정령 이름은 1~16자 사이로 입력해 주세요."
    sp = next((x for x in (player.get("spirits") or []) if x.get("id") == spirit_id), None)
    if not sp:
        return False, "해당 정령을 찾을 수 없습니다."
    old = sp["name"]
    sp["name"] = clean
    return True, f"**{old}**의 이름을 **{clean}**(으)로 지어주었습니다!"


def _grant_spirit_exp(sp: dict[str, Any], amount: int, affinity_gain: int = 0) -> int:
    if amount > 0 and int(sp.get("level", 1)) < SPIRIT_MAX_LEVEL:
        sp["exp"] = int(sp.get("exp", 0)) + int(amount)
    gained_lv = 0
    while int(sp.get("level", 1)) < SPIRIT_MAX_LEVEL and int(sp.get("exp", 0)) >= int(sp.get("expToNext", 100)):
        sp["exp"] = int(sp["exp"]) - int(sp["expToNext"])
        sp["level"] = int(sp["level"]) + 1
        sp["expToNext"] = spirit_exp_to_next(sp["level"])
        gained_lv += 1
    if int(sp.get("level", 1)) >= SPIRIT_MAX_LEVEL:
        sp["exp"] = 0
    if affinity_gain > 0:
        sp["affinity"] = min(100, int(sp.get("affinity", 0)) + int(affinity_gain))
    return gained_lv


def train_spirit(player: dict[str, Any], spirit_id: str) -> tuple[bool, str]:
    ensure_spiritist_fields(player)
    sp = next((x for x in player["spirits"] if x.get("id") == spirit_id), None)
    if not sp:
        return False, "해당 정령을 찾을 수 없습니다."
    cost = spirit_train_cost(sp)
    if int(player.get("gold", 0)) < cost:
        return False, f"훈련 비용({cost:,} G)이 부족합니다. (보유 {int(player.get('gold', 0)):,} G)"
    player["gold"] = int(player["gold"]) - cost
    old_lv = int(sp.get("level", 1))
    exp_gain = max(40, round(spirit_exp_to_next(old_lv) * 0.55))
    lv_up = _grant_spirit_exp(sp, exp_gain, affinity_gain=5)
    new_lv = int(sp.get("level", 1))
    milestone_gains = (new_lv // 5) - (old_lv // 5)
    if milestone_gains > 0:
        sp["skillDesignCharges"] = int(sp.get("skillDesignCharges", 0)) + milestone_gains
    sp["growthCount"] = int(sp.get("growthCount", 0)) + 1
    el = SPIRIT_ELEMENTS[sp["element"]]["emoji"]
    lv_txt = f" · **Lv.{new_lv} (+{lv_up} UP!)**" if lv_up > 0 else f" · Lv.{new_lv}"
    ai_txt = f" · ✨ **스킬 개화 기회 +{milestone_gains}!**" if milestone_gains > 0 else ""
    return True, f"{el} **{sp['name']}** 훈련 완료! (+{exp_gain} EXP · 유대 +5{lv_txt}{ai_txt})"


def promote_spirit(player: dict[str, Any], spirit_id: str) -> tuple[bool, str]:
    ensure_spiritist_fields(player)
    sp = next((x for x in player["spirits"] if x.get("id") == spirit_id), None)
    if not sp:
        return False, "해당 정령을 찾을 수 없습니다."
    cur_g = int(sp.get("grade", 0))
    if cur_g >= len(SPIRIT_GRADES) - 1:
        return False, "이미 최상급 정령입니다."
    cfg = SPIRIT_GRADES[cur_g]
    req_lv = int(cfg["reqLevel"])
    req_aff = int(cfg["reqAffinity"])
    gold_cost = int(cfg["promoteGold"])
    if int(sp.get("level", 1)) < req_lv:
        return False, f"승급에는 **Lv.{req_lv}** 이상이 필요합니다. (현재 Lv.{sp['level']})"
    if int(sp.get("affinity", 0)) < req_aff:
        return False, f"승급에는 **유대감 {req_aff}** 이상이 필요합니다. (현재 {sp['affinity']})"
    if int(player.get("gold", 0)) < gold_cost:
        return False, f"승급 비용(**{gold_cost:,} G**)이 부족합니다. (보유 {int(player.get('gold', 0)):,} G)"

    player["gold"] = int(player["gold"]) - gold_cost
    sp["grade"] = cur_g + 1
    sp["promotedSteps"] = max(0, sp["grade"] - int(sp.get("originGrade", 0)))
    sp["skillDesignCharges"] = int(sp.get("skillDesignCharges", 0)) + 1
    nxt_name = SPIRIT_GRADES[sp["grade"]]["name"]
    old_name = SPIRIT_GRADES[cur_g]["name"]
    pw = compute_spirit_power(sp, int(player.get("spiritMaxSlots", 1)))
    el = SPIRIT_ELEMENTS[sp["element"]]["emoji"]
    return (
        True,
        f"★ {el} **{sp['name']}** 승급 성공! **{old_name} → {nxt_name}** (성장 보너스 +{sp['promotedSteps'] * 12}% · 위력 x{pw:.2f})\n• ✨ **스킬 개화 기회 +1** 획득!",
    )


def release_spirit(player: dict[str, Any], spirit_id: str) -> tuple[bool, str]:
    spirits = player.get("spirits") or []
    idx = next((i for i, x in enumerate(spirits) if x.get("id") == spirit_id), -1)
    if idx < 0:
        return False, "해당 정령을 찾을 수 없습니다."
    removed = spirits.pop(idx)
    return True, f"**{removed['name']}**와의 계약을 해지했습니다."


def grant_spirits_battle_exp(player: dict[str, Any], exp_amount: int, affinity_gain: int = 3) -> list[str]:
    if player.get("classId") != "spiritist":
        return []
    ensure_spiritist_fields(player)
    notes: list[str] = []
    for sp in player.get("spirits") or []:
        old_lv = int(sp.get("level", 1))
        lv_up = _grant_spirit_exp(sp, exp_amount, affinity_gain=affinity_gain)
        new_lv = int(sp.get("level", 1))
        milestone_gains = (new_lv // 5) - (old_lv // 5)
        if milestone_gains > 0:
            sp["skillDesignCharges"] = int(sp.get("skillDesignCharges", 0)) + milestone_gains
        sp["growthCount"] = int(sp.get("growthCount", 0)) + 1
        if lv_up > 0:
            el = SPIRIT_ELEMENTS[sp["element"]]["emoji"]
            extra = " [스킬 개화+1]" if milestone_gains > 0 else ""
            notes.append(f"{el} {sp['name']} Lv.{new_lv} (+{lv_up} UP){extra}")
    return notes


def snapshot_player_spirits(player: dict[str, Any]) -> list[dict[str, Any]]:
    if player.get("classId") != "spiritist":
        return []
    max_slots = int(player.get("spiritMaxSlots", 1) or 1)
    out: list[dict[str, Any]] = []
    for sp in player.get("spirits") or []:
        if not isinstance(sp, dict):
            continue
        out.append({
            "id": sp.get("id", ""),
            "name": sp.get("name", "정령"),
            "element": sp.get("element", "fire"),
            "grade": int(sp.get("grade", 0)),
            "originGrade": int(sp.get("originGrade", 0)),
            "promotedSteps": int(sp.get("promotedSteps", 0)),
            "level": int(sp.get("level", 1)),
            "affinity": int(sp.get("affinity", 0)),
            "power": compute_spirit_power(sp, max_slots),
        })
    return out


def get_spirit_skills(player: dict[str, Any]) -> list[dict[str, Any]]:
    """정령사 전용: 계약된 정령 1마리마다 고유 스킬 1개씩 반환 (정령 0마리면 빈 리스트)."""
    if player.get("classId") != "spiritist":
        return []
    ensure_spiritist_fields(player)
    skills: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for sp in player.get("spirits") or []:
        if not isinstance(sp, dict):
            continue
        sk = sp.get("skill")
        if not isinstance(sk, dict) or sk.get("kind") != "custom_spirit_skill":
            sk = make_default_spirit_skill(sp, existing_names=seen_names)
            sp["skill"] = sk
        skills.append(dict(sk))
        seen_names.add(str(sk.get("name", "")))
    return skills


def generate_spirit_skill_with_ai(
    player: dict[str, Any],
    spirit_id: str,
    user_prompt: str,
) -> tuple[bool, str, dict[str, Any] | None]:
    """Gemini API(gemini-helium)를 호출해 유저 설명에 맞는 정령 고유 스킬을 생성·검증."""
    if player.get("classId") != "spiritist":
        return False, "정령사만 사용할 수 있습니다.", None
    ensure_spiritist_fields(player)
    sp = next((x for x in player["spirits"] if x.get("id") == spirit_id), None)
    if not sp:
        return False, "해당 정령을 찾을 수 없습니다.", None
    charges = int(sp.get("skillDesignCharges", 0))
    if charges <= 0:
        return False, "남은 스킬 개화 횟수가 없습니다. 정령 계약, 승급, 또는 5레벨 성장마다 1회 충전됩니다.", None
    clean_prompt = " ".join((user_prompt or "").strip().split())
    if len(clean_prompt) < 3 or len(clean_prompt) > 250:
        return False, "원하는 스킬 설명을 3~250자 사이로 입력해 주세요.", None

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return (
            False,
            "스킬 개화에 필요한 `GEMINI_API_KEY` 환경변수가 설정되어 있지 않습니다. 봇 호스트의 `.env`에 키를 추가한 뒤 다시 시도해 주세요.",
            None,
        )

    el = sp.get("element", "fire")
    el_meta = SPIRIT_ELEMENTS.get(el, SPIRIT_ELEMENTS["fire"])
    st_lbl = ELEMENT_STATUS_LABELS.get(el, "화상")
    grade_name = SPIRIT_GRADES[max(0, min(len(SPIRIT_GRADES) - 1, int(sp.get("grade", 0))))]["name"]
    other_names = _other_skill_names(player, spirit_id)
    other_txt = ", ".join(sorted(other_names)) if other_names else "없음"

    system_text = (
        "당신은 한국어 텍스트 RPG 'FANTASY'의 정령 스킬 디자이너입니다. "
        "유저가 원하는 스킬 설명을 반영해 밸런스 잡힌 JSON 스킬 스펙 1개를 생성하세요.\n"
        f"- 정령 속성: {el_meta['name']} ({el}) → 이 속성의 핵심 효과는 반드시 '{st_lbl}' 확률입니다.\n"
        f"- 정령 등급/레벨: {grade_name} / Lv.{sp.get('level', 1)}\n"
        f"- 이미 보유한 다른 정령 스킬 이름(중복 금지): {other_txt}\n"
        "- 수치는 과장하지 말고 공정한 범위로 설정하세요(단일 multiplier 0.5~2.3, 광역 multiplier 0.4~1.5, hits 1~3, "
        "ignoreDefPct 0~30, statusChance 0.15~0.50, statusTurns 1~3, shieldPct 0~24, healPct 0~14, "
        "defDownPct 0~20, atkDownPct 0~20, buffTurns 0~2). 이름은 2~12자 한국어 판타지 스킬명으로 짓고 "
        "반드시 JSON 객체만 출력하세요."
    )

    schema = {
        "type": "OBJECT",
        "properties": {
            "name": {"type": "STRING"},
            "targetType": {"type": "STRING", "enum": ["single_enemy", "all_enemies", "self"]},
            "multiplier": {"type": "NUMBER"},
            "hits": {"type": "INTEGER"},
            "ignoreDefPct": {"type": "INTEGER"},
            "statusChance": {"type": "NUMBER"},
            "statusTurns": {"type": "INTEGER"},
            "shieldPct": {"type": "INTEGER"},
            "healPct": {"type": "INTEGER"},
            "defDownPct": {"type": "INTEGER"},
            "atkDownPct": {"type": "INTEGER"},
            "buffTurns": {"type": "INTEGER"},
        },
        "required": ["name", "targetType", "multiplier", "hits", "statusChance", "statusTurns"],
    }

    payload = {
        "system_instruction": {"parts": [{"text": system_text}]},
        "contents": [{"role": "user", "parts": [{"text": f"정령 이름: {sp['name']}\n유저의 스킬 설명: {clean_prompt}"}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": schema,
        },
    }

    url = f"{GEMINI_API_BASE}/{GEMINI_SKILL_MODEL}:generateContent"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
            "User-Agent": "aistudio-build",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        code = getattr(err, "code", 0)
        if code in (400, 401, 403):
            return False, "Gemini API 키가 올바르지 않거나 권한이 없습니다. `GEMINI_API_KEY` 설정을 확인해 주세요.", None
        if code == 429:
            return False, "Gemini API 호출 한도(429)를 초과했습니다. 잠시 후 다시 시도해 주세요.", None
        return False, f"스킬 개화 요청이 실패했습니다. (HTTP {code})", None
    except Exception as err:
        return False, f"스킬 개화 연결 중 오류가 발생했습니다: {err}", None

    try:
        candidates = body.get("candidates") or []
        parts = (candidates[0].get("content") or {}).get("parts") or []
        raw_text = "".join(str(p.get("text", "")) for p in parts).strip()
        raw_skill = json.loads(raw_text)
        if not isinstance(raw_skill, dict):
            raise ValueError("JSON object expected")
    except Exception:
        return False, "AI가 반환한 스킬 형식을 읽지 못했습니다. 설명을 조금 바꿔 다시 시도해 주세요.", None

    new_skill = sanitize_spirit_skill(
        sp,
        raw_skill,
        user_prompt=clean_prompt,
        existing_names=other_names,
        ai_generated=True,
    )
    sp["skill"] = new_skill
    sp["skillDesignCharges"] = max(0, charges - 1)
    return (
        True,
        f"✨ {el_meta['emoji']} **{sp['name']}**의 고유 스킬 **{new_skill['name']}** 생성 완료!\n• {new_skill['description']}\n• 기력 {new_skill['stmCost']} · 쿨 {new_skill['cooldown']}턴",
        new_skill,
    )

