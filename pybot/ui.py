"""에테르 연대기 — Discord Embed & UI View 빌더 (discord.py v2).

통합 허브 버튼 없음 — 각 명령어가 전용 임베드와 조작 버튼/드롭다운을 제공합니다.
"""

from __future__ import annotations

from typing import Any

import discord

from .combat import get_selected_target
from .formulas import (
    bar,
    calc_damage_reduction,
    compute_derived_stats,
    format_equip_bonuses,
    get_display_class_name,
    get_unlocked_skills,
    resolve_turn_order,
)
from .game_data import (
    ADVANCEMENT_LEVELS,
    CLASSES,
    COLORS,
    CONSUMABLES,
    CURRENT_LEVEL_CAP,
    DEFENSE_CURVE_CONSTANT,
    DUNGEONS,
    EQUIPMENT,
    HIDDEN_CLASS,
    MAX_LEVEL,
    MONSTERS,
    PARTY_BOT_NAMES,
    SLOT_LABELS,
    STARTER_CLASS,
    STAT_KEYS,
    STAT_META,
    get_class_meta,
    get_dungeon_by_id,
    get_equipment_by_id,
)
from .storage import get_hidden_owner


def _cid(owner_id: str | int, action: str, param: str = "") -> str:
    return f"rpg:{owner_id}:{action}:{param}" if param else f"rpg:{owner_id}:{action}"


def _new_view() -> discord.ui.View:
    # 라우팅은 Bot.on_interaction에서 custom_id로 일괄 처리
    return discord.ui.View(timeout=None)


def build_slot_view(user_id: str | int, account: dict[str, Any] | None) -> tuple[discord.Embed, discord.ui.View]:
    embed = discord.Embed(
        color=COLORS["primary"],
        title="캐릭터 슬롯 (계정당 최대 2캐릭터)",
        description="사용하거나 새로 생성할 슬롯을 선택하세요.",
    )
    view = _new_view()
    slots = (account or {}).get("slots") or [None, None]
    active_slot = (account or {}).get("activeSlot", 0)

    for idx in (0, 1):
        p = slots[idx] if idx < len(slots) else None
        if not p:
            embed.add_field(
                name=f"슬롯 {idx + 1} — 비어 있음",
                value="`/시작` 또는 아래 버튼으로 **모험가 (Lv.1 · 3스탯)** 캐릭터를 생성할 수 있습니다.",
                inline=False,
            )
            view.add_item(
                discord.ui.Button(
                    custom_id=_cid(user_id, "slot_create", str(idx)),
                    label=f"슬롯 {idx + 1} 모험가 생성",
                    style=discord.ButtonStyle.success,
                )
            )
        else:
            d = compute_derived_stats(p)
            mark = " [사용 중]" if active_slot == idx else ""
            embed.add_field(
                name=f"슬롯 {idx + 1}{mark} — {p['name']} · Lv.{p['level']} {get_display_class_name(p)}",
                value=f"HP {p['hp']}/{d['maxHp']} · 기력 {p['stm']}/{d['maxStm']} · 전투력 {d['combatPower']} · 골드 {p['gold']}G",
                inline=False,
            )
            view.add_item(
                discord.ui.Button(
                    custom_id=_cid(user_id, "slot_switch", str(idx)),
                    label=f"슬롯 {idx + 1} (현재)" if active_slot == idx else f"슬롯 {idx + 1} 선택",
                    style=discord.ButtonStyle.primary if active_slot == idx else discord.ButtonStyle.secondary,
                    disabled=(active_slot == idx),
                )
            )

    return embed, view


def build_status_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View | None]:
    d = compute_derived_stats(player)
    meta = get_class_meta(player["classId"])
    disp = get_display_class_name(player)
    eq_lines = []
    for slot in ("weapon", "armor", "offhand", "accessory"):
        item = get_equipment_by_id((player.get("equipped") or {}).get(slot))
        eq_lines.append(f"**{SLOT_LABELS[slot]}**: {item['name'] + ' (' + item['rarity'] + ')' if item else '비어 있음'}")

    is_capped = player["level"] >= CURRENT_LEVEL_CAP
    exp_line = (
        f"EXP  {'█' * 12} MAX (현재 상한 Lv.{CURRENT_LEVEL_CAP} / 최대 Lv.{MAX_LEVEL})"
        if is_capped
        else f"EXP  {bar(player['exp'], player['expToNext'], 12)} {player['exp']}/{player['expToNext']}"
    )
    embed = discord.Embed(
        color=meta.get("color", COLORS["primary"]),
        title=f"[슬롯 {player.get('slotIndex', 0) + 1}] {player['name']} — Lv.{player['level']} {disp}",
        description=(
            "```\n"
            f"HP   {bar(player['hp'], d['maxHp'], 12)} {player['hp']}/{d['maxHp']}\n"
            f"기력 {bar(player['stm'], d['maxStm'], 12)} {player['stm']}/{d['maxStm']}\n"
            f"{exp_line}\n"
            "```"
        ),
    )
    embed.add_field(
        name="공격 스탯 (부동 고정)" if d["isGolem"] else "물리 / 마법 공격력",
        value="0 / 0 (방어력 증폭 사용)" if d["isGolem"] else f"{d['physPower']} / {d['magPower']}",
        inline=True,
    )
    embed.add_field(name="방어력 (피해감소)", value=f"{d['defense']} ({d['damageReductionPct']}%)", inline=True)
    embed.add_field(
        name="선공 / 치명타",
        value=f"{d['initiative']} / 치명타 면역" if d["isGolem"] else f"{d['initiative']} / {d['critChance']}% ({d['critDamage']}%)",
        inline=True,
    )
    embed.add_field(name="전투력 / 골드", value=f"{d['combatPower']} / {player['gold']} G", inline=True)
    embed.add_field(name="잔여 스탯 포인트", value=f"{player['statPoints']} pt", inline=True)
    rec = player["statsRecord"]
    embed.add_field(name="기록", value=f"처치 {rec['monstersDefeated']} · 던전 {rec['dungeonsCleared']}", inline=True)
    embed.add_field(name="착용 장비", value="\n".join(eq_lines), inline=False)

    if d["isGolem"]:
        embed.set_footer(text=f"패시브 [부동(不動)]: 상태이상·치명타 면역 · 체력/방어 +50% · 물/마공 0 고정 · 상한 Lv.{CURRENT_LEVEL_CAP}/{MAX_LEVEL}")
    else:
        embed.set_footer(text=f"방어력 공식: DEF/(DEF+{DEFENSE_CURVE_CONSTANT}) · 현재 상한 Lv.{CURRENT_LEVEL_CAP} (최대 Lv.{MAX_LEVEL})")
    return embed, None


def build_stats_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    d = compute_derived_stats(player)
    is_golem = player["classId"] == HIDDEN_CLASS["id"]
    avail = [k for k in STAT_KEYS if not (is_golem and k in ("physAtk", "magAtk"))]

    lines = []
    for k in STAT_KEYS:
        locked = is_golem and k in ("physAtk", "magAtk")
        base = 0 if locked else player["baseStats"][k]
        total = 0 if locked else d["totalStats"][k]
        diff = total - base
        detail = " (부동: 0 고정)" if locked else f" (기본 {base}{f' {diff:+d}' if diff != 0 else ''})"
        lines.append(f"**{STAT_META[k]['label']}**: `{total}`{detail} — {STAT_META[k]['desc']}")

    embed = discord.Embed(
        color=COLORS["primary"],
        title=f"스탯 분배 — 잔여 {player['statPoints']} pt",
        description="\n".join(lines) + f"\n\n방어력 감소 곡선 (`DEF/(DEF+{DEFENSE_CURVE_CONSTANT})`): 50→33.3% · 100→50.0% · 200→66.7% · 400→80.0%",
    )
    embed.add_field(name="최대 체력 / 기력", value=f"{d['maxHp']} / {d['maxStm']}", inline=True)
    embed.add_field(name="물공 / 마공", value="0 / 0 (고정)" if is_golem else f"{d['physPower']} / {d['magPower']}", inline=True)
    crit_txt = "면역" if is_golem else f"{d['critChance']}% ({d['critDamage']}%)"
    embed.add_field(
        name="피해감소 / 치명타",
        value=f"{d['damageReductionPct']}% / {crit_txt}",
        inline=True,
    )

    view = _new_view()
    view.add_item(
        discord.ui.Select(
            custom_id=_cid(player["userId"], "stat_pick", "1"),
            placeholder="투자할 스탯 선택 (+1 pt)",
            disabled=player["statPoints"] < 1,
            row=0,
            options=[
                discord.SelectOption(
                    label=f"{STAT_META[k]['label']} +1 (현재 {d['totalStats'][k]})",
                    value=k,
                    description=STAT_META[k]["desc"][:100],
                )
                for k in avail
            ],
        )
    )
    for k in avail[:5]:
        view.add_item(
            discord.ui.Button(
                custom_id=_cid(player["userId"], "stat_btn", f"{k}_3"),
                label=f"{STAT_META[k]['short']} +3",
                style=discord.ButtonStyle.secondary,
                disabled=player["statPoints"] < 3,
                row=1,
            )
        )
    return embed, view


def build_equip_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    eq_lines = []
    for s in ("weapon", "armor", "offhand", "accessory"):
        item = get_equipment_by_id((player.get("equipped") or {}).get(s))
        eq_lines.append(
            f"**{SLOT_LABELS[s]}**: {item['name']} [{item['rarity']}] — {format_equip_bonuses(item)}"
            if item
            else f"**{SLOT_LABELS[s]}**: 비어 있음"
        )

    counts: dict[str, int] = {}
    for iid in player["inventory"]:
        counts[iid] = counts.get(iid, 0) + 1
    unique_ids = list(counts.keys())

    inv_lines = []
    for iid in unique_ids[:15]:
        item = get_equipment_by_id(iid)
        if item:
            inv_lines.append(f"• {item['name']} x{counts[iid]} ({SLOT_LABELS[item['slot']]} · Lv.{item['levelReq']}) — {format_equip_bonuses(item)}")

    pot_lines = [f"• {c['name']}: {player['consumables'].get(c['id'], 0)}개" for c in CONSUMABLES]

    embed = discord.Embed(color=COLORS["primary"], title=f"{player['name']} — 장비 · 인벤토리")
    embed.add_field(name="착용 중인 장비", value="\n".join(eq_lines), inline=False)
    embed.add_field(name=f"가방 ({len(player['inventory'])}개)", value="\n".join(inv_lines) or "보유 중인 여분 장비가 없습니다.", inline=False)
    embed.add_field(name="소비 아이템", value="\n".join(pot_lines), inline=False)

    view = _new_view()
    row = 0
    if unique_ids:
        equip_opts = []
        sell_opts = []
        for iid in unique_ids[:25]:
            item = get_equipment_by_id(iid)
            if not item:
                continue
            equip_opts.append(
                discord.SelectOption(
                    label=f"{item['name']} ({SLOT_LABELS[item['slot']]} · Lv.{item['levelReq']})"[:100],
                    value=iid,
                    description=format_equip_bonuses(item)[:100],
                )
            )
            sell_opts.append(
                discord.SelectOption(
                    label=f"{item['name']} — +{round(item['price'] * 0.5)} G"[:100],
                    value=iid,
                    description=f"등급: {item['rarity']} · 보유 {counts[iid]}개",
                )
            )
        if equip_opts:
            view.add_item(discord.ui.Select(custom_id=_cid(player["userId"], "equip_item"), placeholder="가방에서 장착할 장비 선택", options=equip_opts, row=row))
            row += 1
        if sell_opts:
            view.add_item(discord.ui.Select(custom_id=_cid(player["userId"], "sell_item"), placeholder="판매할 장비 선택 (구매가의 50%)", options=sell_opts, row=row))
            row += 1

    for c in CONSUMABLES:
        cnt = player["consumables"].get(c["id"], 0)
        view.add_item(
            discord.ui.Button(
                custom_id=_cid(player["userId"], "use_pot", c["id"]),
                label=f"{c['name']} ({cnt})",
                style=discord.ButtonStyle.success,
                disabled=cnt <= 0,
                row=row,
            )
        )
    view.add_item(discord.ui.Button(custom_id=_cid(player["userId"], "unequip_all"), label="장비 해제", style=discord.ButtonStyle.secondary, row=row))
    return embed, view


def build_shop_view(player: dict[str, Any], tab: str = "weapon") -> tuple[discord.Embed, discord.ui.View]:
    is_cons = tab == "consumable"
    items = (
        CONSUMABLES
        if is_cons
        else [e for e in EQUIPMENT if (e["slot"] in ("offhand", "accessory") if tab == "sub" else e["slot"] == tab)]
    )
    desc = (
        "\n".join(f"• **{c['name']}** ({c['price']} G) — {c['description']}" for c in items)
        if is_cons
        else "\n".join(f"• **{e['name']}** [{e['rarity']}] · Lv.{e['levelReq']} · **{e['price']} G**\n  └ {format_equip_bonuses(e)}" for e in items)
    )
    embed = discord.Embed(color=COLORS["warning"], title=f"상점 — 보유 골드 {player['gold']} G", description=desc)
    view = _new_view()
    for t_key, label in (("weapon", "무기"), ("armor", "갑옷"), ("sub", "방패·장신구"), ("consumable", "물약·소모품")):
        view.add_item(
            discord.ui.Button(
                custom_id=_cid(player["userId"], "shop_tab", t_key),
                label=label,
                style=discord.ButtonStyle.primary if tab == t_key else discord.ButtonStyle.secondary,
                row=0,
            )
        )
    view.add_item(
        discord.ui.Select(
            custom_id=_cid(player["userId"], "buy_cons" if is_cons else "buy_equip"),
            placeholder="구매할 물약 선택" if is_cons else "구매할 장비 선택",
            row=1,
            options=[
                discord.SelectOption(
                    label=f"{i['name']} — {i['price']} G"[:100],
                    value=i["id"],
                    description=(i["description"] if is_cons else f"Lv.{i['levelReq']} · {format_equip_bonuses(i)}")[:100],
                )
                for i in items[:25]
            ],
        )
    )
    return embed, view


def build_skills_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View | None]:
    meta = get_class_meta(player["classId"])
    disp = get_display_class_name(player)
    skills = get_unlocked_skills(player)
    embed = discord.Embed(color=meta.get("color", COLORS["primary"]), title=f"{disp} ({meta['role']}) — 보유 스킬")
    if meta.get("passiveName"):
        embed.add_field(name=f"패시브 · {meta['passiveName']}", value=meta["passiveSummary"], inline=False)
    for idx, s in enumerate(skills, 1):
        meta_txt = f" (기력 {s['stmCost']} · 쿨 {s['cooldown']}턴)" if s.get("stmCost", 0) > 0 else ""
        embed.add_field(name=f"{idx}스킬 · {s['name']}{meta_txt}", value=s["description"], inline=False)
    return embed, None


def build_classes_view(player: dict[str, Any], preview_class_id: str | None = None) -> tuple[discord.Embed, discord.ui.View]:
    target_id = preview_class_id or player["classId"]
    meta = get_class_meta(target_id)
    bs = meta["baseStats"]
    skill_txt = "\n".join(f"• **{s['name']}** — {s['description']}" for s in meta["skills"])

    embed = discord.Embed(
        color=meta.get("color", COLORS["primary"]),
        title=f"{meta['name']} ({meta['role']}){' — 현재 직업' if target_id == player['classId'] else ''}",
        description=(
            f"{meta['description']}\n\n"
            f"기본 스탯: 물공 {bs['physAtk']} · 마공 {bs['magAtk']} · 체력 {bs['vit']} · 방어 {bs['def']} · 민첩 {bs['agi']} · 기력 {bs['stm']}"
        ),
    )
    if meta.get("passiveName"):
        embed.add_field(name=f"패시브 · {meta['passiveName']}", value=meta["passiveSummary"], inline=False)
    embed.add_field(name=f"기본 스킬 ({len(meta['skills'])}개)", value=skill_txt, inline=False)

    adv = meta.get("advancements")
    if adv and adv.get("tier2"):
        tree_lines = []
        for n2 in adv["tier2"]:
            sk_names = " · ".join(s["name"] for s in n2.get("skills", []))
            tree_lines.append(f"• **{n2['name']}** — {n2['summary']}" + (f"\n  └ 스킬(3): {sk_names}" if sk_names else ""))
        embed.add_field(name="2차 전직 트리 (Lv.20 · 각 3스킬)", value="\n".join(tree_lines), inline=False)

    opts = [
        discord.SelectOption(
            label=f"{STARTER_CLASS['name']} ({STARTER_CLASS['role']})",
            value=STARTER_CLASS["id"],
            description="휘두르기 · 응급 처치 · 전력 찌르기 (히든 골렘 조건)",
            default=(target_id == STARTER_CLASS["id"]),
        )
    ]
    for c in CLASSES:
        opts.append(
            discord.SelectOption(
                label=f"{c['name']} ({c['role']})",
                value=c["id"],
                description=c["description"][:90],
                default=(target_id == c["id"]),
            )
        )

    embed.set_footer(text=f"0차 모험가 → Lv.{ADVANCEMENT_LEVELS['tier1']} /전직으로 1차 전직 → Lv.{ADVANCEMENT_LEVELS['tier2']}에 2차 전직 (상한 Lv.{CURRENT_LEVEL_CAP}/{MAX_LEVEL})")
    view = _new_view()
    view.add_item(discord.ui.Select(custom_id=_cid(player["userId"], "preview_class"), placeholder="직업과 진화 트리 둘러보기", options=opts, row=0))
    return embed, view


def build_advancement_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    cls = get_class_meta(player["classId"])
    golem_owner = get_hidden_owner("golem")
    embed = discord.Embed(color=COLORS["hidden"], title=f"{get_display_class_name(player)} — 전직 & 히든 직업 현황 (Lv.{player['level']})")
    view = _new_view()

    if player["classId"] == STARTER_CLASS["id"]:
        req_t1 = ADVANCEMENT_LEVELS["tier1"]
        unlocked_t1 = player["level"] >= req_t1
        t1_lines = []
        for c in CLASSES:
            sk_names = " · ".join(s["name"] for s in c["skills"])
            t1_lines.append(f"• **{c['name']}** ({c['role']})\n  └ 스킬(3): {sk_names}")
        embed.add_field(
            name="현재: 0차 기본 직업 [모험가]",
            value=(
                f"Lv.{req_t1} 달성 시 아래 4대 1차 직업 중 하나로 전직할 수 있습니다.\n"
                "모험가 상태로 Lv.20 [잊혀진 골렘]을 처치하면 전 서버 유일 히든 직업 [골렘]에 도전할 수 있습니다."
            ),
            inline=False,
        )
        embed.add_field(
            name=f"1차 전직 (요구 Lv.{req_t1} · {'가능' if unlocked_t1 else '미달'})",
            value="\n".join(t1_lines)[:1024],
            inline=False,
        )
        for c in CLASSES:
            view.add_item(
                discord.ui.Button(
                    custom_id=_cid(player["userId"], "advance_t1", c["id"]),
                    label=f"1차: {c['name']}",
                    style=discord.ButtonStyle.success,
                    disabled=not unlocked_t1,
                    row=0,
                )
            )
    elif player["classId"] != HIDDEN_CLASS["id"] and cls.get("advancements"):
        adv = cls["advancements"]
        t2_chosen = player.get("advancementTier2")
        t3_chosen = player.get("advancementTier3")
        row = 0

        cur_sk = " · ".join(s["name"] for s in cls["skills"])
        embed.add_field(
            name=f"현재 1차 직업 · {cls['name']} ({cls['role']})",
            value=f"기본 스킬(3): {cur_sk}" + (" *(2차 전직 시 2차 전용 3스킬로 교체됨)*" if not t2_chosen else " *(2차 전용 3스킬 적용 중)*"),
            inline=False,
        )

        for tier_num, key, req_lv, chosen_id in (
            (2, "tier2", ADVANCEMENT_LEVELS["tier2"], t2_chosen),
            (3, "tier3", ADVANCEMENT_LEVELS["tier3"], t3_chosen),
        ):
            nodes = adv.get(key) or []
            unlocked = player["level"] >= req_lv
            lines = []
            for n in nodes:
                is_cur = chosen_id == n["id"]
                tag = " [적용됨]" if is_cur else ""
                bonus_txt = " · ".join(f"{STAT_META[k]['short']}{v:+d}" for k, v in (n.get("statBonus") or {}).items() if v)
                sk_names = " · ".join(s["name"] for s in n.get("skills", []))
                lines.append(
                    f"{'▶ ' if is_cur else '• '}**{n['name']}**{tag}\n  └ {n['summary']}"
                    + (f"\n  └ 스킬(3): {sk_names}" if sk_names else "")
                    + (f"\n  └ 스탯: {bonus_txt}" if bonus_txt else "")
                )

            embed.add_field(
                name=f"{tier_num}차 전직 (요구 Lv.{req_lv} · {'가능' if unlocked else '미달'})",
                value="\n".join(lines)[:1024],
                inline=False,
            )

            can_pick = unlocked and not chosen_id
            if can_pick and nodes and row < 5:
                for n in nodes[:5]:
                    view.add_item(
                        discord.ui.Button(
                            custom_id=_cid(player["userId"], "advance", f"{tier_num}_{n['id']}"),
                            label=f"{tier_num}차: {n['name']}"[:80],
                            style=discord.ButtonStyle.success,
                            row=row,
                        )
                    )
                row += 1

    embed.add_field(
        name=f"전 서버 유일 히든 직업 · {HIDDEN_CLASS['name']}",
        value=(
            f"현재 소유자: **{golem_owner['name']}** (전 서버 1명 선점 완료)"
            if golem_owner
            else f"미획득 — 조건: {HIDDEN_CLASS['unlockConditionLabel']}"
        ),
        inline=False,
    )
    if player["classId"] == HIDDEN_CLASS["id"]:
        embed.add_field(name=f"패시브 · {HIDDEN_CLASS['passiveName']}", value=HIDDEN_CLASS["passiveSummary"], inline=False)

    return embed, view


def build_hunt_picker_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    lines = [
        f"• **{m['name']}** ({m['levelRange']}) — HP {m['hp']} · 물공 {m['physPower']} · 방어 {m['def']}({calc_damage_reduction(m['def']) * 100:.0f}%) · 민첩 {m['agi']} · 보상 {m['expReward']}EXP/{m['goldReward']}G"
        for m in MONSTERS
    ]
    embed = discord.Embed(color=COLORS["danger"], title="사냥터 몬스터 선택", description="\n".join(lines))
    view = _new_view()
    view.add_item(
        discord.ui.Select(
            custom_id=_cid(player["userId"], "start_hunt"),
            placeholder="전투할 몬스터 선택",
            options=[
                discord.SelectOption(
                    label=f"{m['name']} ({m['levelRange']})",
                    value=m["id"],
                    description=f"{m['region']} · HP {m['hp']} · {m['expReward']}EXP/{m['goldReward']}G"[:100],
                )
                for m in MONSTERS
            ],
        )
    )
    return embed, view


def _add_skill_buttons(
    view: discord.ui.View,
    custom_prefix: str,
    ally: dict[str, Any],
    player: dict[str, Any],
    *,
    living_enemy_count: int = 1,
    target_cid: str | None = None,
    include_flee_cid: str | None = None,
) -> None:
    """버튼 위주 턴제 전투 UI: 기본 공격 + 방어 + 모든 해금 스킬(최대 2행) + 물약/타겟/도망."""
    skills = [s for s in (ally.get("skills") or []) if s][:8]
    # 행 0: 기본 공격 + 방어 + 스킬 0..2 (최대 5개)
    view.add_item(discord.ui.Button(custom_id=f"{custom_prefix}attack", label="기본 공격 (+6)", style=discord.ButtonStyle.primary, row=0))
    view.add_item(discord.ui.Button(custom_id=f"{custom_prefix}guard", label="방어 (-40%·+12)", style=discord.ButtonStyle.secondary, row=0))
    for i, sk in enumerate(skills):
        row = 0 if i < 3 else 1
        cd = ally["cooldowns"].get(sk["id"], 0)
        is_tbd = sk.get("kind") == "tbd" or sk.get("disabled")
        disabled = is_tbd or cd > 0 or ally["stm"] < sk.get("stmCost", 0)
        stored_tag = f"[{ally['storedOffenseDamage']}]" if sk.get("kind") == "golem_offense" and ally.get("storedOffenseDamage", 0) > 0 else ""
        label = sk["name"] if is_tbd else f"{sk['name']}{stored_tag} ({sk.get('stmCost', 0)}{f'·{cd}T' if cd > 0 else ''})"
        view.add_item(
            discord.ui.Button(
                custom_id=f"{custom_prefix}skill_{sk['id']}",
                label=label[:80],
                style=discord.ButtonStyle.secondary,
                disabled=disabled,
                row=row,
            )
        )

    pot_row = 2 if len(skills) > 3 else 1
    for item_id, label in (
        ("pot_hp_small", "하급 HP물약"),
        ("pot_hp_mid", "중급 HP물약"),
        ("pot_stm_small", "기력 물약"),
    ):
        cnt = player["consumables"].get(item_id, 0)
        view.add_item(
            discord.ui.Button(
                custom_id=f"{custom_prefix}item_{item_id}",
                label=f"{label} ({cnt})",
                style=discord.ButtonStyle.success if "hp" in item_id else discord.ButtonStyle.secondary,
                disabled=cnt <= 0,
                row=pot_row,
            )
        )
    if target_cid:
        view.add_item(
            discord.ui.Button(
                custom_id=target_cid,
                label="대상 변경",
                style=discord.ButtonStyle.primary,
                disabled=living_enemy_count <= 1,
                row=pot_row,
            )
        )
    if include_flee_cid:
        view.add_item(discord.ui.Button(custom_id=include_flee_cid, label="도망", style=discord.ButtonStyle.danger, row=pot_row))


def build_party_action_picker_view(session: dict[str, Any], ally: dict[str, Any], player: dict[str, Any]) -> discord.ui.View:
    view = _new_view()
    living_cnt = sum(1 for e in session["enemies"] if e["hp"] > 0)
    _add_skill_buttons(
        view,
        f"ptc:{session['id']}:act:",
        ally,
        player,
        living_enemy_count=living_cnt,
        target_cid=f"ptc:{session['id']}:target",
    )
    return view


def build_combat_view(session: dict[str, Any], player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    is_dungeon = session["mode"] == "dungeon"
    is_multi = is_dungeon and len(session.get("participantIds") or []) >= 2
    hero = next((a for a in session["allies"] if a.get("userId") == str(player["userId"])), session["allies"][0])
    selected = get_selected_target(session, player["userId"])
    living_cnt = sum(1 for e in session["enemies"] if e["hp"] > 0)
    title = (
        f"{get_dungeon_by_id(session['dungeonId'])['name']} ({session['stageIndex'] + 1}/{session['totalStages']} 구간) · 턴 {session['turn']}"
        if is_dungeon
        else f"{session['enemies'][0]['name']} 전투 · 턴 {session['turn']}"
    )

    ally_lines = []
    for a in session["allies"]:
        tags = [
            "방어" if a.get("guardTurns", 0) > 0 else None,
            "도발" if a.get("tauntTurns", 0) > 0 else None,
            "스턴" if a.get("stunTurns", 0) > 0 else None,
            f"버프{a['buffTurns']}T" if a.get("buffTurns", 0) > 0 else None,
            "카운터" if a.get("reflectTurns", 0) > 0 else None,
            f"피감{a['dmgReducePct']}%" if a.get("dmgReduceTurns", 0) > 0 else None,
            f"저장:{a['storedOffenseDamage']}" if a.get("storedOffenseDamage", 0) > 0 else None,
        ]
        tag_str = " · ".join(t for t in tags if t)
        ready = (
            (" [선택완료]" if session["pendingActions"].get(a["userId"]) else " [대기중]")
            if is_multi and not a.get("isBot") and a["hp"] > 0
            else ""
        )
        dead = a["hp"] <= 0
        sh = f" [+{a['shield']}]" if a.get("shield", 0) > 0 else ""
        ally_lines.append(
            f"{'~~' if dead else ''}**{a['name']}**{sh}{f' [{tag_str}]' if tag_str else ''}{'~~ (전투불능)' if dead else ''}{ready}\n"
            f"HP {bar(a['hp'], a['maxHp'], 8)} {a['hp']}/{a['maxHp']} · 기력 {a['stm']}/{a['maxStm']}"
        )

    enemy_lines = []
    for e in session["enemies"]:
        etags = [
            "스턴" if e.get("stunTurns", 0) > 0 else None,
            f"방깎-{e['defDownPct']}%" if e.get("defDownTurns", 0) > 0 else None,
            f"공깎-{e['atkDownPct']}%" if e.get("atkDownTurns", 0) > 0 else None,
            f"중독{e['poisonTurns']}T" if e.get("poisonTurns", 0) > 0 else None,
        ]
        etag_str = " · ".join(t for t in etags if t)
        dead = e["hp"] <= 0
        t_mark = " ◀ 타겟" if (not dead and not is_multi and selected and selected["id"] == e["id"]) else ""
        intent = e.get("nextIntent")
        intent_line = ""
        if not dead and intent:
            aoe_txt = " · 광역" if intent.get("aoe") else ""
            stun_txt = " · 스턴주의" if intent.get("stunChance", 0) > 0 else ""
            intent_line = f"\n└ 예고: `{intent['name']}` ({'마법' if intent['damageType'] == 'magical' else '물리'}{aoe_txt}{stun_txt})"
        enemy_lines.append(
            f"{'~~' if dead else ''}**{e['name']}** (방어 {e['def']} · 민첩 {e['agi']}){f' [{etag_str}]' if etag_str else ''}{'~~ (처치)' if dead else ''}{t_mark}\n"
            f"HP {bar(e['hp'], e['maxHp'], 8)} {e['hp']}/{e['maxHp']}{intent_line}"
        )

    # 행동순 미리보기
    order_ids = resolve_turn_order(session["allies"], session["enemies"])
    unit_map = {u["id"]: u["name"].split(" (")[0] for u in [*session["allies"], *session["enemies"]]}
    order_txt = " → ".join(unit_map[uid] for uid in order_ids[:6])

    embed = discord.Embed(color=COLORS["warning"], title=title, description=f"**다음 행동순**: {order_txt}")
    embed.add_field(name="아군", value="\n".join(ally_lines)[:1024], inline=True)
    embed.add_field(name="적", value="\n".join(enemy_lines)[:1024], inline=True)
    embed.add_field(name="최근 전투 로그", value="```\n" + "\n".join(session["logs"][-8:]) + "\n```", inline=False)
    embed.set_footer(
        text="전원 행동 선택 시 턴 자동 진행 · 파티장 강제 진행 가능"
        if is_multi
        else "방어 시 피해 -40% & 기력 +12 · 발도참/방패 돌파는 무조건 선공"
    )

    view = _new_view()
    if is_multi:
        view.add_item(discord.ui.Button(custom_id=f"ptc:{session['id']}:open", label="내 행동 선택", style=discord.ButtonStyle.primary))
        view.add_item(discord.ui.Button(custom_id=f"ptc:{session['id']}:force", label="턴 강제 진행 (파티장)", style=discord.ButtonStyle.secondary))
        view.add_item(discord.ui.Button(custom_id=f"ptc:{session['id']}:flee", label="파티 포기 (파티장)", style=discord.ButtonStyle.danger))
        return embed, view

    _add_skill_buttons(
        view,
        _cid(player["userId"], "cbt", ""),
        hero,
        player,
        living_enemy_count=living_cnt,
        target_cid=_cid(player["userId"], "cbt", "target"),
        include_flee_cid=_cid(player["userId"], "cbt", "flee"),
    )
    return embed, view


def build_result_view(result: dict[str, Any], player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View | None]:
    status = result["status"]
    if status == "fled":
        return discord.Embed(color=COLORS["neutral"], title="전투 이탈", description="안전한 곳으로 도망쳤습니다."), None
    if status == "defeat":
        return (
            discord.Embed(
                color=COLORS["danger"],
                title="전투 패배",
                description="```\n" + "\n".join(result["logs"][-5:]) + "\n```\n마을로 귀환해 체력과 기력 일부가 회복되었습니다.",
            ),
            None,
        )

    r = result["rewards"]
    title = f"{get_dungeon_by_id(r['dungeonId'])['name']} 클리어!" if r.get("dungeonId") else "전투 승리!"
    embed = discord.Embed(
        color=COLORS["hidden"] if r.get("unlockedHidden") else COLORS["success"],
        title=title,
        description="```\n" + "\n".join(result["logs"][-6:]) + "\n```",
    )
    embed.add_field(name="획득 경험치", value=f"+{r['exp']} EXP", inline=True)
    embed.add_field(name="획득 골드", value=f"+{r['gold']} G", inline=True)
    lv_extra = f" (+{r['levelsGained']} UP · 스탯 +{r['levelsGained'] * 3})" if r.get("levelsGained", 0) > 0 else ""
    embed.add_field(name="현재 레벨", value=f"Lv.{player['level']}{lv_extra}", inline=True)
    if r.get("dropNames"):
        embed.add_field(name="전리품 드롭", value=", ".join(r["dropNames"]), inline=False)
    if r.get("unlockedHidden"):
        embed.add_field(
            name="전 서버 유일 히든 직업 [골렘] 획득!",
            value=(
                "축하합니다! 모험가로 [잊혀진 골렘]을 쓰러뜨려 전 서버 유일 히든 직업 **[골렘]**을 획득했습니다.\n"
                f"패시브 [부동(不動)] 적용 · 사라진 물/마공 스탯 **+{r['refundedStats']} pt**가 자유 분배 포인트로 환급되었습니다!"
            ),
            inline=False,
        )
    if r.get("dungeonId") and r.get("participantCount", 1) >= 2:
        embed.add_field(
            name="파티 보상 지급",
            value=f"참여 유저 **{r['participantCount']}명** 전원에게 경험치·골드·전리품이 지급되었습니다.",
            inline=False,
        )

    if r.get("dungeonId"):
        return embed, None
    view = _new_view()
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(player["userId"], "rehunt", r.get("monsterId") or "slime"),
            label="같은 몬스터 재도전",
            style=discord.ButtonStyle.danger,
        )
    )
    return embed, view


def build_dungeon_picker_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    desc = "\n\n".join(
        f"• **{d['name']}** ({d['levelRange']} · {len(d['stages'])}개 구간)\n  └ {d['description']} (+{d['clearExpBonus']}EXP / +{d['clearGoldBonus']}G)"
        for d in DUNGEONS
    )
    embed = discord.Embed(color=COLORS["success"], title="파티 던전 선택 (최대 4인)", description=desc)
    view = _new_view()
    view.add_item(
        discord.ui.Select(
            custom_id=_cid(player["userId"], "dungeon_open"),
            placeholder="모집할 파티 던전 선택",
            options=[
                discord.SelectOption(
                    label=f"{d['name']} ({d['levelRange']})",
                    value=d["id"],
                    description=f"{len(d['stages'])}개 구간 · 보너스 {d['clearExpBonus']}EXP / {d['clearGoldBonus']}G",
                )
                for d in DUNGEONS
            ],
        )
    )
    return embed, view


def build_dungeon_lobby_view(room: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    dungeon = get_dungeon_by_id(room["dungeonId"])
    assert dungeon is not None
    h_lines = [f"• {m['name']} ({get_class_meta(m['classId'])['name']})" for m in room["humanMembers"]]
    a_lines = [f"• {PARTY_BOT_NAMES.get(cid, cid)} [AI]" for cid in room["aiClasses"]]
    total = len(h_lines) + len(a_lines)

    embed = discord.Embed(
        color=COLORS["success"],
        title=f"파티 모집 — {dungeon['name']} ({dungeon['levelRange']})",
        description=dungeon["description"],
    )
    embed.add_field(
        name=f"파티 인원 ({total}/{dungeon['maxPartySize']})",
        value="\n".join([*h_lines, *a_lines]) or "인원 없음",
        inline=False,
    )
    view = _new_view()
    view.add_item(discord.ui.Button(custom_id=f"pt:{room['id']}:join", label="파티 참가", style=discord.ButtonStyle.primary, disabled=total >= dungeon["maxPartySize"]))
    view.add_item(discord.ui.Button(custom_id=f"pt:{room['id']}:leave", label="나가기", style=discord.ButtonStyle.secondary))
    view.add_item(discord.ui.Button(custom_id=f"pt:{room['id']}:fill_ai", label="AI 채우기", style=discord.ButtonStyle.secondary, disabled=total >= dungeon["maxPartySize"]))
    view.add_item(discord.ui.Button(custom_id=f"pt:{room['id']}:start", label="출발", style=discord.ButtonStyle.success))
    view.add_item(discord.ui.Button(custom_id=f"pt:{room['id']}:disband", label="해산", style=discord.ButtonStyle.danger))
    return embed, view


def build_leaderboard_view(all_players: list[dict[str, Any]]) -> tuple[discord.Embed, discord.ui.View | None]:
    ranked = sorted(all_players, key=lambda p: (p["level"], compute_derived_stats(p)["combatPower"]), reverse=True)[:10]
    desc = "\n".join(
        f"`{i + 1:02d}.` **{p['name']}** — Lv.{p['level']} {get_display_class_name(p)} · 전투력 {compute_derived_stats(p)['combatPower']} · 처치 {p['statsRecord']['monstersDefeated']}"
        for i, p in enumerate(ranked)
    ) or "아직 등록된 모험가가 없습니다."
    return discord.Embed(color=COLORS["primary"], title="서버 모험가 랭킹 (상위 10명)", description=desc), None


def build_help_embed() -> discord.Embed:
    embed = discord.Embed(color=COLORS["primary"], title="에테르 연대기 — 명령어 안내")
    embed.add_field(name="계정 · 기본", value="`/시작` 모험가 생성 (슬롯 1~2)\n`/슬롯` 캐릭터 슬롯 전환\n`/상태` · `/휴식` · `/출석`", inline=True)
    embed.add_field(name="성장 · 장비", value="`/스탯` 6종 스탯 분배\n`/장비` 장착·판매·물약\n`/상점` 장비·물약 구매", inline=True)
    embed.add_field(name="직업 · 전투", value="`/직업` · `/스킬` · `/전직` · `/히든`\n`/사냥` (Lv.1~20 몬스터)\n`/던전` (최대 4인) · `/랭킹`", inline=False)
    embed.set_footer(text=f"계정당 2슬롯 · 4대 기본 직업 · 최대 Lv.{MAX_LEVEL} (현재 상한 Lv.{CURRENT_LEVEL_CAP}) · 히든 직업: 골렘")
    return embed
