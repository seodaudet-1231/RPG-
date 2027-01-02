"""FANTASY — Discord Embed & UI View 빌더 (discord.py v2).

통합 허브 버튼 없음 — 각 명령어가 전용 임베드와 조작 버튼/드롭다운을 제공합니다.
"""

from __future__ import annotations

from typing import Any

import discord

from .combat import get_selected_target
from .formulas import (
    bar,
    can_afford_materials,
    can_equip_item,
    compute_derived_stats,
    format_bonus_dict,
    format_equip_bonuses,
    format_material_cost,
    get_display_class_name,
    get_enhance_flat_label,
    get_engraving_slot_count,
    get_player_engravings,
    get_slot_enhance_level,
    get_stat_reset_cost,
    get_unlocked_skills,
    resolve_turn_order,
)
from .game_data import (
    ADVANCEMENT_LEVELS,
    CLASS_RARITY_LABELS,
    CLASSES,
    COLORS,
    CONSUMABLES,
    CRAFT_RECIPES,
    CURRENT_LEVEL_CAP,
    DUNGEONS,
    ENHANCE_LEVEL_PCT_PER_STEP,
    ENHANCE_TABLE,
    ENGRAVING_LEVEL_STEP,
    ENGRAVINGS,
    EQUIP_SLOTS,
    EQUIPMENT,
    MATERIALS,
    MAX_ENGRAVING_SLOTS,
    MAX_ENHANCE_LEVEL,
    MAX_LEVEL,
    MONSTERS,
    PARTY_BOT_NAMES,
    SLOT_LABELS,
    SPIRIT_CONTRACT_GOLD_COST,
    SPIRIT_ELEMENTS,
    SPIRIT_GRADES,
    SPIRIT_MAX_LEVEL,
    STARTER_CLASS,
    STAT_KEYS,
    STAT_META,
    format_item_name,
    get_class_meta,
    get_class_rarity,
    get_dungeon_by_id,
    get_engraving_by_id,
    get_equipment_by_id,
    get_equipment_set_by_id,
    get_material_by_id,
    is_hidden_class,
    is_rare_class,
    split_item_ref,
)
from .spirits import (
    compute_spirit_power,
    format_spirit_badge,
    format_spirit_line,
    get_spirit_slot_multiplier,
    spirit_train_cost,
)


def _cid(owner_id: str | int, action: str, param: str = "") -> str:
    return f"rpg:{owner_id}:{action}:{param}" if param else f"rpg:{owner_id}:{action}"


def _new_view() -> discord.ui.View:
    # 라우팅은 Bot.on_interaction에서 custom_id로 일괄 처리하므로 View 캐시는 자동 만료시켜 메모리 누수 방지
    return discord.ui.View(timeout=180)


def build_slot_view(user_id: str | int, account: dict[str, Any] | None) -> tuple[discord.Embed, discord.ui.View]:
    embed = discord.Embed(
        color=COLORS["info"],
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
                name=f"슬롯 {idx + 1}{mark}",
                value=f"**{p['name']}** · Lv.{p['level']} {get_display_class_name(p)}\nHP {p['hp']}/{d['maxHp']}\n기력 {p['stm']}/{d['maxStm']}\n골드 {p['gold']:,} G",
                inline=False,
            )
            view.add_item(
                discord.ui.Button(
                    custom_id=_cid(user_id, "slot_switch", str(idx)),
                    label=f"슬롯 {idx + 1} (현재)" if active_slot == idx else f"슬롯 {idx + 1} 선택",
                    style=discord.ButtonStyle.primary if active_slot == idx else discord.ButtonStyle.secondary,
                    disabled=(active_slot == idx),
                    row=0,
                )
            )
            view.add_item(
                discord.ui.Button(
                    custom_id=_cid(user_id, "slot_delete_ask", str(idx)),
                    label=f"슬롯 {idx + 1} 삭제",
                    style=discord.ButtonStyle.danger,
                    row=1,
                )
            )

    embed.set_footer(text="직업 초기화는 불가능하며, 캐릭터를 삭제하면 빈 슬롯에서 새로 시작할 수 있습니다.")
    return embed, view


def build_slot_delete_confirm_view(user_id: str | int, slot_index: int, player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    embed = discord.Embed(
        color=COLORS["danger"],
        title=f"슬롯 {slot_index + 1} 캐릭터 영구 삭제 확인",
        description=(
            f"**{player['name']}** (Lv.{player['level']} · {get_display_class_name(player)} · {player['gold']:,} G)\n\n"
            "삭제한 캐릭터와 장비, 골드, 각인, 전적은 **복구할 수 없습니다**.\n"
            "정말로 영구 삭제하시겠습니까?"
        ),
    )
    view = _new_view()
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(user_id, "slot_delete_confirm", str(slot_index)),
            label="영구 삭제",
            style=discord.ButtonStyle.danger,
        )
    )
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(user_id, "slot_delete_cancel"),
            label="취소",
            style=discord.ButtonStyle.secondary,
        )
    )
    return embed, view


def build_status_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View | None]:
    d = compute_derived_stats(player)
    meta = get_class_meta(player["classId"])
    disp = get_display_class_name(player)
    eq_lines = []
    for slot in EQUIP_SLOTS:
        item_ref = (player.get("equipped") or {}).get(slot)
        item = get_equipment_by_id(item_ref)
        _, enh = split_item_ref(item_ref)
        enh_tag = f" `+{enh}`" if item and enh > 0 else ""
        if item:
            set_tag = ""
            if item.get("setId"):
                sdef = get_equipment_set_by_id(item["setId"])
                if sdef:
                    set_tag = f"\n  └ [{sdef['name']} 세트]"
            eq_lines.append(f"**{SLOT_LABELS[slot]}**: {item['name']}{enh_tag} ({item['rarity']}){set_tag}")
        else:
            eq_lines.append(f"**{SLOT_LABELS[slot]}**: 비어 있음")

    is_capped = player["level"] >= CURRENT_LEVEL_CAP
    exp_line = (
        f"EXP  {'█' * 10}\nMAX (상한 Lv.{CURRENT_LEVEL_CAP}/{MAX_LEVEL})"
        if is_capped
        else f"EXP  {bar(player['exp'], player['expToNext'], 10)}\n     {player['exp']}/{player['expToNext']}"
    )
    rarity = get_class_rarity(player["classId"])
    rarity_badge = f"[{CLASS_RARITY_LABELS[rarity]}] " if rarity in ("rare", "hidden") else ""
    embed = discord.Embed(
        color=COLORS["primary"],
        title=f"[슬롯 {player.get('slotIndex', 0) + 1}] {player['name']}",
        description=(
            f"**Lv.{player['level']} {rarity_badge}{disp}**\n"
            "```\n"
            f"HP   {bar(player['hp'], d['maxHp'], 10)}\n     {player['hp']}/{d['maxHp']}\n"
            f"기력 {bar(player['stm'], d['maxStm'], 10)}\n     {player['stm']}/{d['maxStm']}\n"
            f"{exp_line}\n"
            "```"
        ),
    )
    rec = player["statsRecord"]
    embed.add_field(
        name="전투 능력치",
        value=(
            f"물공 **{d['physPower']}** / 마공 **{d['magPower']}**\n"
            f"방어 **{d['defense']}** (피해감소 {d['damageReductionPct']}%)\n"
            f"선공 **{d['initiative']}**\n"
            f"치명타 **{d['critChance']}%** ({d['critDamage']}%)"
        ),
        inline=False,
    )
    embed.add_field(
        name="재화 · 전적",
        value=(
            f"골드 **{player['gold']:,} G** · 잔여 스탯 **{player['statPoints']} pt**\n"
            f"처치 **{rec['monstersDefeated']}** · 던전 **{rec['dungeonsCleared']}**\n"
            f"대결 **{rec.get('pvpWins', 0)}승 {rec.get('pvpLosses', 0)}패**"
        ),
        inline=False,
    )
    embed.add_field(name="착용 장비", value="\n".join(eq_lines), inline=False)

    if d.get("activeSets"):
        set_lines = [
            f"• **{st['name']}** ({st['count']}피스 · {st['tier']}세트)\n  └ {format_bonus_dict(st['bonuses'])}"
            for st in d["activeSets"]
        ]
        embed.add_field(name="세트 효과", value="\n".join(set_lines), inline=False)

    engraved = get_player_engravings(player)
    if engraved:
        eng_txt = "\n".join(f"• **{e['name']}**" for e in engraved)
        embed.add_field(name=f"각인 ({len(engraved)}/{get_engraving_slot_count(player['level'])})", value=eng_txt, inline=False)

    if player.get("classId") == "predator":
        p_stacks = max(0, int((player.get("statsRecord") or {}).get("predatorStacks", 0)))
        bonus_pct = round(p_stacks * 0.1, 1)
        embed.add_field(
            name="포식 스택 (끝없는 포식)",
            value=f"**{p_stacks}** (상한 없음)\n└ 물공/최대 체력 **+{bonus_pct:g}%**",
            inline=False,
        )
    elif player.get("classId") == "brawler":
        rec = player.get("statsRecord") or {}
        b_stacks = min(150, max(0, int(rec.get("brawlerStacks", 0))))
        b_kills = max(b_stacks * 5, int(rec.get("brawlerUnarmedKills", 0)))
        prog = f" · 다음 스택 {b_kills % 5}/5" if b_stacks < 150 else " · 최대 도달"
        embed.add_field(
            name="단련 스택 (단련)",
            value=f"**{b_stacks}/150** (맨손 5마리 처치 시 +1{prog})\n└ 물공 **+{round(b_stacks * 0.2, 1):g}%** · 체력 **+{round(b_stacks * 0.15, 1):g}%** · 방어 **+{round(b_stacks * 0.5, 1):g}**",
            inline=False,
        )
    elif player.get("classId") == "spiritist":
        max_slots = int(player.get("spiritMaxSlots", 1) or 1)
        mult = get_spirit_slot_multiplier(max_slots)
        spirits = player.get("spirits") or []
        if spirits:
            sp_lines = [format_spirit_badge(sp) + f" Lv.{sp.get('level', 1)} (x{compute_spirit_power(sp, max_slots):.2f})" for sp in spirits]
            sp_txt = "\n".join(sp_lines)[:900]
        else:
            sp_txt = "아직 계약한 정령이 없습니다. (`/정령`으로 계약)"
        embed.add_field(
            name=f"계약 정령 ({len(spirits)}/{max_slots} · 위력 x{mult:g})",
            value=sp_txt,
            inline=False,
        )

    footer_extra = " · 골렘: 기력→체력 전환" if player.get("classId") == "golem" else ""
    embed.set_footer(text=f"상한 Lv.{CURRENT_LEVEL_CAP}/{MAX_LEVEL} · 각인 Lv.{ENGRAVING_LEVEL_STEP}마다 해금{footer_extra}")
    if player.get("classId") == "spiritist":
        view = _new_view()
        view.add_item(
            discord.ui.Button(
                custom_id=_cid(player["userId"], "open_spirits"),
                label="정령의 서 열기",
                style=discord.ButtonStyle.primary,
            )
        )
        return embed, view
    return embed, None


def build_rest_embed(before_hp: int, before_stm: int, max_hp: int, max_stm: int) -> discord.Embed:
    hp_gain = max(0, max_hp - before_hp)
    stm_gain = max(0, max_stm - before_stm)
    if hp_gain == 0 and stm_gain == 0:
        return discord.Embed(
            color=COLORS["neutral"],
            title="휴식",
            description=f"이미 체력과 기력이 가득 차 있습니다. (HP {max_hp}/{max_hp} · 기력 {max_stm}/{max_stm})",
        )
    return discord.Embed(
        color=COLORS["success"],
        title="휴식 완료",
        description=(
            f"HP: **{before_hp} → {max_hp}** (+{hp_gain})\n"
            f"기력: **{before_stm} → {max_stm}** (+{stm_gain})"
        ),
    )


def build_stats_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    d = compute_derived_stats(player)
    avail = [k for k in STAT_KEYS if k not in ("physAtk", "magAtk", "stm")] if player.get("classId") == "golem" else list(STAT_KEYS)

    lines = []
    for k in STAT_KEYS:
        base = player["baseStats"][k]
        total = d["totalStats"][k]
        diff = total - base
        detail = f" (기본 {base}{f' {diff:+d}' if diff != 0 else ''})"
        lines.append(f"**{STAT_META[k]['label']}**: `{total}`{detail}\n└ {STAT_META[k]['desc']}")

    embed = discord.Embed(
        color=COLORS["info"],
        title=f"스탯 분배 — 잔여 {player['statPoints']} pt",
        description="\n".join(lines),
    )
    embed.add_field(
        name="적용 능력치",
        value=(
            f"최대 체력 **{d['maxHp']}** / 기력 **{d['maxStm']}**\n"
            f"물공 **{d['physPower']}** / 마공 **{d['magPower']}**\n"
            f"피해감소 **{d['damageReductionPct']}%**\n"
            f"치명타 **{d['critChance']}%** ({d['critDamage']}%)"
        ),
        inline=False,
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
    for idx, k in enumerate(avail):
        view.add_item(
            discord.ui.Button(
                custom_id=_cid(player["userId"], "stat_btn", f"{k}_3"),
                label=f"{STAT_META[k]['short']} +3",
                style=discord.ButtonStyle.secondary,
                disabled=player["statPoints"] < 3,
                row=1 if idx < 3 else 2,
            )
        )
    reset_cost = get_stat_reset_cost(player)
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(player["userId"], "stat_reset_ask"),
            label=f"스탯 초기화 ({reset_cost:,} G)",
            style=discord.ButtonStyle.danger,
            disabled=int(player.get("gold", 0)) < reset_cost,
            row=3,
        )
    )
    embed.set_footer(text=f"스탯 초기화 비용: 레벨 × 500 G (현재 {reset_cost:,} G · 보유 {int(player.get('gold', 0)):,} G) · 직업 초기화 불가")
    return embed, view


def build_stat_reset_confirm_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    cost = get_stat_reset_cost(player)
    embed = discord.Embed(
        color=COLORS["warning"],
        title="스탯 초기화 확인",
        description=(
            f"**{cost:,} G**를 지불하고 투자한 스탯을 모두 초기화하시겠습니까?\n"
            f"• 보유 골드: **{int(player.get('gold', 0)):,} G** → **{int(player.get('gold', 0)) - cost:,} G**\n"
            "• 현재 직업과 전직·각인은 유지되며 직업 초기화는 불가능합니다."
        ),
    )
    view = _new_view()
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(player["userId"], "stat_reset_confirm"),
            label=f"초기화 확정 (-{cost:,} G)",
            style=discord.ButtonStyle.danger,
        )
    )
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(player["userId"], "stat_reset_cancel"),
            label="취소",
            style=discord.ButtonStyle.secondary,
        )
    )
    return embed, view


def build_equip_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    d = compute_derived_stats(player)
    eq_lines = []
    for s in EQUIP_SLOTS:
        item_ref = (player.get("equipped") or {}).get(s)
        item = get_equipment_by_id(item_ref)
        _, enh = split_item_ref(item_ref)
        enh_tag = f" `+{enh}`" if item and enh > 0 else ""
        if item:
            s_tag = ""
            if item.get("setId"):
                sdef = get_equipment_set_by_id(item["setId"])
                if sdef:
                    s_tag = f" ({sdef['name']})"
            eq_lines.append(f"**{SLOT_LABELS[s]}**: {item['name']}{enh_tag} [{item['rarity']}]{s_tag}\n└ {format_equip_bonuses(item, enh)}")
        else:
            eq_lines.append(f"**{SLOT_LABELS[s]}**: 비어 있음")

    counts: dict[str, int] = {}
    for iid in player["inventory"]:
        counts[iid] = counts.get(iid, 0) + 1
    lock_counts: dict[str, int] = {}
    for lid in player.get("lockedItems") or []:
        lock_counts[lid] = lock_counts.get(lid, 0) + 1
    unique_ids = list(counts.keys())

    inv_lines = []
    for iid in unique_ids[:15]:
        item = get_equipment_by_id(iid)
        _, enh = split_item_ref(iid)
        if item:
            b_tag = " [보스전용]" if item.get("bossOnly") else ""
            lc = min(counts[iid], lock_counts.get(iid, 0))
            l_tag = f" 🔒" if lc > 0 and counts[iid] == 1 else (f" 🔒({lc})" if lc > 0 else "")
            inv_lines.append(
                f"• **{format_item_name(item, enh)}**{b_tag}{l_tag} x{counts[iid]}\n"
                f"  └ {SLOT_LABELS[item['slot']]} · Lv.{item['levelReq']} | {format_equip_bonuses(item, enh)}"
            )

    potions = [c for c in CONSUMABLES if c.get("kind") not in ("ammo", "material")]
    ammos = [c for c in CONSUMABLES if c.get("kind") == "ammo"]
    pot_lines = [f"• {c['name']}: {player['consumables'].get(c['id'], 0)}개" for c in potions]
    ammo_lines = [f"• {c['name']}: {player['consumables'].get(c['id'], 0)}발" for c in ammos if player["consumables"].get(c["id"], 0) > 0]
    mats = player.get("materials") or {}
    mat_lines = [f"• {m['name']} x{int(mats[m['id']])}" for m in MATERIALS if int(mats.get(m["id"], 0)) > 0]

    def _cap_lines(items: list[str], limit: int = 1000, empty: str = "없음") -> str:
        if not items:
            return empty
        out: list[str] = []
        total = 0
        for idx, line in enumerate(items):
            add = len(line) + (1 if out else 0)
            if total + add > limit:
                rem = len(items) - idx
                suffix = f"\n… 외 {rem}개"
                if total + len(suffix) <= 1024:
                    out.append(f"… 외 {rem}개")
                break
            out.append(line)
            total += add
        return "\n".join(out)[:1024]

    embed = discord.Embed(color=COLORS["info"], title=f"{player['name']} · 장비 / 인벤토리")
    embed.add_field(name="착용 중인 장비", value=_cap_lines(eq_lines, empty="착용 중인 장비가 없습니다."), inline=False)
    if d.get("activeSets"):
        set_lines = [f"• **{st['name']}** ({st['count']}피스 · {st['tier']}세트)\n  └ {format_bonus_dict(st['bonuses'])}" for st in d["activeSets"]]
        embed.add_field(name="적용 중인 세트 효과", value=_cap_lines(set_lines), inline=False)
    embed.add_field(name=f"가방 ({len(player['inventory'])}개)", value=_cap_lines(inv_lines, empty="보유 중인 여분 장비가 없습니다."), inline=False)
    embed.add_field(name="소비 아이템", value=_cap_lines(pot_lines), inline=False)
    if ammo_lines:
        embed.add_field(name="화살 · 총탄 (궁수/독왕)", value=_cap_lines(ammo_lines), inline=False)
    if mat_lines:
        embed.add_field(name="보유 재료 · 강화석", value=_cap_lines(mat_lines), inline=False)

    view = _new_view()
    row = 0
    lock_opts = []
    if unique_ids:
        equip_opts = []
        sell_opts = []
        for iid in unique_ids[:25]:
            item = get_equipment_by_id(iid)
            _, enh = split_item_ref(iid)
            if not item:
                continue
            disp_name = format_item_name(item, enh)
            lc = min(counts[iid], lock_counts.get(iid, 0))
            is_locked = lc > 0
            lock_badge = "🔒 " if is_locked else ""
            desc = format_equip_bonuses(item, enh)
            if player["level"] < item["levelReq"]:
                desc = f"[Lv.{item['levelReq']} 필요] {desc}"
            elif not can_equip_item(player, item):
                desc = f"[착용 불가] {desc}"
            equip_opts.append(
                discord.SelectOption(
                    label=f"{lock_badge}{disp_name} ({SLOT_LABELS[item['slot']]} · Lv.{item['levelReq']})"[:100],
                    value=iid,
                    description=desc[:100],
                )
            )
            sell_desc = f"등급: {item['rarity']} · 보유 {counts[iid]}개" + (f" · 잠금 {lc}개" if is_locked else "")
            sell_opts.append(
                discord.SelectOption(
                    label=f"{lock_badge}{disp_name} — +{round(item['price'] * 0.5)} G"[:100],
                    value=iid,
                    description=sell_desc[:100],
                )
            )
            lock_opts.append(
                discord.SelectOption(
                    label=f"{lock_badge}{disp_name}"[:100],
                    value=iid,
                    description=(f"잠금됨 ({lc}/{counts[iid]}) — 선택 시 해제" if is_locked else f"미잠금 (보유 {counts[iid]}개) — 선택 시 잠금")[:100],
                )
            )
        if equip_opts:
            view.add_item(discord.ui.Select(custom_id=_cid(player["userId"], "equip_item"), placeholder="가방에서 장착할 장비 선택", options=equip_opts, row=row))
            row += 1
        if sell_opts:
            view.add_item(discord.ui.Select(custom_id=_cid(player["userId"], "sell_item"), placeholder="판매할 장비 선택 (구매가의 50%)", options=sell_opts, row=row))
            row += 1

    for c in potions:
        cnt = player["consumables"].get(c["id"], 0)
        view.add_item(
            discord.ui.Button(
                custom_id=_cid(player["userId"], "use_pot", c["id"]),
                label=f"{c['name']} ({cnt})",
                style=discord.ButtonStyle.success if "hp" in c["id"] else discord.ButtonStyle.secondary,
                disabled=cnt <= 0,
                row=row,
            )
        )
    view.add_item(discord.ui.Button(custom_id=_cid(player["userId"], "unequip_all"), label="장비 해제", style=discord.ButtonStyle.secondary, row=row))
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(player["userId"], "bulk_sell_modal"),
            label="일괄 판매",
            style=discord.ButtonStyle.danger,
            disabled=not bool(player.get("inventory")),
            row=row,
        )
    )
    if lock_opts and row + 1 < 5:
        view.add_item(
            discord.ui.Select(
                custom_id=_cid(player["userId"], "toggle_lock"),
                placeholder="🔒 잠금 / 해제할 장비 선택 (판매·거래 보호)",
                options=lock_opts,
                row=row + 1,
            )
        )
    return embed, view


def normalize_shop_qty_mode(raw: str | None) -> str:
    s = (raw or "1").strip().lower()
    if s in ("max", "최대", "올인"):
        return "max"
    if s.isdigit():
        n = int(s)
        if 1 <= n <= 999:
            return str(n)
    return "1"


def resolve_shop_buy_count(gold: int, unit_price: int, qty_mode: str) -> int:
    mode = normalize_shop_qty_mode(qty_mode)
    if mode == "max":
        return max(0, int(gold) // max(1, int(unit_price)))
    return int(mode)


def build_shop_view(player: dict[str, Any], tab: str = "weapon", qty_mode: str = "1") -> tuple[discord.Embed, discord.ui.View]:
    is_cons = tab == "consumable"
    is_ammo = tab == "ammo"
    is_mat = tab == "material"
    is_stackable = is_cons or is_ammo or is_mat
    qty_mode = normalize_shop_qty_mode(qty_mode)
    if is_cons:
        items = [c for c in CONSUMABLES if c.get("kind") not in ("ammo", "material")]
    elif is_ammo:
        items = [c for c in CONSUMABLES if c.get("kind") == "ammo"]
    elif is_mat:
        items = [c for c in CONSUMABLES if c.get("kind") == "material"]
    else:
        items = [e for e in EQUIPMENT if not e.get("bossOnly") and e["slot"] == tab]

    def _shop_line(e: dict[str, Any]) -> str:
        s_tag = ""
        if e.get("setId"):
            sdef = get_equipment_set_by_id(e["setId"])
            if sdef:
                s_tag = f" ({sdef['name']})"
        return f"• **{e['name']}** [{e['rarity']}]{s_tag}\n  └ Lv.{e['levelReq']} · **{e['price']:,} G**\n  └ {format_equip_bonuses(e)}"

    gold = int(player.get("gold", 0))
    if is_stackable:
        if qty_mode == "max":
            qty_header = "구매 수량: **최대** (보유 골드로 일괄 구매)"
        else:
            bundle_note = " 묶음" if is_ammo else ""
            qty_header = f"구매 수량: **x{qty_mode}{bundle_note}**"
        desc_lines = [qty_header, ""]
        for c in items:
            pack_qty = int(c.get("packQty", 1))
            buy_cnt = resolve_shop_buy_count(gold, c["price"], qty_mode)
            total_cost = int(c["price"]) * buy_cnt
            total_qty = pack_qty * buy_cnt
            if is_ammo and pack_qty > 1:
                if qty_mode == "max":
                    if buy_cnt > 0:
                        price_line = f"개당 {c['price']:,} G · 최대 **{buy_cnt:,}묶음({total_qty:,}발) = {total_cost:,} G**"
                    else:
                        price_line = f"{c['price']:,} G (골드 부족)"
                elif buy_cnt > 1:
                    price_line = f"{c['price']:,} G × {buy_cnt:,}묶음({total_qty:,}발) = **{total_cost:,} G**"
                else:
                    price_line = f"**{c['price']:,} G** · {c['description']}"
                desc_lines.append(f"• **{c['name']}** ({pack_qty}발/묶음)\n  └ {price_line}")
            else:
                if qty_mode == "max":
                    if buy_cnt > 0:
                        price_line = f"개당 {c['price']:,} G · 최대 **{total_qty:,}개 = {total_cost:,} G**"
                    else:
                        price_line = f"{c['price']:,} G (골드 부족)"
                elif buy_cnt > 1:
                    price_line = f"{c['price']:,} G × {total_qty:,}개 = **{total_cost:,} G**"
                else:
                    price_line = f"**{c['price']:,} G** · {c['description']}"
                desc_lines.append(f"• **{c['name']}**\n  └ {price_line}")
        desc = "\n".join(desc_lines)
    else:
        desc = "\n".join(_shop_line(e) for e in items[:25])
    embed = discord.Embed(color=COLORS["warning"], title=f"상점 — 보유 {gold:,} G", description=desc[:4000] or "판매 상품이 없습니다.")
    embed.set_footer(text="보스 장비·보스 재료는 상점에서 판매하지 않습니다. (/제작 · /강화 활용)")
    view = _new_view()
    for t_key, label in (("weapon", "무기"), ("helmet", "투구"), ("armor", "갑옷"), ("greaves", "각반"), ("boots", "신발")):
        view.add_item(
            discord.ui.Button(
                custom_id=_cid(player["userId"], "shop_tab", f"{t_key}|{qty_mode}"),
                label=label,
                style=discord.ButtonStyle.primary if tab == t_key else discord.ButtonStyle.secondary,
                row=0,
            )
        )
    for t_key, label in (("consumable", "물약·소모품"), ("ammo", "화살·총탄"), ("material", "강화석")):
        view.add_item(
            discord.ui.Button(
                custom_id=_cid(player["userId"], "shop_tab", f"{t_key}|{qty_mode}"),
                label=label,
                style=discord.ButtonStyle.primary if tab == t_key else discord.ButtonStyle.secondary,
                row=1,
            )
        )
    if items:
        placeholder = (
            "구매할 강화석 선택"
            if is_mat
            else ("구매할 화살·총탄 선택" if is_ammo else ("구매할 물약 선택" if is_cons else "구매할 장비 선택"))
        )
        options = []
        for i in items[:25]:
            if is_stackable:
                pack_qty = int(i.get("packQty", 1))
                buy_cnt = resolve_shop_buy_count(gold, i["price"], qty_mode)
                total_cost = int(i["price"]) * buy_cnt
                total_qty = pack_qty * buy_cnt
                if qty_mode == "max" and buy_cnt <= 0:
                    opt_label = f"{i['name']} (골드 부족)"
                elif is_ammo and pack_qty > 1 and buy_cnt > 1:
                    opt_label = f"{i['name']} x{total_qty:,} ({buy_cnt:,}묶음) — {total_cost:,} G"
                elif is_ammo and pack_qty > 1:
                    opt_label = f"{i['name']} x{pack_qty:,} — {i['price']:,} G"
                else:
                    opt_label = f"{i['name']} x{total_qty:,} — {total_cost:,} G"
                opt_desc = i["description"]
            else:
                opt_label = f"{i['name']} — {i['price']:,} G"
                opt_desc = f"Lv.{i['levelReq']} · {format_equip_bonuses(i)}"
            options.append(
                discord.SelectOption(
                    label=opt_label[:100],
                    value=i["id"],
                    description=opt_desc[:100],
                )
            )
        view.add_item(
            discord.ui.Select(
                custom_id=_cid(player["userId"], "buy_cons", qty_mode) if is_stackable else _cid(player["userId"], "buy_equip"),
                placeholder=placeholder,
                row=2,
                options=options,
            )
        )
    if is_stackable:
        presets = (("1", "x1"), ("5", "x5"), ("10", "x10"), ("max", "최대"))
        for p_val, p_label in presets:
            view.add_item(
                discord.ui.Button(
                    custom_id=_cid(player["userId"], "shop_qty", f"{tab}|{p_val}"),
                    label=p_label,
                    style=discord.ButtonStyle.primary if qty_mode == p_val else discord.ButtonStyle.secondary,
                    row=3,
                )
            )
        is_custom = qty_mode not in ("1", "5", "10", "max")
        view.add_item(
            discord.ui.Button(
                custom_id=_cid(player["userId"], "shop_qty_modal", tab),
                label=f"직접 ({qty_mode})" if is_custom else "직접입력",
                style=discord.ButtonStyle.primary if is_custom else discord.ButtonStyle.secondary,
                row=3,
            )
        )
    return embed, view


def build_skills_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View | None]:
    meta = get_class_meta(player["classId"])
    disp = get_display_class_name(player)
    rarity = get_class_rarity(player["classId"])
    rarity_badge = f"[{CLASS_RARITY_LABELS[rarity]}] " if rarity in ("rare", "hidden") else ""
    skills = get_unlocked_skills(player)
    embed = discord.Embed(
        color=COLORS["info"],
        title=f"{rarity_badge}{disp} — 보유 스킬",
        description=f"역할: **{meta['role']}**",
    )
    if meta.get("passiveName"):
        embed.add_field(name=f"패시브 · {meta['passiveName']}", value=meta["passiveSummary"], inline=False)
    if not skills and player.get("classId") == "spiritist":
        embed.add_field(
            name="보유 스킬 없음",
            value="정령사는 계약한 정령 1마리마다 고유 스킬을 1개 얻습니다.\n아래 **[정령의 서 열기]** 버튼으로 정령과 계약해 보세요!",
            inline=False,
        )
        view = _new_view()
        view.add_item(
            discord.ui.Button(
                custom_id=_cid(player["userId"], "open_spirits"),
                label="정령의 서 열기",
                style=discord.ButtonStyle.primary,
            )
        )
        return embed, view
    for idx, s in enumerate(skills, 1):
        parts = []
        if s.get("stmCost", 0) > 0:
            parts.append(f"기력 {s['stmCost']}")
        if s.get("cooldown", 0) > 0:
            parts.append(f"쿨 {s['cooldown']}턴")
        meta_txt = f" ({' · '.join(parts)})" if parts else ""
        ai_tag = " [개화]" if s.get("aiGenerated") else ""
        embed.add_field(name=f"{idx}스킬 · {s['name']}{ai_tag}{meta_txt}", value=s["description"], inline=False)
    return embed, None


def build_classes_view(player: dict[str, Any], preview_class_id: str | None = None) -> tuple[discord.Embed, discord.ui.View]:
    target_id = preview_class_id or player["classId"]
    meta = get_class_meta(target_id)
    bs = meta["baseStats"]
    is_current = target_id == player["classId"]
    rarity = get_class_rarity(target_id)
    rarity_badge = f"[{CLASS_RARITY_LABELS[rarity]}] " if rarity in ("rare", "hidden") else ""

    cur_line = "`[현재 직업]`\n" if is_current else ""
    embed = discord.Embed(
        color=COLORS["info"],
        title=f"{rarity_badge}{meta['name']} ({meta['role']})",
        description=(
            f"{cur_line}{meta['description']}\n\n"
            f"**기본 스탯**\n"
            f"물공 {bs['physAtk']} · 마공 {bs['magAtk']} · 체력 {bs['vit']}\n"
            f"방어 {bs['def']} · 민첩 {bs['agi']} · 기력 {bs['stm']}"
        ),
    )
    if (is_current or rarity == "rare") and meta.get("passiveName"):
        embed.add_field(name=f"패시브 · {meta['passiveName']}", value=meta["passiveSummary"], inline=False)

    if rarity == "rare":
        sk_lines = [f"• **{s['name']}** — {s['description']}" for s in meta.get("skills", [])]
        if sk_lines:
            embed.add_field(name="희귀 고유 스킬", value="\n".join(sk_lines)[:1024], inline=False)
        hint = meta.get("unlockHint") or "모험가(0차) 상태에서 특수한 행동을 달성하면 각성합니다."
        embed.add_field(
            name="획득 방법",
            value=(
                f"• *{hint}*\n"
                "• **모험가(0차)** 상태에서 특수한 행동으로 자동 각성\n"
                "• **인원 수 제한 없음 · 추가 전직 없음** (일반 직업보다 강력한 능력치·스킬)"
            ),
            inline=False,
        )

    adv = meta.get("advancements")
    if adv and adv.get("tier2"):
        tree_lines = [f"• **{n2['name']}** — {n2['summary']}" for n2 in adv["tier2"]]
        embed.add_field(name="2차 전직 (Lv.20)", value="\n".join(tree_lines), inline=False)

    opts = [
        discord.SelectOption(
            label=f"{STARTER_CLASS['name']} ({STARTER_CLASS['role']})",
            value=STARTER_CLASS["id"],
            description="0차 기본 직업",
            default=(target_id == STARTER_CLASS["id"]),
        )
    ]
    for c in CLASSES:
        opts.append(
            discord.SelectOption(
                label=f"{c['name']} ({c['role']})",
                value=c["id"],
                description=c["role"][:90],
                default=(target_id == c["id"]),
            )
        )
    embed.set_footer(text=f"희귀·히든 직업은 특수 조건 달성 시 각성됩니다. | 1차 전직 Lv.{ADVANCEMENT_LEVELS['tier1']} · 2차 Lv.{ADVANCEMENT_LEVELS['tier2']}")
    view = _new_view()
    view.add_item(discord.ui.Select(custom_id=_cid(player["userId"], "preview_class"), placeholder="직업 둘러보기", options=opts[:25], row=0))
    return embed, view


def build_advancement_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    cls = get_class_meta(player["classId"])
    rarity = get_class_rarity(player["classId"])
    rarity_badge = f"[{CLASS_RARITY_LABELS[rarity]}] " if rarity in ("rare", "hidden") else ""
    embed = discord.Embed(color=COLORS["primary"], title=f"{rarity_badge}{get_display_class_name(player)} — 전직 (Lv.{player['level']})")
    view = _new_view()
    next_row = 0

    if player["classId"] == STARTER_CLASS["id"]:
        req_t1 = ADVANCEMENT_LEVELS["tier1"]
        req_t2 = ADVANCEMENT_LEVELS["tier2"]
        unlocked_t1 = player["level"] >= req_t1
        t1_lines = [f"• **{c['name']}** — {c['role']}" for c in CLASSES]
        embed.add_field(
            name=f"1차 전직 (요구 Lv.{req_t1} · {'가능' if unlocked_t1 else '미달'})",
            value=(
                "\n".join(t1_lines)[:900]
            ),
            inline=False,
        )
        if player["level"] >= req_t2:
            embed.add_field(
                name=f"2차 전직 (요구 Lv.{req_t2} · 1차 선택 후 즉시 가능)",
                value=(
                    "아래에서 **1차 직업**을 먼저 선택하면 바로 같은 화면에서 **2차 전직**을 이어서 선택할 수 있습니다.\n"
                    "*(Lv.20 이상이어도 1차 직업을 먼저 선택해야 합니다.)*"
                ),
                inline=False,
            )
            embed.set_footer(text="1차 전직은 Lv.30 도달 전에 선택해야 합니다. (1차 선택 시 스탯 포인트 전액 초기화)")
        elif unlocked_t1:
            embed.set_footer(text="1차 전직은 Lv.30 도달 전에 선택해야 합니다.")
        for c in CLASSES:
            view.add_item(
                discord.ui.Button(
                    custom_id=_cid(player["userId"], "advance_t1", c["id"]),
                    label=f"1차: {c['name']}",
                    style=discord.ButtonStyle.success,
                    disabled=not unlocked_t1,
                    row=next_row,
                )
            )
        next_row += 1
    elif is_hidden_class(player["classId"]):
        sk_names = " · ".join(f"[{s['name']}]" for s in cls["skills"])
        extra = ""
        if player["classId"] == "predator":
            p_stacks = max(0, int((player.get("statsRecord") or {}).get("predatorStacks", 0)))
            extra = f"\n현재 포식 스택: **{p_stacks}** (상한 없음 · 물공/최대 체력 **+{round(p_stacks * 0.1, 1):g}%**)"
        passive_line = f"\n패시브: *{cls['passiveSummary']}*" if cls.get("passiveSummary") else ""
        embed.add_field(
            name=f"[히든] {cls['name']}" + (f" (패시브: {cls['passiveName']})" if cls.get("passiveName") else ""),
            value=f"{cls['description']}{passive_line}{extra}\n고유 스킬: **{sk_names}**",
            inline=False,
        )
    elif is_rare_class(player["classId"]):
        sk_names = " · ".join(f"[{s['name']}]" for s in cls["skills"])
        extra = ""
        if player["classId"] == "brawler":
            rec = player.get("statsRecord") or {}
            b_stacks = min(150, max(0, int(rec.get("brawlerStacks", 0))))
            b_kills = max(b_stacks * 5, int(rec.get("brawlerUnarmedKills", 0)))
            prog = f" · 다음 {b_kills % 5}/5" if b_stacks < 150 else ""
            extra = f"\n현재 단련 스택: **{b_stacks}/150**{prog} (물공 +{round(b_stacks * 0.2, 1):g}% · 체력 +{round(b_stacks * 0.15, 1):g}% · 방어 +{round(b_stacks * 0.5, 1):g})"
        elif player["classId"] == "spiritist":
            max_slots = int(player.get("spiritMaxSlots", 1) or 1)
            mult = get_spirit_slot_multiplier(max_slots)
            spirits = player.get("spirits") or []
            sp_brief = ", ".join(sp.get("name", "정령") for sp in spirits) if spirits else "없음"
            sk_names = " · ".join(f"[{sp['skill']['name']}]" for sp in spirits if isinstance(sp.get("skill"), dict)) or "없음 (정령 계약 필요)"
            extra = f"\n태생 계약 한도: **{len(spirits)}/{max_slots}마리** (위력 **x{mult:g}**)\n계약 정령: {sp_brief}"
            view.add_item(
                discord.ui.Button(
                    custom_id=_cid(player["userId"], "open_spirits"),
                    label="정령의 서 열기",
                    style=discord.ButtonStyle.primary,
                )
            )
        embed.add_field(
            name=f"[희귀] {cls['name']} (패시브: {cls['passiveName']})",
            value=f"{cls['description']}\n패시브: *{cls['passiveSummary']}*{extra}\n고유 스킬: **{sk_names}**\n\n*추가 전직 없음 (희귀 직업)*",
            inline=False,
        )
    elif cls.get("advancements"):
        adv = cls["advancements"]
        t2_chosen = player.get("advancementTier2")

        for tier_num, key, req_lv, chosen_id in (
            (2, "tier2", ADVANCEMENT_LEVELS["tier2"], t2_chosen),
        ):
            nodes = adv.get(key) or []
            unlocked = player["level"] >= req_lv
            lines = []
            for n in nodes:
                is_cur = chosen_id == n["id"]
                tag = " [선택됨]" if is_cur else ""
                bonus_txt = " · ".join(f"{STAT_META[k]['short']}{v:+d}" for k, v in (n.get("statBonus") or {}).items() if v)
                lines.append(
                    f"{'▶ ' if is_cur else '• '}**{n['name']}**{tag} — {n['summary']}"
                    + (f"\n  └ 스탯: {bonus_txt}" if bonus_txt and tier_num == 2 else "")
                )

            embed.add_field(
                name=f"{tier_num}차 전직 (요구 Lv.{req_lv} · {'가능' if unlocked else '미달'})",
                value="\n".join(lines)[:1024],
                inline=False,
            )

            can_pick = unlocked and not chosen_id and tier_num == 2
            if can_pick and nodes and next_row < 4:
                for n in nodes[:5]:
                    view.add_item(
                        discord.ui.Button(
                            custom_id=_cid(player["userId"], "advance", f"{tier_num}_{n['id']}"),
                            label=f"{tier_num}차: {n['name']}"[:80],
                            style=discord.ButtonStyle.success,
                            row=next_row,
                        )
                    )
                next_row += 1

    return embed, view


def build_hunt_picker_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    lines = [
        f"• **{m['name']}** ({m['levelRange']})\n"
        f"  └ HP {m['hp']} · 공 {m['physPower']} · 방 {m['def']}\n"
        f"  └ {m['expReward']} EXP / {m['goldReward']} G"
        for m in MONSTERS
    ]
    embed = discord.Embed(color=COLORS["danger"], title="사냥터 몬스터 선택", description="\n".join(lines)[:4000])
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
    # 행 0: 기본 공격 + 방어 + 스킬 0..2 (골렘은 기본 공격/방어 제거)
    if ally.get("classId") != "golem":
        view.add_item(discord.ui.Button(custom_id=f"{custom_prefix}attack", label="기본 공격 (+6)", style=discord.ButtonStyle.primary, row=0))
        view.add_item(discord.ui.Button(custom_id=f"{custom_prefix}guard", label="방어 (-40%·+12)", style=discord.ButtonStyle.secondary, row=0))
    for i, sk in enumerate(skills):
        row = 0 if i < 3 else 1
        cd = ally["cooldowns"].get(sk["id"], 0)
        is_tbd = sk.get("kind") == "tbd" or sk.get("disabled")
        raw_cost = int(sk.get("stmCost", 0))
        red = float(ally.get("stmCostReducePct", 0.0))
        stm_cost = max(1, round(raw_cost * max(0.0, 1.0 - red / 100.0))) if raw_cost > 0 and red > 0 else raw_cost
        disabled = is_tbd or cd > 0 or ally["stm"] < stm_cost
        stored_val = int(ally.get("storedOffenseDamage", 0))
        extra_tag = f"[{stored_val}]" if sk.get("kind") == "golem_offense" and stored_val > 0 else ""
        label = sk["name"] if is_tbd else f"{sk['name']}{extra_tag} ({stm_cost}{f'·{cd}T' if cd > 0 else ''})"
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
            "패링" if a.get("parryTurns", 0) > 0 else None,
            "도발" if a.get("tauntTurns", 0) > 0 else None,
            "스턴" if a.get("stunTurns", 0) > 0 else None,
            f"화상{a['burnTurns']}T" if a.get("burnTurns", 0) > 0 else None,
            f"출혈{a['bleedTurns']}T" if a.get("bleedTurns", 0) > 0 else None,
            f"빙결{a['freezeTurns']}T" if a.get("freezeTurns", 0) > 0 else None,
            f"마비{a['paralyzeTurns']}T" if a.get("paralyzeTurns", 0) > 0 else None,
            f"뜯긴영혼{a['tornSoulTurns']}T" if a.get("tornSoulTurns", 0) > 0 else None,
            f"버프{a['buffTurns']}T" if a.get("buffTurns", 0) > 0 else None,
            "카운터" if a.get("reflectTurns", 0) > 0 else None,
            f"피감{a['dmgReducePct']}%" if a.get("dmgReduceTurns", 0) > 0 else None,
            f"저장:{a['storedOffenseDamage']}" if a.get("storedOffenseDamage", 0) > 0 else None,
            (
                " ".join(
                    {"fire": "🔥", "ice": "❄️", "lightning": "⚡", "storm": "🌪️", "earth": "🪨"}.get(sp.get("element"), "✨")
                    for sp in (a.get("spirits") or [])
                )
                if a.get("classId") == "spiritist" and a.get("spirits")
                else (
                    f"{ {'fire': '🔥화염', 'ice': '❄️빙하', 'storm': '⚡폭풍'}.get(a.get('activeSpirit'), '정령') }{a['spiritTurns']}T"
                    if a.get("spiritTurns", 0) > 0 and a.get("activeSpirit")
                    else None
                )
            ),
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
            f"화상{e['burnTurns']}T" if e.get("burnTurns", 0) > 0 else None,
            f"출혈{e['bleedTurns']}T" if e.get("bleedTurns", 0) > 0 else None,
            f"빙결{e['freezeTurns']}T" if e.get("freezeTurns", 0) > 0 else None,
            f"마비{e['paralyzeTurns']}T" if e.get("paralyzeTurns", 0) > 0 else None,
            f"뜯긴영혼{e['tornSoulTurns']}T" if e.get("tornSoulTurns", 0) > 0 else None,
            f"방깎-{e['defDownPct']}%" if e.get("defDownTurns", 0) > 0 else None,
            f"공깎-{e['atkDownPct']}%" if e.get("atkDownTurns", 0) > 0 else None,
            f"중독{e['poisonStacks']}스택" if e.get("poisonStacks", 0) > 0 else (f"중독{e['poisonTurns']}T" if e.get("poisonTurns", 0) > 0 else None),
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

    embed = discord.Embed(color=COLORS["warning"], title=title, description=f"**다음 행동순**\n{order_txt}")
    embed.add_field(name="아군", value="\n".join(ally_lines)[:1024], inline=False)
    embed.add_field(name="적", value="\n".join(enemy_lines)[:1024], inline=False)
    embed.add_field(name="최근 전투 로그", value="```\n" + "\n".join(session["logs"][-8:]) + "\n```", inline=False)
    if is_multi:
        embed.set_footer(text="전원 행동 선택 시 턴 자동 진행\n파티장 강제 진행 가능")

    view = _new_view()
    if is_multi:
        view.add_item(discord.ui.Button(custom_id=f"ptc:{session['id']}:open", label="내 행동 선택", style=discord.ButtonStyle.primary))
        view.add_item(discord.ui.Button(custom_id=f"ptc:{session['id']}:force", label="턴 강제 진행 (파티장)", style=discord.ButtonStyle.secondary))
        view.add_item(discord.ui.Button(custom_id=f"ptc:{session['id']}:flee", label="파티 포기 (파티장)", style=discord.ButtonStyle.danger))
        return embed, view

    _add_skill_buttons(
        view,
        f"{_cid(player['userId'], 'cbt')}:",
        hero,
        player,
        living_enemy_count=living_cnt,
        target_cid=_cid(player["userId"], "cbt", "target"),
        include_flee_cid=_cid(player["userId"], "cbt", "flee"),
    )
    return embed, view


def build_result_view(result: dict[str, Any], player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View | None]:
    status = result["status"]
    reason_map = {
        "골렘": "기사로 잊혀진 골렘 25회 처치",
        "성자": "신성의 대리인 처치",
        "주술사": "흑마법사 체력 5% 미만 보스 처치",
        "독왕": "사냥꾼 중독 100회 달성",
        "포식자": "광전사 PvP 10연승 달성",
        "흉내쟁이": "Lv.30 무직 도달",
        "망자": "모험가 전투 패배 100회 달성",
    }
    if status == "fled":
        return discord.Embed(color=COLORS["neutral"], title="전투 이탈", description="안전한 곳으로 도망쳤습니다."), None
    if status == "defeat":
        embed = discord.Embed(
            color=COLORS["danger"],
            title="전투 패배",
            description="```\n" + "\n".join(result["logs"][-5:]) + "\n```\n마을로 귀환해 체력과 기력 일부가 회복되었습니다.",
        )
        if result.get("promotedTo"):
            pname = result["promotedTo"]
            reason = reason_map.get(pname, "특수 조건 달성")
            embed.add_field(name="★ 히든 전직", value=f"{reason} — **[히든] {pname}**(으)로 전직했습니다!", inline=False)
        return embed, None

    r = result["rewards"]
    title = f"{get_dungeon_by_id(r['dungeonId'])['name']} 클리어!" if r.get("dungeonId") else "전투 승리!"
    embed = discord.Embed(
        color=COLORS["success"],
        title=title,
        description="```\n" + "\n".join(result["logs"][-6:]) + "\n```",
    )
    lv_extra = f"\n(+{r['levelsGained']} UP · 스탯 +{r['levelsGained'] * 3})" if r.get("levelsGained", 0) > 0 else ""
    embed.add_field(
        name="전투 보상",
        value=(
            f"경험치 **+{r['exp']} EXP**\n"
            f"골드 **+{r['gold']:,} G**\n"
            f"현재 레벨 **Lv.{player['level']}**{lv_extra}"
        ),
        inline=False,
    )
    if r.get("dropNames"):
        embed.add_field(name="장비 드롭", value=", ".join(r["dropNames"]), inline=False)
    if r.get("materialDropNames"):
        embed.add_field(name="재료 드롭", value=", ".join(r["materialDropNames"]), inline=False)
    if r.get("promotedTo"):
        pname = r["promotedTo"]
        reason = reason_map.get(pname, "특수 조건 달성")
        embed.add_field(name="전직", value=f"{reason} — **{pname}**(으)로 전직했습니다!", inline=False)
    if r.get("dungeonId") and r.get("participantCount", 1) >= 2:
        embed.add_field(
            name="파티 보상 지급",
            value=f"참여 유저 **{r['participantCount']}명** 전원에게 경험치·골드·전리품이 지급되었습니다.",
            inline=False,
        )

    if r.get("spiritLakeOffer"):
        embed.add_field(
            name="🌊 정령의 호수 발견!",
            value=(
                "전투가 끝난 자리에서 신비로운 빛을 뿜는 **정령의 호수**가 나타났습니다!\n"
                "호수에 들어가면 **[희귀] 정령사**로 각성하며 태생 최대 계약 정령 수(1~5마리)가 결정됩니다.\n"
                "*(10분 내 선택하지 않으면 호수가 사라집니다.)*"
            ),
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
    if r.get("spiritLakeOffer"):
        view.add_item(
            discord.ui.Button(
                custom_id=_cid(player["userId"], "lake_enter"),
                label="정령의 호수에 들어가기",
                style=discord.ButtonStyle.primary,
            )
        )
        view.add_item(
            discord.ui.Button(
                custom_id=_cid(player["userId"], "lake_skip"),
                label="지나치기",
                style=discord.ButtonStyle.secondary,
            )
        )
    return embed, view


def build_dungeon_picker_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    desc = "\n\n".join(
        f"• **{d['name']}** ({d['levelRange']} · {len(d['stages'])}구간)\n"
        f"  └ {d['description']}\n"
        f"  └ 보상 +{d['clearExpBonus']} EXP / +{d['clearGoldBonus']} G"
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
    ranked = sorted(
        all_players,
        key=lambda p: (
            p["level"],
            p["statsRecord"]["monstersDefeated"],
            p["statsRecord"]["dungeonsCleared"],
            p["gold"],
        ),
        reverse=True,
    )[:10]
    lines = []
    for i, p in enumerate(ranked):
        r = get_class_rarity(p["classId"])
        badge = f"[{CLASS_RARITY_LABELS[r]}] " if r in ("rare", "hidden") else ""
        lines.append(
            f"`{i + 1:02d}.` **{p['name']}** · Lv.{p['level']} {badge}{get_display_class_name(p)}\n"
            f"└ 처치 {p['statsRecord']['monstersDefeated']} · 던전 {p['statsRecord']['dungeonsCleared']}"
        )
    desc = "\n".join(lines) or "아직 등록된 모험가가 없습니다."
    return discord.Embed(color=COLORS["primary"], title="서버 모험가 랭킹 (TOP 10)", description=desc), None


def build_help_embed(player: dict[str, Any] | None = None) -> discord.Embed:
    is_spiritist = bool(player and player.get("classId") == "spiritist")
    embed = discord.Embed(color=COLORS["info"], title="FANTASY — 명령어 안내")
    embed.add_field(
        name="계정 · 기본",
        value="`/시작` 모험가 생성 (슬롯 1~2)\n`/슬롯` 슬롯 전환·삭제\n`/상태` 캐릭터 정보\n`/휴식` HP·기력 회복\n`/출석` 일일 보상",
        inline=False,
    )
    embed.add_field(
        name="성장 · 장비 · 제작",
        value="`/스탯` 분배·초기화 (Lv×500G)\n`/장비` 장착·재료·판매·잠금\n`/일괄판매` n렙 이하 장비 일괄 판매\n`/상점` 장비·물약·강화석\n`/제작` 장비·재료 제작\n`/강화` 장비 강화\n`/각인` 영구 각인",
        inline=False,
    )
    spirit_line = "`/정령` 정령 계약·이름·성장·스킬 개화\n" if is_spiritist else ""
    embed.add_field(
        name="직업 · 전투 · 유저",
        value=(
            "`/직업` 직업 도감\n"
            "`/도감` 몬스터·보스 드랍률 표\n"
            "`/스킬` 보유 스킬\n"
            f"{spirit_line}"
            "`/전직` 1차 · 2차 전직 안내\n"
            "`/사냥` 일반·보스 사냥\n"
            "`/던전` 최대 4인 파티 던전\n"
            "`/대결` 1:1 PvP\n"
            "`/거래` 장비·골드 거래 (차이 10 미만)\n"
            "`/랭킹` 서버 TOP 10"
        ),
        inline=False,
    )
    embed.set_footer(text=f"계정당 2슬롯 · 최대 Lv.{MAX_LEVEL} (상한 Lv.{CURRENT_LEVEL_CAP})\n각인 Lv.{ENGRAVING_LEVEL_STEP}마다 해금")
    return embed


def build_drop_table_view(category: str = "normal") -> tuple[discord.Embed, discord.ui.View]:
    cat = "boss" if category == "boss" else "normal"
    targets = [m for m in MONSTERS if bool(m.get("isBoss")) == (cat == "boss")]
    title = "드랍률 도감 — 보스 몬스터" if cat == "boss" else "드랍률 도감 — 일반 몬스터"
    embed = discord.Embed(
        color=COLORS["danger"] if cat == "boss" else COLORS["info"],
        title=title,
        description="처치 시 장비 및 재료 드랍 확률입니다.",
    )
    for m in targets[:25]:
        lines = [f"보상: **{m['expReward']:,} EXP** / **{m['goldReward']:,} G**"]
        eq_parts = []
        for dr in m.get("drops") or []:
            it = get_equipment_by_id(dr.get("itemId"))
            if it:
                eq_parts.append(f"{it['name']} `{dr['chance'] * 100:g}%`")
        if eq_parts:
            lines.append("장비: " + ", ".join(eq_parts))
        mat_parts = []
        for md in m.get("materialDrops") or []:
            mt = get_material_by_id(md.get("materialId"))
            if mt:
                mn, mx = int(md.get("min", 1)), int(md.get("max", 1))
                qty_txt = f" x{mn}" if mn == mx else f" x{mn}~{mx}"
                mat_parts.append(f"{mt['name']}{qty_txt} `{md['chance'] * 100:g}%`")
        if mat_parts:
            lines.append("재료: " + ", ".join(mat_parts))
        embed.add_field(
            name=f"{m['name']} ({m['levelRange']})",
            value="\n".join(lines)[:1024],
            inline=False,
        )
    embed.set_footer(text="아래 버튼으로 일반 몬스터 / 보스 드랍률 표를 전환할 수 있습니다.")
    view = _new_view()
    view.add_item(
        discord.ui.Button(
            custom_id="dex:normal",
            label="일반 몬스터",
            style=discord.ButtonStyle.primary if cat == "normal" else discord.ButtonStyle.secondary,
        )
    )
    view.add_item(
        discord.ui.Button(
            custom_id="dex:boss",
            label="보스 몬스터",
            style=discord.ButtonStyle.danger if cat == "boss" else discord.ButtonStyle.secondary,
        )
    )
    return embed, view


# ── 제작 · 강화 UI ─────────────────────────────────────────────────────

def build_craft_view(player: dict[str, Any], feedback: str | None = None) -> tuple[discord.Embed, discord.ui.View]:
    mats = player.get("materials") or {}
    norm_lines = [f"{m['name']} x{int(mats[m['id']])}" for m in MATERIALS if not m.get("isBoss") and int(mats.get(m["id"], 0)) > 0]
    boss_lines = [f"**{m['name']}** x{int(mats[m['id']])}" for m in MATERIALS if m.get("isBoss") and int(mats.get(m["id"], 0)) > 0]

    recipe_lines = []
    for r in CRAFT_RECIPES:
        ok = int(player.get("gold", 0)) >= int(r.get("goldCost", 0)) and can_afford_materials(player, r.get("materials") or {})
        badge = "[제작 가능]" if ok else "[재료 부족]"
        recipe_lines.append(
            f"• **{r['name']}** {badge} · {r['goldCost']:,}G\n"
            f"  └ 재료: {format_material_cost(r.get('materials') or {})}"
        )

    embed = discord.Embed(
        color=COLORS["success"] if feedback else COLORS["warning"],
        title=f"{player['name']} · 대장간 제작",
        description=(
            (f"> {feedback}\n\n" if feedback else "")
            + f"보유 골드: **{int(player.get('gold', 0)):,} G**\n\n"
            + "\n".join(recipe_lines)[:3750]
        ),
    )
    embed.add_field(
        name="보유 일반 재료 · 강화석",
        value="\n".join(f"• {x}" for x in norm_lines) or "없음",
        inline=False,
    )
    embed.add_field(
        name="보유 보스 재료",
        value="\n".join(f"• {x}" for x in boss_lines) or "없음",
        inline=False,
    )
    embed.set_footer(text="보스 재료는 각 보스 처치 시 획득할 수 있으며 제작 전용 보스 장비를 만들 수 있습니다.")

    view = _new_view()
    opts = []
    for r in CRAFT_RECIPES[:25]:
        ok = int(player.get("gold", 0)) >= int(r.get("goldCost", 0)) and can_afford_materials(player, r.get("materials") or {})
        prefix = "✓ " if ok else ""
        opts.append(
            discord.SelectOption(
                label=f"{prefix}{r['name']} ({r['goldCost']:,}G)"[:100],
                value=r["id"],
                description=format_material_cost(r.get("materials") or {})[:100],
            )
        )
    view.add_item(
        discord.ui.Select(
            custom_id=_cid(player["userId"], "craft_item"),
            placeholder="제작할 레시피 선택",
            options=opts,
        )
    )
    return embed, view


def build_enhance_view(
    player: dict[str, Any],
    feedback: str | None = None,
    result_kind: str | None = None,
) -> tuple[discord.Embed, discord.ui.View]:
    color_map = {"success": COLORS["success"], "keep": COLORS["warning"], "down": COLORS["danger"]}
    embed_color = color_map.get(result_kind or "", COLORS["primary"])
    mats = player.get("materials") or {}
    stone_cnt = int(mats.get("mat_enhance_stone", 0))
    high_cnt = int(mats.get("mat_high_enhance_stone", 0))

    lines = []
    view = _new_view()
    for idx, slot in enumerate(EQUIP_SLOTS):
        item_ref = (player.get("equipped") or {}).get(slot)
        item = get_equipment_by_id(item_ref)
        _, cur = split_item_ref(item_ref)
        if not item:
            lines.append(f"**{SLOT_LABELS[slot]}** — 착용 중인 장비 없음")
            view.add_item(
                discord.ui.Button(
                    custom_id=_cid(player["userId"], "enhance_slot", slot),
                    label=f"{SLOT_LABELS[slot]} 강화",
                    style=discord.ButtonStyle.secondary,
                    disabled=True,
                    row=0 if idx < 3 else 1,
                )
            )
            continue

        if cur >= MAX_ENHANCE_LEVEL:
            lines.append(
                f"**{SLOT_LABELS[slot]}** — **{format_item_name(item, cur)}** (MAX)\n"
                f"  └ 옵션 +{round(cur * ENHANCE_LEVEL_PCT_PER_STEP):g}% · 추가: {get_enhance_flat_label(slot, cur)}"
            )
            view.add_item(
                discord.ui.Button(
                    custom_id=_cid(player["userId"], "enhance_slot", slot),
                    label=f"{SLOT_LABELS[slot]} MAX",
                    style=discord.ButtonStyle.success,
                    disabled=True,
                    row=0 if idx < 3 else 1,
                )
            )
            continue

        cfg = ENHANCE_TABLE[cur + 1]
        can_try = int(player.get("gold", 0)) >= int(cfg["goldCost"]) and can_afford_materials(player, cfg["materials"])
        fail_txt = "실패 시 -1" if cfg.get("downgradeOnFail") else "실패 시 유지"
        lines.append(
            f"**{SLOT_LABELS[slot]}** — **{format_item_name(item, cur)}** (`+{cur} → +{cur + 1}`)\n"
            f"  └ 성공 {cfg['successPct']}% · {fail_txt}\n"
            f"  └ 비용: {cfg['goldCost']:,}G · {format_material_cost(cfg['materials'])}\n"
            f"  └ 현재 효과: 옵션 +{round(cur * ENHANCE_LEVEL_PCT_PER_STEP):g}% · {get_enhance_flat_label(slot, cur)}"
        )
        view.add_item(
            discord.ui.Button(
                custom_id=_cid(player["userId"], "enhance_slot", slot),
                label=f"{SLOT_LABELS[slot]} +{cur}→+{cur + 1}"[:80],
                style=discord.ButtonStyle.primary if can_try else discord.ButtonStyle.secondary,
                disabled=not can_try,
                row=0 if idx < 3 else 1,
            )
        )

    embed = discord.Embed(
        color=embed_color,
        title=f"{player['name']} · 장비 강화",
        description=(
            (f"> {feedback}\n\n" if feedback else "")
            + f"보유 골드: **{int(player.get('gold', 0)):,} G**\n\n"
            + "\n\n".join(lines)
        ),
    )
    embed.add_field(
        name="보유 강화석",
        value=f"강화석 **{stone_cnt}개** · 상급 강화석 **{high_cnt}개**",
        inline=False,
    )
    embed.set_footer(text=f"개별 장비 강화 방식: 강화 수치는 해당 장비에 귀속 (교체·거래 시 유지) · +1당 옵션 +{ENHANCE_LEVEL_PCT_PER_STEP:g}% + 부위 고정 스탯 · 최대 +{MAX_ENHANCE_LEVEL} (파괴 없음)")
    return embed, view


# ── 각인 UI ────────────────────────────────────────────────────────────

def build_engravings_view(player: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    max_slots = get_engraving_slot_count(player["level"])
    engraved_ids = list(player.get("engravings") or [])
    engraved = get_player_engravings(player)

    lines = []
    for i in range(MAX_ENGRAVING_SLOTS):
        req_lv = (i + 1) * ENGRAVING_LEVEL_STEP
        if i < len(engraved):
            e = engraved[i]
            lines.append(f"`{i + 1}.` **{e['name']}** [{e['category']}]\n└ {e['description']}")
        elif i < max_slots:
            lines.append(f"`{i + 1}.` *(빈 슬롯 — 아래에서 영구 각인 가능)*")
        else:
            lines.append(f"`{i + 1}.` 🔒 Lv.{req_lv} 해금")

    embed = discord.Embed(
        color=COLORS["info"],
        title=f"{player['name']} — 영구 각인 ({len(engraved)}/{max_slots})",
        description="\n".join(lines),
    )
    embed.set_footer(text=f"각인은 {ENGRAVING_LEVEL_STEP}레벨마다 1칸씩 해금되며 새긴 뒤 영구적으로 유지됩니다.")

    view = _new_view()
    remaining_choices = [e for e in ENGRAVINGS if e["id"] not in engraved_ids]
    if len(engraved_ids) < max_slots and remaining_choices:
        view.add_item(
            discord.ui.Select(
                custom_id=_cid(player["userId"], "eng_pick"),
                placeholder="영구 각인할 특성 선택 (선택 후 확정 버튼 필요)",
                options=[
                    discord.SelectOption(
                        label=f"[{e['category']}] {e['name']}"[:100],
                        value=e["id"],
                        description=e["description"][:100],
                    )
                    for e in remaining_choices[:25]
                ],
            )
        )
    return embed, view


def build_engraving_confirm_view(player: dict[str, Any], engraving_id: str) -> tuple[discord.Embed, discord.ui.View]:
    e = get_engraving_by_id(engraving_id)
    assert e is not None
    embed = discord.Embed(
        color=COLORS["warning"],
        title=f"각인 확정 — {e['name']}",
        description=(
            f"**분류**: {e['category']}\n"
            f"**효과**: {e['description']}\n\n"
            "⚠️ 각인은 한 번 새기면 **영구적으로 변경·삭제할 수 없습니다.** 정말 새기시겠습니까?"
        ),
    )
    view = _new_view()
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(player["userId"], "eng_confirm", engraving_id),
            label=f"{e['name']} 영구 각인",
            style=discord.ButtonStyle.danger,
        )
    )
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(player["userId"], "eng_cancel"),
            label="취소",
            style=discord.ButtonStyle.secondary,
        )
    )
    return embed, view


# ── PvP UI ─────────────────────────────────────────────────────────────

def build_pvp_invite_view(invite: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    embed = discord.Embed(
        color=COLORS["danger"],
        title="PvP 1:1 결투 신청",
        description=(
            f"**{invite['challengerName']}** (Lv.{invite['challengerLevel']}) → "
            f"**{invite['targetName']}** (Lv.{invite['targetLevel']})\n\n"
            "실제 체력·기력·물약은 소모되지 않으며 승패 전적만 기록됩니다."
        ),
    )
    view = _new_view()
    view.add_item(discord.ui.Button(custom_id=f"pvp:{invite['id']}:accept", label="수락", style=discord.ButtonStyle.success))
    view.add_item(discord.ui.Button(custom_id=f"pvp:{invite['id']}:decline", label="거절", style=discord.ButtonStyle.secondary))
    return embed, view


def _unit_tags_str(u: dict[str, Any]) -> str:
    tags = [
        "방어" if u.get("guardTurns", 0) > 0 else None,
        "패링" if u.get("parryTurns", 0) > 0 else None,
        "스턴" if u.get("stunTurns", 0) > 0 else None,
        f"화상{u['burnTurns']}T" if u.get("burnTurns", 0) > 0 else None,
        f"출혈{u['bleedTurns']}T" if u.get("bleedTurns", 0) > 0 else None,
        f"빙결{u['freezeTurns']}T" if u.get("freezeTurns", 0) > 0 else None,
        f"마비{u['paralyzeTurns']}T" if u.get("paralyzeTurns", 0) > 0 else None,
        f"뜯긴영혼{u['tornSoulTurns']}T" if u.get("tornSoulTurns", 0) > 0 else None,
        f"중독{u['poisonStacks']}스택" if u.get("poisonStacks", 0) > 0 else (f"중독{u['poisonTurns']}T" if u.get("poisonTurns", 0) > 0 else None),
        f"방깎-{u['defDownPct']}%" if u.get("defDownTurns", 0) > 0 else None,
        f"공깎-{u['atkDownPct']}%" if u.get("atkDownTurns", 0) > 0 else None,
        f"버프{u['buffTurns']}T" if u.get("buffTurns", 0) > 0 else None,
        f"피감{u['dmgReducePct']}%" if u.get("dmgReduceTurns", 0) > 0 else None,
        f"저장:{u['storedOffenseDamage']}" if u.get("storedOffenseDamage", 0) > 0 else None,
        (
            " ".join(
                {"fire": "🔥", "ice": "❄️", "lightning": "⚡", "storm": "🌪️", "earth": "🪨"}.get(sp.get("element"), "✨")
                for sp in (u.get("spirits") or [])
            )
            if u.get("classId") == "spiritist" and u.get("spirits")
            else (
                f"{ {'fire': '🔥화염', 'ice': '❄️빙하', 'storm': '⚡폭풍'}.get(u.get('activeSpirit'), '정령') }{u['spiritTurns']}T"
                if u.get("spiritTurns", 0) > 0 and u.get("activeSpirit")
                else None
            )
        ),
    ]
    return " · ".join(t for t in tags if t)


def build_pvp_combat_view(session: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    f1, f2 = session["fighters"]
    embed = discord.Embed(
        color=COLORS["danger"],
        title=f"PvP 결투 · 턴 {session['turn']}",
        description=f"**{f1['name']}** vs **{f2['name']}**",
    )
    for f in (f1, f2):
        ready = " [선택완료]" if session["pendingActions"].get(f["userId"]) else " [대기중]"
        tstr = _unit_tags_str(f)
        sh = f" [+{f['shield']}]" if f.get("shield", 0) > 0 else ""
        embed.add_field(
            name=f"{f['name']}{sh}{ready}",
            value=(
                f"HP {bar(f['hp'], f['maxHp'], 8)} {f['hp']}/{f['maxHp']}\n"
                f"기력 {f['stm']}/{f['maxStm']}"
                + (f"\n[{tstr}]" if tstr else "")
            ),
            inline=False,
        )
    embed.add_field(name="최근 로그", value="```\n" + "\n".join(session["logs"][-8:]) + "\n```", inline=False)
    view = _new_view()
    view.add_item(discord.ui.Button(custom_id=f"pvpc:{session['id']}:open", label="내 행동 선택", style=discord.ButtonStyle.primary))
    view.add_item(discord.ui.Button(custom_id=f"pvpc:{session['id']}:forfeit", label="기권", style=discord.ButtonStyle.danger))
    return embed, view


def build_pvp_action_picker_view(session: dict[str, Any], fighter: dict[str, Any]) -> discord.ui.View:
    view = _new_view()
    prefix = f"pvpc:{session['id']}:act:"
    if fighter.get("classId") != "golem":
        view.add_item(discord.ui.Button(custom_id=f"{prefix}attack", label="기본 공격 (+6)", style=discord.ButtonStyle.primary, row=0))
        view.add_item(discord.ui.Button(custom_id=f"{prefix}guard", label="방어 (-40%·+12)", style=discord.ButtonStyle.secondary, row=0))
    for i, sk in enumerate((fighter.get("skills") or [])[:6]):
        row = 0 if i < 3 else 1
        cd = fighter["cooldowns"].get(sk["id"], 0)
        raw_cost = int(sk.get("stmCost", 0))
        red = float(fighter.get("stmCostReducePct", 0.0))
        stm_cost = max(1, round(raw_cost * max(0.0, 1.0 - red / 100.0))) if raw_cost > 0 and red > 0 else raw_cost
        disabled = bool(sk.get("disabled")) or cd > 0 or fighter["stm"] < stm_cost
        label = sk["name"]
        if cd > 0:
            label += f" ({cd}T)"
        elif stm_cost > 0:
            label += f" ({stm_cost})"
        view.add_item(discord.ui.Button(custom_id=f"{prefix}skill_{sk['id']}", label=label[:80], style=discord.ButtonStyle.secondary, disabled=disabled, row=row))
    return view


def build_pvp_result_view(result: dict[str, Any]) -> tuple[discord.Embed, None]:
    if result["status"] == "draw":
        return discord.Embed(
            color=COLORS["neutral"],
            title="PvP 결투 무승부",
            description="```\n" + "\n".join(result["logs"][-6:]) + "\n```",
        ), None
    w = result["winner"]
    l = result["loser"]
    return discord.Embed(
        color=COLORS["success"],
        title=f"PvP 결투 종료 — {w['name']} 승리!",
        description=f"패배: **{l['name']}**\n```\n" + "\n".join(result["logs"][-6:]) + "\n```",
    ), None


# ── 거래 UI ────────────────────────────────────────────────────────────

def build_trade_invite_view(trade: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    embed = discord.Embed(
        color=COLORS["warning"],
        title="거래 요청",
        description=f"**{trade['nameA']}** 님이 **{trade['nameB']}** 님에게 거래를 요청했습니다.",
    )
    view = _new_view()
    view.add_item(discord.ui.Button(custom_id=f"trd:{trade['id']}:accept", label="수락", style=discord.ButtonStyle.success))
    view.add_item(discord.ui.Button(custom_id=f"trd:{trade['id']}:cancel", label="거절", style=discord.ButtonStyle.secondary))
    return embed, view


def _format_offer(offer: dict[str, Any]) -> str:
    lines = [f"골드: **{offer['gold']} G**"]
    if offer["items"]:
        counts: dict[str, int] = {}
        for iid in offer["items"]:
            counts[iid] = counts.get(iid, 0) + 1
        for iid, cnt in counts.items():
            it = get_equipment_by_id(iid)
            _, enh = split_item_ref(iid)
            label = format_item_name(it, enh) if it else iid
            lines.append(f"• {label} x{cnt}")
    else:
        lines.append("장비: 없음")
    return "\n".join(lines)


def build_trade_view(trade: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    ua, ub = trade["userA"], trade["userB"]
    ca = " [확인완료]" if trade["confirmed"][ua] else ""
    cb = " [확인완료]" if trade["confirmed"][ub] else ""
    embed = discord.Embed(
        color=COLORS["warning"],
        title=f"거래 진행 중 — {trade['nameA']} ↔ {trade['nameB']}",
        description="양측 모두 **[거래 확인]**을 누르면 교환이 완료됩니다. 조건이 변경되면 확인이 초기화됩니다.",
    )
    embed.add_field(name=f"{trade['nameA']}{ca}", value=_format_offer(trade["offers"][ua]), inline=False)
    embed.add_field(name=f"{trade['nameB']}{cb}", value=_format_offer(trade["offers"][ub]), inline=False)
    view = _new_view()
    view.add_item(discord.ui.Button(custom_id=f"trd:{trade['id']}:open_edit", label="내 제안 설정", style=discord.ButtonStyle.primary))
    view.add_item(discord.ui.Button(custom_id=f"trd:{trade['id']}:confirm", label="거래 확인", style=discord.ButtonStyle.success))
    view.add_item(discord.ui.Button(custom_id=f"trd:{trade['id']}:cancel", label="거래 취소", style=discord.ButtonStyle.danger))
    return embed, view


def build_trade_editor_view(trade: dict[str, Any], player: dict[str, Any]) -> tuple[str, discord.ui.View]:
    uid = str(player["userId"])
    offer = trade["offers"][uid]
    view = _new_view()
    # row 0: 골드 조정
    for delta, label in ((100, "+100G"), (500, "+500G"), (1000, "+1000G"), (-100, "-100G")):
        view.add_item(discord.ui.Button(custom_id=f"trd:{trade['id']}:gold:{delta}", label=label, style=discord.ButtonStyle.secondary, row=0))
    view.add_item(discord.ui.Button(custom_id=f"trd:{trade['id']}:clear", label="초기화", style=discord.ButtonStyle.danger, row=0))

    # row 1: 보유 장비 추가
    counts: dict[str, int] = {}
    for iid in player["inventory"]:
        counts[iid] = counts.get(iid, 0) + 1
    lock_counts: dict[str, int] = {}
    for lid in player.get("lockedItems") or []:
        lock_counts[lid] = lock_counts.get(lid, 0) + 1
    opts = []
    for iid, cnt in list(counts.items())[:25]:
        rem = cnt - lock_counts.get(iid, 0) - offer["items"].count(iid)
        if rem <= 0:
            continue
        it = get_equipment_by_id(iid)
        _, enh = split_item_ref(iid)
        if it:
            opts.append(discord.SelectOption(label=f"{format_item_name(it, enh)} (남음 {rem})"[:100], value=iid, description=f"{SLOT_LABELS[it['slot']]} · Lv.{it['levelReq']}"[:100]))
    if opts:
        view.add_item(discord.ui.Select(custom_id=f"trd:{trade['id']}:add_item", placeholder="올릴 장비 선택 (최대 5개)", options=opts, row=1))

    summary = f"**현재 내 제안** (보유 골드 {player['gold']} G)\n{_format_offer(offer)}"
    return summary, view


def build_trade_done_embed(trade: dict[str, Any]) -> discord.Embed:
    ua, ub = trade["userA"], trade["userB"]
    embed = discord.Embed(color=COLORS["success"], title="거래 완료!", description=f"**{trade['nameA']}** ↔ **{trade['nameB']}**\n교환이 완료되었습니다.")
    embed.add_field(name=f"{trade['nameA']} → 지급", value=_format_offer(trade["offers"][ua]), inline=False)
    embed.add_field(name=f"{trade['nameB']} → 지급", value=_format_offer(trade["offers"][ub]), inline=False)
    return embed


# ── 정령사 전용 UI ─────────────────────────────────────────────────────

def build_spirits_view(
    player: dict[str, Any],
    selected_id: str | None = None,
    feedback: str | None = None,
) -> tuple[discord.Embed, discord.ui.View]:
    spirits: list[dict[str, Any]] = list(player.get("spirits") or [])
    max_slots = max(1, int(player.get("spiritMaxSlots", 1) or 1))
    mult = get_spirit_slot_multiplier(max_slots)
    gold = int(player.get("gold", 0))

    selected: dict[str, Any] | None = None
    if spirits:
        if selected_id:
            selected = next((sp for sp in spirits if sp.get("id") == selected_id), None)
        if not selected:
            selected = spirits[0]

    header = (
        f"태생 계약 한도: **{len(spirits)}/{max_slots}마리** (정령 위력 **x{mult:g}**)\n"
        f"보유 골드: **{gold:,} G** · 계약 비용: **{SPIRIT_CONTRACT_GOLD_COST:,} G**\n"
        "속성: 🔥화염(화상) · ❄️빙하(빙결) · ⚡뇌전(마비) · 🌪️폭풍(출혈) · 🪨대지(방어막)"
    )
    if feedback:
        header = f"> {feedback}\n\n{header}"

    embed = discord.Embed(
        color=COLORS["info"] if not feedback else COLORS["success"],
        title=f"{player['name']} · 정령의 서",
        description=header,
    )

    if spirits:
        roster = "\n".join(
            ("▶ " if selected and sp.get("id") == selected.get("id") else "• ") + format_spirit_line(sp, max_slots)
            for sp in spirits
        )
        embed.add_field(name="계약된 정령 목록", value=roster[:1024], inline=False)
    else:
        embed.add_field(
            name="계약된 정령 목록",
            value="아직 계약한 정령이 없습니다. (정령 0마리 = 보유 스킬 없음)\n아래 **[정령 계약]** 버튼으로 첫 정령과 계약해 보세요!",
            inline=False,
        )

    if selected:
        cur_g = max(0, min(len(SPIRIT_GRADES) - 1, int(selected.get("grade", 0))))
        og = max(0, min(cur_g, int(selected.get("originGrade", cur_g))))
        steps = max(0, cur_g - og)
        el = SPIRIT_ELEMENTS.get(selected.get("element", "fire"), SPIRIT_ELEMENTS["fire"])
        lv = int(selected.get("level", 1))
        aff = int(selected.get("affinity", 0))
        pw = compute_spirit_power(selected, max_slots)
        train_cost = spirit_train_cost(selected)
        sk = selected.get("skill") if isinstance(selected.get("skill"), dict) else None
        charges = int(selected.get("skillDesignCharges", 0))
        detail_lines = [
            f"선택 정령: {format_spirit_badge(selected)}",
            f"핵심 효과: **{el['role']}**",
            f"위력: **x{pw:.2f}** (성장 승급 보너스 **+{steps * 12}%** · Lv.{lv}/{SPIRIT_MAX_LEVEL} · 유대 {aff}/100)",
        ]
        if sk:
            ai_badge = " [개화]" if sk.get("aiGenerated") else " [기본 스킬]"
            detail_lines.append(
                f"고유 스킬: **{sk['name']}**{ai_badge} (기력 {sk.get('stmCost', 0)} · 쿨 {sk.get('cooldown', 0)}T)\n  └ {sk.get('description', '')}"
            )
        detail_lines.append(f"스킬 개화 기회: **{charges}회** *(계약·승급·5레벨 성장마다 +1)*")
        detail_lines.append(f"훈련 비용: **{train_cost:,} G** (+EXP · 유대 +5)")
        if cur_g < len(SPIRIT_GRADES) - 1:
            g_cfg = SPIRIT_GRADES[cur_g]
            nxt_name = SPIRIT_GRADES[cur_g + 1]["name"]
            detail_lines.append(
                f"다음 승급 (**{g_cfg['name']} → {nxt_name}**): Lv.{g_cfg['reqLevel']} · 유대 {g_cfg['reqAffinity']} · **{g_cfg['promoteGold']:,} G**"
            )
        else:
            detail_lines.append("최고 등급(**최상급**)에 도달했습니다.")
        embed.add_field(name="선택 정령 상세", value="\n".join(detail_lines)[:1024], inline=False)

    embed.set_footer(text="정령 1마리 = 고유 스킬 1개 (정령 없음 = 스킬 없음) · 계약/승급/5레벨 성장 시 스킬 개화 해금")

    view = _new_view()
    uid = player["userId"]
    btn_row = 0
    if spirits:
        options = []
        for sp in spirits[:25]:
            el = SPIRIT_ELEMENTS.get(sp.get("element", "fire"), SPIRIT_ELEMENTS["fire"])
            g_name = SPIRIT_GRADES[max(0, min(len(SPIRIT_GRADES) - 1, int(sp.get("grade", 0))))]["name"]
            pw = compute_spirit_power(sp, max_slots)
            options.append(
                discord.SelectOption(
                    label=f"{el['emoji']} {sp['name']} ({el['name']} · {g_name})"[:100],
                    value=sp["id"],
                    description=f"Lv.{sp.get('level', 1)} · 유대 {sp.get('affinity', 0)} · 위력 x{pw:.2f}"[:100],
                    default=bool(selected and sp.get("id") == selected.get("id")),
                )
            )
        view.add_item(
            discord.ui.Select(
                custom_id=_cid(uid, "spirit_pick"),
                placeholder="관리할 정령 선택",
                options=options,
                row=0,
            )
        )
        btn_row = 1

    can_contract = len(spirits) < max_slots and gold >= SPIRIT_CONTRACT_GOLD_COST
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(uid, "spirit_contract"),
            label=f"정령 계약 ({SPIRIT_CONTRACT_GOLD_COST:,}G)",
            style=discord.ButtonStyle.success,
            disabled=not can_contract,
            row=btn_row,
        )
    )

    sid = selected["id"] if selected else "none"
    train_cost = spirit_train_cost(selected) if selected else 0
    can_train = bool(selected) and gold >= train_cost
    can_promote = False
    if selected:
        cur_g = int(selected.get("grade", 0))
        if cur_g < len(SPIRIT_GRADES) - 1:
            g_cfg = SPIRIT_GRADES[cur_g]
            can_promote = (
                int(selected.get("level", 1)) >= int(g_cfg["reqLevel"])
                and int(selected.get("affinity", 0)) >= int(g_cfg["reqAffinity"])
                and gold >= int(g_cfg["promoteGold"])
            )

    view.add_item(
        discord.ui.Button(
            custom_id=_cid(uid, "spirit_rename_modal", sid),
            label="이름 변경",
            style=discord.ButtonStyle.secondary,
            disabled=not bool(selected),
            row=btn_row,
        )
    )
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(uid, "spirit_train", sid),
            label=f"훈련 ({train_cost:,}G)" if selected else "훈련",
            style=discord.ButtonStyle.primary,
            disabled=not can_train,
            row=btn_row,
        )
    )
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(uid, "spirit_promote", sid),
            label="승급",
            style=discord.ButtonStyle.primary,
            disabled=not can_promote,
            row=btn_row,
        )
    )
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(uid, "spirit_release_ask", sid),
            label="방생",
            style=discord.ButtonStyle.danger,
            disabled=not bool(selected),
            row=btn_row,
        )
    )
    charges = int(selected.get("skillDesignCharges", 0)) if selected else 0
    ai_label = f"✨ 스킬 개화 ({charges}회)" if charges > 0 else "✨ 스킬 개화 (계약·성장 시 해금)"
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(uid, "spirit_skill_modal", sid),
            label=ai_label[:80],
            style=discord.ButtonStyle.success if charges > 0 else discord.ButtonStyle.secondary,
            disabled=not (selected and charges > 0),
            row=btn_row + 1,
        )
    )
    return embed, view


def build_spirit_release_confirm_view(player: dict[str, Any], spirit: dict[str, Any]) -> tuple[discord.Embed, discord.ui.View]:
    max_slots = max(1, int(player.get("spiritMaxSlots", 1) or 1))
    embed = discord.Embed(
        color=COLORS["danger"],
        title="정령 방생 확인",
        description=(
            f"{format_spirit_line(spirit, max_slots)}\n\n"
            "계약을 해지하면 정령의 **레벨·유대감·승급 성장 보너스가 영구적으로 사라집니다**.\n"
            "정말로 방생하시겠습니까?"
        ),
    )
    view = _new_view()
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(player["userId"], "spirit_release_confirm", spirit["id"]),
            label="방생 확정",
            style=discord.ButtonStyle.danger,
        )
    )
    view.add_item(
        discord.ui.Button(
            custom_id=_cid(player["userId"], "spirit_release_cancel", spirit["id"]),
            label="취소",
            style=discord.ButtonStyle.secondary,
        )
    )
    return embed, view

