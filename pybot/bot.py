"""FANTASY — discord.py v2 봇 본체 (슬래시 명령어 & 컴포넌트 라우팅)."""

from __future__ import annotations

import asyncio
import os
import time
import traceback
from typing import Any

import discord
from discord import app_commands

from .combat import (
    accept_pvp_invite,
    accept_spirit_lake,
    clear_active_combat,
    clear_all_sessions,
    create_party_room,
    create_pvp_invite,
    create_solo_combat,
    cycle_combat_target,
    decline_pvp_invite,
    delete_party_room,
    dismiss_spirit_lake,
    fill_party_with_ai,
    flee_session,
    forfeit_pvp_session,
    get_active_combat,
    get_party_room,
    get_pvp_invite,
    get_pvp_session,
    get_session_by_id,
    join_party_room,
    leave_party_room,
    resolve_combat_round,
    resolve_pvp_round,
    start_dungeon_combat,
    step_combat_turn,
    submit_party_action,
    submit_pvp_action,
)
from .formulas import (
    admin_set_player_class,
    attempt_enhance_slot,
    can_equip_item,
    compute_derived_stats,
    craft_recipe,
    create_new_player,
    ensure_hidden_promotions,
    get_engraving_slot_count,
    reset_player_stats,
)
from .game_data import (
    ADVANCEMENT_LEVELS,
    COLORS,
    DAILY_COOLDOWN_MS,
    DUNGEONS,
    EQUIP_SLOTS,
    HIDDEN_CLASS_IDS,
    MAX_CHARACTER_SLOTS,
    MONSTERS,
    SPIRIT_ELEMENTS,
    START_STAT_POINTS,
    STAT_META,
    STAT_POINTS_PER_LEVEL,
    STARTER_CLASS,
    find_advancement_node,
    format_item_name,
    get_all_classes,
    get_class_meta,
    get_class_rarity,
    get_consumable_by_id,
    get_engraving_by_id,
    get_equipment_by_id,
    is_hidden_class,
    is_rare_class,
    split_item_ref,
)
from .storage import (
    SCHEDULED_RESET_AT,
    delete_player_in_slot,
    get_account,
    get_all_players,
    get_or_create_account,
    get_player,
    get_player_in_slot,
    get_scheduled_reset_delay,
    load_data,
    run_scheduled_reset_if_due,
    set_player,
    set_player_in_slot,
    switch_active_slot,
)
from .trade import (
    accept_trade,
    add_trade_item,
    adjust_trade_gold,
    cancel_trade,
    clear_all_trades,
    clear_trade_offer,
    confirm_trade,
    create_trade,
    get_trade,
    get_trade_player,
    has_active_trade,
)
from .spirits import (
    contract_new_spirit,
    ensure_spiritist_fields,
    generate_spirit_skill_with_ai,
    promote_spirit,
    release_spirit,
    rename_spirit,
    train_spirit,
)
from .ui import (
    build_advancement_view,
    build_classes_view,
    build_combat_view,
    build_craft_view,
    build_drop_table_view,
    build_dungeon_lobby_view,
    build_dungeon_picker_view,
    build_enhance_view,
    build_engraving_confirm_view,
    build_engravings_view,
    build_equip_view,
    build_help_embed,
    build_hunt_picker_view,
    build_leaderboard_view,
    build_party_action_picker_view,
    build_pvp_action_picker_view,
    build_pvp_combat_view,
    build_pvp_invite_view,
    build_pvp_result_view,
    build_rest_embed,
    build_result_view,
    build_shop_view,
    build_skills_view,
    build_slot_delete_confirm_view,
    build_slot_view,
    build_spirit_release_confirm_view,
    build_spirits_view,
    build_stat_reset_confirm_view,
    build_stats_view,
    build_status_view,
    build_trade_done_embed,
    build_trade_editor_view,
    build_trade_invite_view,
    build_trade_view,
    normalize_shop_qty_mode,
    resolve_shop_buy_count,
)


class _ShopQtyModal(discord.ui.Modal, title="구매 수량 입력"):
    qty_input = discord.ui.TextInput(
        label="구매 수량 (1~999 또는 최대)",
        placeholder="예: 10, 25, 최대",
        max_length=10,
        required=True,
    )

    def __init__(self, owner_id: str, tab: str) -> None:
        super().__init__()
        self.owner_id = owner_id
        self.tab = tab

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if str(interaction.user.id) != self.owner_id:
            await interaction.response.send_message("본인의 상점 메뉴만 조작할 수 있습니다.", ephemeral=True)
            return
        raw = (self.qty_input.value or "").strip().lower()
        if raw in ("max", "최대", "올인"):
            qty_mode = "max"
        elif raw.isdigit() and 1 <= int(raw) <= 999:
            qty_mode = str(int(raw))
        else:
            await interaction.response.send_message("1~999 사이의 숫자 또는 '최대'를 입력해 주세요.", ephemeral=True)
            return
        player = get_player(self.owner_id)
        if not player:
            await interaction.response.send_message("캐릭터 정보를 찾을 수 없습니다.", ephemeral=True)
            return
        embed, view = build_shop_view(player, self.tab, qty_mode)
        if interaction.message is not None:
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
        else:
            await interaction.response.send_message(**_edit_kwargs(embed, view), ephemeral=True)


def toggle_item_lock(player: dict[str, Any], item_ref: str) -> tuple[bool, str]:
    """가방 내 해당 장비의 잠금 상태를 토글한다. (거래·판매·일괄판매 보호)"""
    inv = player.get("inventory") or []
    owned = inv.count(item_ref)
    if owned <= 0:
        return False, "가방에 없는 장비입니다."
    item = get_equipment_by_id(item_ref)
    _, enh = split_item_ref(item_ref)
    name = format_item_name(item, enh) if item else item_ref
    locks = player.setdefault("lockedItems", [])
    if item_ref in locks:
        player["lockedItems"] = [x for x in locks if x != item_ref]
        return True, f"🔓 {name} 잠금 해제 완료!"
    locks.extend([item_ref] * owned)
    return True, f"🔒 {name} ({owned}개) 잠금 완료! (판매·거래 보호)"


def bulk_sell_by_level(
    player: dict[str, Any],
    max_level: int,
    *,
    include_enhanced: bool = False,
) -> tuple[int, int, int, int]:
    """가방 내 max_level 이하 장비를 일괄 판매한다. (착용 장비·잠금 장비 제외, 기본 강화 장비 보호)"""
    kept: list[str] = []
    sold_count = 0
    total_gold = 0
    skipped_enh = 0
    skipped_locked = 0
    lock_pool: dict[str, int] = {}
    for lid in player.get("lockedItems") or []:
        lock_pool[lid] = lock_pool.get(lid, 0) + 1
    for iid in list(player.get("inventory") or []):
        item = get_equipment_by_id(iid)
        _, enh = split_item_ref(iid)
        if lock_pool.get(iid, 0) > 0:
            lock_pool[iid] -= 1
            kept.append(iid)
            if item and int(item.get("levelReq", 1)) <= max_level:
                skipped_locked += 1
            continue
        if item and int(item.get("levelReq", 1)) <= max_level:
            if enh > 0 and not include_enhanced:
                kept.append(iid)
                skipped_enh += 1
                continue
            sold_count += 1
            total_gold += round(item["price"] * 0.5)
        else:
            kept.append(iid)
    player["inventory"] = kept
    player["gold"] = int(player.get("gold", 0)) + total_gold
    return sold_count, total_gold, skipped_enh, skipped_locked


def _format_bulk_sell_summary(
    max_level: int,
    sold_count: int,
    total_gold: int,
    skipped_enh: int,
    skipped_locked: int = 0,
) -> str:
    skips = []
    if skipped_locked > 0:
        skips.append(f"잠금 장비 {skipped_locked}개")
    if skipped_enh > 0:
        skips.append(f"강화 장비 {skipped_enh}개")
    skip_txt = f" ({', '.join(skips)} 제외)" if skips else ""
    if sold_count <= 0:
        if skips:
            return f"Lv.{max_level} 이하 판매 대상이 없습니다.{skip_txt}"
        return f"Lv.{max_level} 이하 판매할 장비가 가방에 없습니다."
    return f"Lv.{max_level} 이하 장비 {sold_count}개 일괄 판매 완료! (+{total_gold:,} G){skip_txt}"


class _BulkSellModal(discord.ui.Modal, title="장비 일괄 판매"):
    level_input = discord.ui.TextInput(
        label="판매할 최대 장비 레벨 (n렙 이하)",
        placeholder="예: 10, 15, 20",
        max_length=3,
        required=True,
    )
    include_enh_input = discord.ui.TextInput(
        label="강화 장비 포함 여부 (포함 / 제외)",
        default="제외",
        placeholder="제외 또는 포함",
        max_length=6,
        required=False,
    )

    def __init__(self, owner_id: str) -> None:
        super().__init__()
        self.owner_id = owner_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if str(interaction.user.id) != self.owner_id:
            await interaction.response.send_message("본인의 장비 메뉴만 조작할 수 있습니다.", ephemeral=True)
            return
        raw_lv = (self.level_input.value or "").strip()
        if not raw_lv.isdigit() or not (1 <= int(raw_lv) <= 50):
            await interaction.response.send_message("1~50 사이의 레벨 숫자를 입력해 주세요.", ephemeral=True)
            return
        max_lv = int(raw_lv)
        raw_enh = (self.include_enh_input.value or "").strip().lower()
        include_enh = raw_enh in ("포함", "y", "yes", "true", "1", "o")
        player = get_player(self.owner_id)
        if not player:
            await interaction.response.send_message("캐릭터 정보를 찾을 수 없습니다.", ephemeral=True)
            return
        sold, gain, skipped_enh, skipped_locked = bulk_sell_by_level(player, max_lv, include_enhanced=include_enh)
        if sold > 0:
            set_player(player)
        embed, view = build_equip_view(player)
        embed.set_footer(text=_format_bulk_sell_summary(max_lv, sold, gain, skipped_enh, skipped_locked))
        if interaction.message is not None:
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
        else:
            await interaction.response.send_message(**_edit_kwargs(embed, view), ephemeral=True)


class _SpiritRenameModal(discord.ui.Modal, title="정령 이름 짓기"):
    name_input = discord.ui.TextInput(
        label="새 정령 이름 (1~16자)",
        placeholder="예: 이그니스, 설화, 천둥이",
        max_length=16,
        required=True,
    )

    def __init__(self, owner_id: str, spirit_id: str, current_name: str = "") -> None:
        super().__init__()
        self.owner_id = owner_id
        self.spirit_id = spirit_id
        if current_name:
            self.name_input.default = current_name[:16]

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if str(interaction.user.id) != self.owner_id:
            await interaction.response.send_message("본인의 정령만 이름을 바꿀 수 있습니다.", ephemeral=True)
            return
        player = get_player(self.owner_id)
        if not player:
            await interaction.response.send_message("캐릭터 정보를 찾을 수 없습니다.", ephemeral=True)
            return
        ok, msg = rename_spirit(player, self.spirit_id, self.name_input.value)
        if not ok:
            await interaction.response.send_message(msg, ephemeral=True)
            return
        set_player(player)
        embed, view = build_spirits_view(player, selected_id=self.spirit_id, feedback=msg)
        if interaction.message is not None:
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
        else:
            await interaction.response.send_message(**_edit_kwargs(embed, view), ephemeral=True)


class _SpiritSkillAIModal(discord.ui.Modal, title="스킬 개화"):
    desc_input = discord.ui.TextInput(
        label="원하는 스킬 설명 (3~250자)",
        style=discord.TextStyle.paragraph,
        placeholder="예: 적 전체를 휩쓰는 2연타 폭풍 참격으로 깊은 출혈을 남기는 스킬",
        min_length=3,
        max_length=250,
        required=True,
    )

    def __init__(self, owner_id: str, spirit_id: str, spirit_name: str = "") -> None:
        super().__init__()
        self.owner_id = owner_id
        self.spirit_id = spirit_id
        if spirit_name:
            self.title = f"스킬 개화 — {spirit_name}"[:45]

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if str(interaction.user.id) != self.owner_id:
            await interaction.response.send_message("본인의 정령 스킬만 제작할 수 있습니다.", ephemeral=True)
            return
        await interaction.response.defer(thinking=True, ephemeral=True)
        player = get_player(self.owner_id)
        if not player:
            await interaction.followup.send("캐릭터 정보를 찾을 수 없습니다.", ephemeral=True)
            return
        ok, msg, _ = await asyncio.to_thread(
            generate_spirit_skill_with_ai,
            player,
            self.spirit_id,
            self.desc_input.value,
        )
        if not ok:
            await interaction.followup.send(msg, ephemeral=True)
            return
        set_player(player)
        embed, view = build_spirits_view(player, selected_id=self.spirit_id, feedback=msg)
        if interaction.message is not None:
            try:
                await interaction.message.edit(embed=embed, view=view)
            except Exception:
                pass
        await interaction.followup.send(**_send_kwargs(embed, view), ephemeral=True)


def _send_kwargs(embed: discord.Embed, view: discord.ui.View | None) -> dict[str, Any]:
    return {"embed": embed, "view": view} if view is not None else {"embed": embed}


def _edit_kwargs(embed: discord.Embed, view: discord.ui.View | None) -> dict[str, Any]:
    return {"embed": embed, "view": view}


def allocate_stat(player: dict[str, Any], key: str, amount: int) -> str | None:
    if key not in STAT_META:
        return "올바른 스탯 항목이 아닙니다."
    if player.get("classId") == "golem" and key in ("physAtk", "magAtk", "stm"):
        return "골렘([부동(不動)])은 물리/마법 공격 및 기력 스탯에 투자할 수 없습니다. (기력은 체력으로 전환됩니다)"
    if amount <= 0:
        return "투자 수치는 1 이상이어야 합니다."
    if player["statPoints"] < amount:
        return f"잔여 스탯 포인트가 부족합니다. (현재 {player['statPoints']} pt)"
    player["baseStats"][key] += amount
    player["statPoints"] -= amount
    d = compute_derived_stats(player)
    if key == "vit":
        player["hp"] = min(d["maxHp"], player["hp"] + amount * 14)
    if key == "stm":
        player["stm"] = min(d["maxStm"], player["stm"] + amount * 6)
    set_player(player)
    return None


class FantasyRpgBot(discord.Client):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self._reset_task: asyncio.Task[None] | None = None
        self._register_commands()

    async def _scheduled_reset_worker(self) -> None:
        while True:
            delay = get_scheduled_reset_delay()
            if delay is None:
                return
            if delay > 0:
                await asyncio.sleep(min(delay, 3600.0))
                continue
            if run_scheduled_reset_if_due():
                clear_all_sessions()
                clear_all_trades()
                print(
                    f"[저장소] 예정된 자정 초기화({SCHEDULED_RESET_AT.strftime('%Y-%m-%d %H:%M:%S KST')})를 완료했습니다."
                )
            return

    async def setup_hook(self) -> None:
        load_data()
        if get_scheduled_reset_delay() is not None:
            self._reset_task = asyncio.create_task(self._scheduled_reset_worker())
        guild_id = os.environ.get("DISCORD_GUILD_ID", "").strip()
        if guild_id and guild_id.isdigit():
            guild = discord.Object(id=int(guild_id))
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            print(f"[동기화] 테스트 서버({guild_id}) 슬래시 명령어 {len(synced)}개 등록 완료.")
        else:
            synced = await self.tree.sync()
            print(f"[동기화] 글로벌 슬래시 명령어 {len(synced)}개 등록 완료.")

    async def close(self) -> None:
        if self._reset_task is not None and not self._reset_task.done():
            self._reset_task.cancel()
        await super().close()

    async def on_ready(self) -> None:
        print(f"{self.user} 온라인 — FANTASY Python RPG 봇")

    async def _require_player(self, interaction: discord.Interaction) -> dict[str, Any] | None:
        p = get_player(interaction.user.id)
        if not p:
            await interaction.response.send_message(
                "아직 생성된 캐릭터가 없습니다. `/시작` 명령어로 모험가를 생성하세요.",
                ephemeral=True,
            )
            return None
        if ensure_hidden_promotions(p):
            d = compute_derived_stats(p)
            p["hp"] = d["maxHp"]
            p["stm"] = d["maxStm"]
            set_player(p)
        return p

    async def _update_shared_dungeon_msg(self, session: dict[str, Any], embed: discord.Embed, view: discord.ui.View | None) -> None:
        ch_id = session.get("channelId")
        msg_id = session.get("messageId")
        if not ch_id or not msg_id:
            return
        try:
            channel = self.get_channel(int(ch_id)) or await self.fetch_channel(int(ch_id))
            msg = await channel.fetch_message(int(msg_id))
            await msg.edit(embed=embed, view=view)
        except Exception as err:
            print(f"[shared] 공유 메시지 갱신 실패: {err}")

    async def _handle_pvp_invite_button(self, interaction: discord.Interaction, custom_id: str) -> None:
        parts = custom_id.split(":")
        if len(parts) < 3:
            await interaction.response.send_message("올바르지 않은 버튼입니다.", ephemeral=True)
            return
        inv_id, action = parts[1], parts[2]
        if action == "decline":
            inv = get_pvp_invite(inv_id)
            if not inv:
                await interaction.response.send_message("만료되었거나 이미 취소된 대결 신청입니다.", ephemeral=True)
                return
            if str(interaction.user.id) not in (inv["challengerId"], inv["targetId"]):
                await interaction.response.send_message("결투 신청자 또는 대상자만 취소·거절할 수 있습니다.", ephemeral=True)
                return
            decline_pvp_invite(inv_id)
            await interaction.response.edit_message(
                embed=discord.Embed(color=COLORS["neutral"], title="대결 취소", description="결투 신청이 거절되었거나 취소되었습니다."),
                view=None,
            )
            return
        if action == "accept":
            session, err = accept_pvp_invite(inv_id, interaction.user.id)
            if err or not session:
                await interaction.response.send_message(err or "대결을 시작할 수 없습니다.", ephemeral=True)
                return
            session["channelId"] = interaction.channel_id
            session["messageId"] = interaction.message.id if interaction.message else None
            embed, view = build_pvp_combat_view(session)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

    async def _handle_pvp_combat_button(self, interaction: discord.Interaction, custom_id: str) -> None:
        parts = custom_id.split(":")
        if len(parts) < 3:
            await interaction.response.send_message("올바르지 않은 버튼입니다.", ephemeral=True)
            return
        session_id, action = parts[1], parts[2]
        param = ":".join(parts[3:])
        session = get_pvp_session(session_id)
        if not session:
            await interaction.response.send_message("종료되었거나 만료된 결투입니다.", ephemeral=True)
            return
        fighter = next((f for f in session["fighters"] if f["userId"] == str(interaction.user.id)), None)
        if not fighter:
            await interaction.response.send_message("이 결투의 참여자만 조작할 수 있습니다.", ephemeral=True)
            return

        if action == "open":
            view = build_pvp_action_picker_view(session, fighter)
            await interaction.response.send_message(
                f"**{fighter['name']}** — 이번 턴 행동을 선택하세요. (HP {fighter['hp']}/{fighter['maxHp']} · 기력 {fighter['stm']}/{fighter['maxStm']})",
                view=view,
                ephemeral=True,
            )
            return

        if action == "forfeit":
            res = forfeit_pvp_session(session, interaction.user.id)
            embed, view = build_pvp_result_view(res)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "act":
            sub = submit_pvp_action(session, interaction.user.id, param)
            if sub["error"]:
                await interaction.response.send_message(sub["error"], ephemeral=True)
                return
            if sub["allReady"]:
                res = resolve_pvp_round(session)
                embed, view = build_pvp_combat_view(session) if res["status"] == "continue" else build_pvp_result_view(res)
                await interaction.response.edit_message(content="양측 선택 완료! 이번 턴이 진행되었습니다.", view=None)
                await self._update_shared_dungeon_msg(session, embed, view)
                return
            await interaction.response.edit_message(content="행동 선택 완료! 상대를 기다리는 중입니다.", view=None)
            embed, view = build_pvp_combat_view(session)
            await self._update_shared_dungeon_msg(session, embed, view)
            return

    async def _handle_trade_button(self, interaction: discord.Interaction, custom_id: str) -> None:
        parts = custom_id.split(":")
        if len(parts) < 3:
            await interaction.response.send_message("올바르지 않은 버튼입니다.", ephemeral=True)
            return
        trade_id, action = parts[1], parts[2]
        param = ":".join(parts[3:])
        values = interaction.data.get("values") or [] if interaction.data else []
        trade = get_trade(trade_id)
        if not trade:
            await interaction.response.send_message("만료되었거나 종료된 거래입니다.", ephemeral=True)
            return
        uid = str(interaction.user.id)
        if uid not in (trade["userA"], trade["userB"]):
            await interaction.response.send_message("이 거래의 참여자만 조작할 수 있습니다.", ephemeral=True)
            return

        if action == "cancel":
            cancel_trade(trade_id)
            embed = discord.Embed(color=COLORS["neutral"], title="거래 취소", description="거래가 취소되었습니다.")
            if trade["status"] == "pending" or (interaction.message and interaction.message.id == trade.get("messageId")):
                await interaction.response.edit_message(embed=embed, view=None)
            else:
                await interaction.response.send_message("거래를 취소했습니다.", ephemeral=True)
                await self._update_shared_dungeon_msg(trade, embed, None)
            return

        if action == "accept":
            acc_trade, err = accept_trade(trade_id, uid)
            if err or not acc_trade:
                await interaction.response.send_message(err or "거래를 수락할 수 없습니다.", ephemeral=True)
                return
            acc_trade["channelId"] = interaction.channel_id
            acc_trade["messageId"] = interaction.message.id if interaction.message else None
            embed, view = build_trade_view(acc_trade)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if trade["status"] != "active":
            await interaction.response.send_message("아직 수락되지 않은 거래입니다.", ephemeral=True)
            return

        player = get_trade_player(trade, uid)
        if not player:
            await interaction.response.send_message("캐릭터를 찾을 수 없습니다.", ephemeral=True)
            return

        if action == "open_edit":
            summary, view = build_trade_editor_view(trade, player)
            await interaction.response.send_message(summary, view=view, ephemeral=True)
            return

        if action == "gold":
            err = adjust_trade_gold(trade, uid, int(param))
            if err:
                await interaction.response.send_message(err, ephemeral=True)
                return
            summary, view = build_trade_editor_view(trade, player)
            await interaction.response.edit_message(content=summary, view=view)
            embed, main_view = build_trade_view(trade)
            await self._update_shared_dungeon_msg(trade, embed, main_view)
            return

        if action == "clear":
            err = clear_trade_offer(trade, uid)
            if err:
                await interaction.response.send_message(err, ephemeral=True)
                return
            summary, view = build_trade_editor_view(trade, player)
            await interaction.response.edit_message(content=summary, view=view)
            embed, main_view = build_trade_view(trade)
            await self._update_shared_dungeon_msg(trade, embed, main_view)
            return

        if action == "add_item" and values:
            err = add_trade_item(trade, uid, values[0])
            if err:
                await interaction.response.send_message(err, ephemeral=True)
                return
            summary, view = build_trade_editor_view(trade, player)
            await interaction.response.edit_message(content=summary, view=view)
            embed, main_view = build_trade_view(trade)
            await self._update_shared_dungeon_msg(trade, embed, main_view)
            return

        if action == "confirm":
            done, err = confirm_trade(trade, uid)
            if err:
                await interaction.response.send_message(err, ephemeral=True)
                if get_trade(trade_id):
                    embed, main_view = build_trade_view(trade)
                    await self._update_shared_dungeon_msg(trade, embed, main_view)
                return
            if done:
                await interaction.response.edit_message(embed=build_trade_done_embed(trade), view=None)
                return
            embed, main_view = build_trade_view(trade)
            await interaction.response.edit_message(**_edit_kwargs(embed, main_view))
            return

    async def _handle_party_button(self, interaction: discord.Interaction, custom_id: str) -> None:
        _, room_id, action = custom_id.split(":", 2)
        room = get_party_room(room_id)
        if not room:
            await interaction.response.send_message("만료되었거나 해산된 파티방입니다.", ephemeral=True)
            return
        user = await self._require_player(interaction)
        if not user:
            return

        if action == "join":
            err = join_party_room(room, user)
            if err:
                await interaction.response.send_message(err, ephemeral=True)
                return
            embed, view = build_dungeon_lobby_view(room)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "leave":
            if room["hostId"] == str(interaction.user.id):
                delete_party_room(room["id"])
                await interaction.response.edit_message(
                    embed=discord.Embed(color=COLORS["neutral"], title="파티 해산", description="파티장이 방을 나가 파티가 해산되었습니다."),
                    view=None,
                )
                return
            leave_party_room(room, interaction.user.id)
            embed, view = build_dungeon_lobby_view(room)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if str(interaction.user.id) != room["hostId"]:
            await interaction.response.send_message("파티장만 실행할 수 있습니다.", ephemeral=True)
            return

        if action == "fill_ai":
            fill_party_with_ai(room)
            embed, view = build_dungeon_lobby_view(room)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "disband":
            delete_party_room(room["id"])
            await interaction.response.edit_message(
                embed=discord.Embed(color=COLORS["neutral"], title="파티 해산", description="파티 모집이 취소되었습니다."),
                view=None,
            )
            return

        if action == "start":
            if get_active_combat(room["hostId"]):
                await interaction.response.send_message("진행 중인 전투를 먼저 마쳐주세요.", ephemeral=True)
                return
            session = start_dungeon_combat(room)
            if not session:
                await interaction.response.send_message("참여자 중 이미 전투 중인 유저가 있어 던전을 시작할 수 없습니다.", ephemeral=True)
                return
            session["channelId"] = interaction.channel_id
            session["messageId"] = interaction.message.id if interaction.message else None
            embed, view = build_combat_view(session, user)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        await interaction.response.send_message("올바르지 않은 파티 요청입니다.", ephemeral=True)

    async def _handle_party_combat_button(self, interaction: discord.Interaction, custom_id: str) -> None:
        parts = custom_id.split(":")
        if len(parts) < 3:
            await interaction.response.send_message("올바르지 않은 버튼입니다.", ephemeral=True)
            return
        session_id = parts[1]
        action = parts[2]
        param = ":".join(parts[3:])

        session = get_session_by_id(session_id)
        if not session:
            await interaction.response.send_message("종료되었거나 만료된 파티 전투입니다.", ephemeral=True)
            return
        user = get_player(interaction.user.id)
        ally = next((a for a in session["allies"] if a.get("userId") == str(interaction.user.id)), None)
        if not user or not ally:
            await interaction.response.send_message("이 파티 던전의 참여자만 조작할 수 있습니다.", ephemeral=True)
            return

        if action == "open":
            if ally["hp"] <= 0:
                await interaction.response.send_message("전투불능 상태라 행동할 수 없습니다.", ephemeral=True)
                return
            view = build_party_action_picker_view(session, ally, user)
            await interaction.response.send_message(
                f"**{ally['name']}** — 이번 턴 행동을 선택하세요. (HP {ally['hp']}/{ally['maxHp']} · 기력 {ally['stm']}/{ally['maxStm']})",
                view=view,
                ephemeral=True,
            )
            return

        if action == "target":
            nxt = cycle_combat_target(session, interaction.user.id)
            view = build_party_action_picker_view(session, ally, user)
            t_label = f"현재 대상: **{nxt['name']}** (HP {nxt['hp']}/{nxt['maxHp']})" if nxt else "대상 없음"
            await interaction.response.edit_message(content=f"**{ally['name']}** — {t_label}", view=view)
            return

        if action == "act":
            res = submit_party_action(session, interaction.user.id, param)
            if res["error"]:
                await interaction.response.send_message(res["error"], ephemeral=True)
                return
            owner_player = get_player(session["ownerId"]) or user
            if res["allReady"]:
                outcome = resolve_combat_round(session, dict(session["pendingActions"]))
                embed, view = (
                    build_combat_view(session, owner_player)
                    if outcome["status"] == "continue"
                    else build_result_view(outcome, owner_player)
                )
                await interaction.response.edit_message(content="전원 선택 완료! 이번 턴이 진행되었습니다.", view=None)
                await self._update_shared_dungeon_msg(session, embed, view)
                return

            await interaction.response.edit_message(
                content=f"행동 선택 완료 ({res['readyCount']}/{res['totalLiving']}명 준비됨). 나머지 파티원을 기다리는 중입니다.",
                view=None,
            )
            embed, view = build_combat_view(session, owner_player)
            await self._update_shared_dungeon_msg(session, embed, view)
            return

        if str(interaction.user.id) != session["ownerId"]:
            await interaction.response.send_message("파티장만 실행할 수 있습니다.", ephemeral=True)
            return

        if action == "force":
            outcome = resolve_combat_round(session, dict(session["pendingActions"]))
            embed, view = build_combat_view(session, user) if outcome["status"] == "continue" else build_result_view(outcome, user)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "flee":
            outcome = flee_session(session)
            embed, view = build_result_view(outcome, user)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        await interaction.response.send_message("올바르지 않은 파티 전투 요청입니다.", ephemeral=True)

    async def _handle_rpg_component(self, interaction: discord.Interaction, custom_id: str) -> None:
        parts = custom_id.split(":")
        if len(parts) < 3:
            await interaction.response.send_message("올바르지 않은 버튼입니다.", ephemeral=True)
            return
        owner_id = parts[1]
        action = parts[2]
        param = ":".join(parts[3:])
        values = interaction.data.get("values") or [] if interaction.data else []

        if str(interaction.user.id) != owner_id:
            await interaction.response.send_message("본인의 메뉴만 조작할 수 있습니다.", ephemeral=True)
            return

        # 슬롯 생성/전환
        if action == "slot_create":
            idx = int(param)
            if idx not in (0, 1):
                return
            if get_player_in_slot(owner_id, idx):
                await interaction.response.send_message(f"슬롯 {idx + 1}에는 이미 캐릭터가 있습니다.", ephemeral=True)
                return
            p = create_new_player(owner_id, interaction.user.display_name, idx)
            set_player_in_slot(owner_id, idx, p)
            embed, view = build_status_view(p)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "slot_switch":
            if not param.isdigit():
                await interaction.response.send_message("올바르지 않은 슬롯입니다.", ephemeral=True)
                return
            if has_active_trade(owner_id):
                await interaction.response.send_message("거래 진행(대기) 중에는 캐릭터 슬롯을 전환할 수 없습니다.", ephemeral=True)
                return
            active = get_active_combat(owner_id)
            if active and active["mode"] == "dungeon" and len(active.get("participantIds") or []) > 1:
                await interaction.response.send_message("파티 던전 진행 중에는 캐릭터 슬롯을 전환할 수 없습니다.", ephemeral=True)
                return
            clear_active_combat(owner_id)
            switched = switch_active_slot(owner_id, int(param))
            if not switched:
                await interaction.response.send_message("비어 있는 슬롯입니다.", ephemeral=True)
                return
            embed, view = build_slot_view(owner_id, get_account(owner_id))
            embed.set_footer(text=f"슬롯 {int(param) + 1}({switched['name']}) 캐릭터로 전환했습니다.")
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "slot_delete_ask":
            idx = int(param) if param.isdigit() else -1
            target_p = get_player_in_slot(owner_id, idx)
            if not target_p:
                await interaction.response.send_message("비어 있는 슬롯입니다.", ephemeral=True)
                return
            if has_active_trade(owner_id):
                await interaction.response.send_message("거래 진행(대기) 중에는 캐릭터를 삭제할 수 없습니다.", ephemeral=True)
                return
            active = get_active_combat(owner_id)
            if active and active["mode"] == "dungeon" and len(active.get("participantIds") or []) > 1:
                await interaction.response.send_message("파티 던전 진행 중에는 캐릭터를 삭제할 수 없습니다.", ephemeral=True)
                return
            embed, view = build_slot_delete_confirm_view(owner_id, idx, target_p)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "slot_delete_cancel":
            embed, view = build_slot_view(owner_id, get_account(owner_id))
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "slot_delete_confirm":
            idx = int(param) if param.isdigit() else -1
            if has_active_trade(owner_id):
                await interaction.response.send_message("거래 진행(대기) 중에는 캐릭터를 삭제할 수 없습니다.", ephemeral=True)
                return
            active = get_active_combat(owner_id)
            if active and active["mode"] == "dungeon" and len(active.get("participantIds") or []) > 1:
                await interaction.response.send_message("파티 던전 진행 중에는 캐릭터를 삭제할 수 없습니다.", ephemeral=True)
                return
            deleted = delete_player_in_slot(owner_id, idx)
            if not deleted:
                await interaction.response.send_message("삭제할 캐릭터를 찾을 수 없습니다.", ephemeral=True)
                return
            clear_active_combat(owner_id)
            embed, view = build_slot_view(owner_id, get_account(owner_id))
            embed.set_footer(text=f"슬롯 {idx + 1}의 {deleted['name']} 캐릭터가 영구 삭제되었습니다.")
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        player = await self._require_player(interaction)
        if not player:
            return

        if action == "stat_pick" and values:
            err = allocate_stat(player, values[0], int(param) if param.isdigit() else 1)
            if err:
                await interaction.response.send_message(err, ephemeral=True)
                return
            embed, view = build_stats_view(player)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "stat_btn":
            if "_" not in param:
                await interaction.response.send_message("올바르지 않은 요청입니다.", ephemeral=True)
                return
            key, amt_str = param.split("_", 1)
            if not amt_str.isdigit():
                await interaction.response.send_message("올바르지 않은 수치입니다.", ephemeral=True)
                return
            err = allocate_stat(player, key, int(amt_str))
            if err:
                await interaction.response.send_message(err, ephemeral=True)
                return
            embed, view = build_stats_view(player)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "stat_reset_ask":
            if get_active_combat(owner_id):
                await interaction.response.send_message("전투 중에는 스탯을 초기화할 수 없습니다.", ephemeral=True)
                return
            embed, view = build_stat_reset_confirm_view(player)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "stat_reset_cancel":
            embed, view = build_stats_view(player)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "stat_reset_confirm":
            if get_active_combat(owner_id):
                await interaction.response.send_message("전투 중에는 스탯을 초기화할 수 없습니다.", ephemeral=True)
                return
            err = reset_player_stats(player)
            if err:
                await interaction.response.send_message(err, ephemeral=True)
                return
            set_player(player)
            embed, view = build_stats_view(player)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "equip_item" and values:
            iid = values[0]
            item = get_equipment_by_id(iid)
            _, enh = split_item_ref(iid)
            if not item or iid not in player["inventory"]:
                await interaction.response.send_message("해당 장비를 찾을 수 없습니다.", ephemeral=True)
                return
            if player["level"] < item["levelReq"]:
                await interaction.response.send_message(f"요구 레벨(Lv.{item['levelReq']})이 부족합니다.", ephemeral=True)
                return
            if not can_equip_item(player, item):
                await interaction.response.send_message("현재 직업은 착용할 수 없는 장비입니다.", ephemeral=True)
                return
            player["inventory"].remove(iid)
            prev = player["equipped"].get(item["slot"])
            if prev:
                player["inventory"].append(prev)
            player["equipped"][item["slot"]] = iid
            d = compute_derived_stats(player)
            player["hp"] = min(d["maxHp"], max(1, int(player.get("hp", d["maxHp"]))))
            player["stm"] = min(d["maxStm"], max(0, int(player.get("stm", d["maxStm"]))))
            set_player(player)
            embed, view = build_equip_view(player)
            embed.set_footer(text=f"{format_item_name(item, enh)} 장착 완료!")
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "sell_item" and values:
            iid = values[0]
            item = get_equipment_by_id(iid)
            _, enh = split_item_ref(iid)
            owned = player["inventory"].count(iid)
            if not item or owned <= 0:
                await interaction.response.send_message("판매할 장비를 찾을 수 없습니다.", ephemeral=True)
                return
            locked_cnt = (player.get("lockedItems") or []).count(iid)
            if owned - locked_cnt <= 0:
                await interaction.response.send_message("🔒 잠금된 장비입니다. 먼저 잠금을 해제해 주세요.", ephemeral=True)
                return
            gain = round(item["price"] * 0.5)
            player["inventory"].remove(iid)
            player["gold"] += gain
            set_player(player)
            embed, view = build_equip_view(player)
            embed.set_footer(text=f"{format_item_name(item, enh)} 판매 완료! (+{gain:,} G)")
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "toggle_lock" and values:
            ok, msg = toggle_item_lock(player, values[0])
            if not ok:
                await interaction.response.send_message(msg, ephemeral=True)
                return
            set_player(player)
            embed, view = build_equip_view(player)
            embed.set_footer(text=msg)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "bulk_sell_modal":
            await interaction.response.send_modal(_BulkSellModal(owner_id))
            return

        if action == "unequip_all":
            removed = 0
            for s in EQUIP_SLOTS:
                if player["equipped"].get(s):
                    player["inventory"].append(player["equipped"][s])
                    player["equipped"][s] = None
                    removed += 1
            d = compute_derived_stats(player)
            player["hp"] = min(d["maxHp"], max(1, int(player.get("hp", d["maxHp"]))))
            player["stm"] = min(d["maxStm"], max(0, int(player.get("stm", d["maxStm"]))))
            set_player(player)
            embed, view = build_equip_view(player)
            embed.set_footer(text=f"장비 {removed}개를 해제했습니다." if removed > 0 else "해제할 착용 장비가 없습니다.")
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "use_pot":
            pot = get_consumable_by_id(param)
            if not pot or player["consumables"].get(param, 0) <= 0:
                await interaction.response.send_message("보유한 물약이 없습니다.", ephemeral=True)
                return
            if pot.get("kind") == "ammo":
                await interaction.response.send_message("화살·총탄은 궁수/독왕 전투 공격 시 자동으로 사용됩니다.", ephemeral=True)
                return
            if pot.get("kind") == "material":
                await interaction.response.send_message("강화석은 `/강화` 명령어에서 사용하세요.", ephemeral=True)
                return
            d = compute_derived_stats(player)
            player["consumables"][param] -= 1
            parts = []
            if pot.get("restoreHp"):
                before = player["hp"]
                player["hp"] = min(d["maxHp"], player["hp"] + pot["restoreHp"])
                parts.append(f"HP +{player['hp'] - before}")
            if pot.get("restoreStm"):
                before = player["stm"]
                player["stm"] = min(d["maxStm"], player["stm"] + pot["restoreStm"])
                parts.append(f"기력 +{player['stm'] - before}")
            set_player(player)
            embed, view = build_equip_view(player)
            embed.set_footer(text=f"{pot['name']} 사용 완료!" + (f" ({' · '.join(parts)})" if parts else ""))
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "shop_tab":
            if "|" in param:
                next_tab, raw_qty = param.split("|", 1)
                qty_mode = normalize_shop_qty_mode(raw_qty)
            else:
                next_tab = param
                qty_mode = "1"
            embed, view = build_shop_view(player, next_tab, qty_mode)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "shop_qty":
            if "|" in param:
                next_tab, raw_qty = param.split("|", 1)
                qty_mode = normalize_shop_qty_mode(raw_qty)
            else:
                next_tab = "consumable"
                qty_mode = normalize_shop_qty_mode(param)
            embed, view = build_shop_view(player, next_tab, qty_mode)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "shop_qty_modal":
            target_tab = param if param in ("consumable", "ammo", "material") else "consumable"
            await interaction.response.send_modal(_ShopQtyModal(owner_id, target_tab))
            return

        if action == "buy_equip" and values:
            item = get_equipment_by_id(values[0])
            if not item or item.get("bossOnly"):
                await interaction.response.send_message("상점에서 구매할 수 없는 장비입니다. (보스 드롭 전용)", ephemeral=True)
                return
            if player["gold"] < item["price"]:
                await interaction.response.send_message(f"골드가 부족합니다. ({player['gold']}/{item['price']} G)", ephemeral=True)
                return
            player["gold"] -= item["price"]
            player["inventory"].append(item["id"])
            set_player(player)
            embed, view = build_shop_view(player, item["slot"])
            embed.set_footer(text=f"{item['name']} 구매 완료! (-{item['price']:,} G)")
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "buy_cons" and values:
            item = get_consumable_by_id(values[0])
            if not item:
                await interaction.response.send_message("없는 상품입니다.", ephemeral=True)
                return
            qty_mode = normalize_shop_qty_mode(param)
            buy_cnt = resolve_shop_buy_count(int(player["gold"]), int(item["price"]), qty_mode)
            if buy_cnt <= 0:
                await interaction.response.send_message(
                    f"골드가 부족합니다. ({player['gold']:,}/{item['price']:,} G)",
                    ephemeral=True,
                )
                return
            total_cost = int(item["price"]) * buy_cnt
            if player["gold"] < total_cost:
                await interaction.response.send_message(
                    f"골드가 부족합니다. ({player['gold']:,}/{total_cost:,} G)",
                    ephemeral=True,
                )
                return
            player["gold"] -= total_cost
            pack_qty = int(item.get("packQty", 1))
            total_qty = pack_qty * buy_cnt
            if item.get("kind") == "material":
                mid = item.get("materialId") or item["id"]
                mats = player.setdefault("materials", {})
                mats[mid] = int(mats.get(mid, 0)) + total_qty
                owned = mats[mid]
                unit_lbl = "개"
                next_tab = "material"
            else:
                player["consumables"][item["id"]] = int(player["consumables"].get(item["id"], 0)) + total_qty
                owned = player["consumables"][item["id"]]
                unit_lbl = "발" if item.get("kind") == "ammo" else "개"
                next_tab = "ammo" if item.get("kind") == "ammo" else "consumable"
            set_player(player)
            embed, view = build_shop_view(player, next_tab, qty_mode)
            embed.set_footer(text=f"{item['name']} x{total_qty:,} 구매 완료! (-{total_cost:,} G · 보유 {owned:,}{unit_lbl})")
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "preview_class" and values:
            embed, view = build_classes_view(player, values[0])
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "switch_class":
            await interaction.response.send_message(
                f"0차 모험가에서 Lv.{ADVANCEMENT_LEVELS['tier1']} 달성 후 `/전직` 명령어로 1차 직업(전사/궁수/마법사/사제)을 선택하세요.",
                ephemeral=True,
            )
            return

        if action == "advance_t1":
            if player["classId"] != STARTER_CLASS["id"]:
                if player["classId"] == "mimic":
                    await interaction.response.send_message("Lv.30 도달로 [흉내쟁이]가 되어 일반 전직을 진행할 수 없습니다.", ephemeral=True)
                elif is_hidden_class(player["classId"]):
                    await interaction.response.send_message("히든 직업 상태에서는 일반 전직을 진행할 수 없습니다.", ephemeral=True)
                elif is_rare_class(player["classId"]):
                    await interaction.response.send_message("이미 희귀 직업으로 각성했습니다.", ephemeral=True)
                else:
                    await interaction.response.send_message("이미 1차 전직을 완료했습니다.", ephemeral=True)
                return
            req_lv = ADVANCEMENT_LEVELS["tier1"]
            if player["level"] < req_lv:
                await interaction.response.send_message(f"아직 1차 전직 레벨(Lv.{req_lv})이 되지 않았습니다.", ephemeral=True)
                return
            if param not in ("warrior", "archer", "mage", "priest"):
                await interaction.response.send_message("올바르지 않은 1차 직업 선택입니다.", ephemeral=True)
                return
            meta = get_class_meta(param)
            player["classId"] = meta["id"]
            player["baseStats"] = dict(meta["baseStats"])
            # 1차 전직 시 시작 3스탯 + 레벨업 스탯 포인트를 전부 초기화해 자유 재분배 가능
            player["statPoints"] = (player["level"] - 1) * STAT_POINTS_PER_LEVEL + START_STAT_POINTS
            player["advancementTier1"] = None
            player["advancementTier2"] = None
            player["advancementTier3"] = None
            eq = meta.get("starterEquipmentIds") or {}
            default_gear = {"w_wooden_club", "a_linen_tunic"}
            for slot in ("weapon", "armor", "greaves"):
                starter_id = eq.get(slot)
                if not starter_id:
                    continue
                cur_id = player["equipped"].get(slot)
                cur_base, _ = split_item_ref(cur_id)
                inv_bases = {split_item_ref(x)[0] for x in player["inventory"]}
                if not cur_base or cur_base in default_gear:
                    player["equipped"][slot] = starter_id
                    if cur_id and cur_base in default_gear and cur_id != starter_id:
                        player["inventory"].append(cur_id)
                elif cur_base != starter_id and starter_id not in inv_bases:
                    player["inventory"].append(starter_id)
            d = compute_derived_stats(player)
            player["hp"] = d["maxHp"]
            player["stm"] = d["maxStm"]
            set_player(player)
            embed, view = build_advancement_view(player)
            embed.set_footer(text=f"1차 전직 완료: {meta['name']} (스탯 포인트가 전액 초기화되었습니다.)")
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "advance":
            tier_str, node_id = param.split("_", 1)
            tier_num = int(tier_str)
            if player["classId"] == STARTER_CLASS["id"]:
                await interaction.response.send_message("먼저 1차 전직(전사/궁수/마법사/사제)을 완료하면 바로 2차 전직을 선택할 수 있습니다.", ephemeral=True)
                return
            if is_rare_class(player["classId"]):
                await interaction.response.send_message("희귀 직업은 추가 전직을 진행할 수 없습니다.", ephemeral=True)
                return
            if is_hidden_class(player["classId"]):
                await interaction.response.send_message("히든 직업은 추가 전직을 진행할 수 없습니다.", ephemeral=True)
                return
            if tier_num < 2:
                await interaction.response.send_message("1차 전직은 전용 버튼을 사용해 주세요.", ephemeral=True)
                return
            req_lv = ADVANCEMENT_LEVELS.get(f"tier{tier_num}", 999)
            if player["level"] < req_lv:
                await interaction.response.send_message(f"아직 {tier_num}차 전직 레벨(Lv.{req_lv})이 되지 않았습니다.", ephemeral=True)
                return
            if player.get(f"advancementTier{tier_num}"):
                await interaction.response.send_message(f"이미 {tier_num}차 전직을 완료했습니다.", ephemeral=True)
                return
            node = find_advancement_node(player["classId"], f"tier{tier_num}", node_id)
            if not node:
                await interaction.response.send_message("올바르지 않은 전직 선택입니다.", ephemeral=True)
                return
            player[f"advancementTier{tier_num}"] = node_id
            d = compute_derived_stats(player)
            player["hp"] = d["maxHp"]
            player["stm"] = d["maxStm"]
            set_player(player)
            embed, view = build_advancement_view(player)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "start_hunt" and values:
            session = create_solo_combat(player, values[0])
            if not session:
                await interaction.response.send_message("몬스터를 찾을 수 없습니다.", ephemeral=True)
                return
            embed, view = build_combat_view(session, player)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "rehunt":
            session = create_solo_combat(player, param)
            if not session:
                await interaction.response.send_message("몬스터를 찾을 수 없습니다.", ephemeral=True)
                return
            embed, view = build_combat_view(session, player)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "dungeon_open" and values:
            room = create_party_room(player, values[0])
            if not room:
                await interaction.response.send_message("던전을 찾을 수 없습니다.", ephemeral=True)
                return
            embed, view = build_dungeon_lobby_view(room)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "cbt":
            session = get_active_combat(owner_id)
            if not session:
                await interaction.response.send_message("진행 중인 전투가 만료되었거나 종료되었습니다.", ephemeral=True)
                return
            if param == "target":
                cycle_combat_target(session, owner_id)
                embed, view = build_combat_view(session, player)
                await interaction.response.edit_message(**_edit_kwargs(embed, view))
                return
            outcome = step_combat_turn(player, session, param)
            embed, view = build_combat_view(session, player) if outcome["status"] == "continue" else build_result_view(outcome, player)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "eng_pick" and values:
            eid = values[0]
            eng = get_engraving_by_id(eid)
            if not eng:
                await interaction.response.send_message("존재하지 않는 각인입니다.", ephemeral=True)
                return
            cur_list = list(player.get("engravings") or [])
            if eid in cur_list:
                await interaction.response.send_message("이미 새긴 각인입니다.", ephemeral=True)
                return
            if len(cur_list) >= get_engraving_slot_count(player["level"]):
                await interaction.response.send_message("사용 가능한 각인 슬롯이 없습니다.", ephemeral=True)
                return
            embed, view = build_engraving_confirm_view(player, eid)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "eng_cancel":
            embed, view = build_engravings_view(player)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "eng_confirm":
            eid = param
            eng = get_engraving_by_id(eid)
            if not eng:
                await interaction.response.send_message("존재하지 않는 각인입니다.", ephemeral=True)
                return
            cur_list = player.setdefault("engravings", [])
            if eid in cur_list:
                await interaction.response.send_message("이미 새긴 각인입니다.", ephemeral=True)
                return
            if len(cur_list) >= get_engraving_slot_count(player["level"]):
                await interaction.response.send_message("사용 가능한 각인 슬롯이 없습니다.", ephemeral=True)
                return
            cur_list.append(eid)
            d = compute_derived_stats(player)
            player["hp"] = min(d["maxHp"], player["hp"])
            player["stm"] = min(d["maxStm"], player["stm"])
            set_player(player)
            embed, view = build_engravings_view(player)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "craft_item" and values:
            ok, msg = craft_recipe(player, values[0])
            if ok:
                set_player(player)
            embed, view = build_craft_view(player, feedback=msg)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "enhance_slot":
            if get_active_combat(owner_id):
                await interaction.response.send_message("전투 중에는 장비를 강화할 수 없습니다.", ephemeral=True)
                return
            executed, kind, msg = attempt_enhance_slot(player, param)
            if executed:
                set_player(player)
            embed, view = build_enhance_view(player, feedback=msg, result_kind=kind)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action == "lake_enter":
            ok, msg, awakened = accept_spirit_lake(owner_id)
            if not ok or not awakened:
                await interaction.response.send_message(msg, ephemeral=True)
                return
            embed = discord.Embed(
                color=COLORS["success"],
                title="🌊 정령의 호수 — 정령사 각성!",
                description=msg,
            )
            await interaction.response.edit_message(embed=embed, view=None)
            return

        if action == "lake_skip":
            dismiss_spirit_lake(owner_id)
            embed = discord.Embed(
                color=COLORS["neutral"],
                title="정령의 호수를 지나쳤습니다",
                description="신비한 호수가 잔잔히 안개 속으로 사라졌습니다. 마법사 계열로 사냥하면 다시 마주칠 수 있습니다.",
            )
            await interaction.response.edit_message(embed=embed, view=None)
            return

        if action == "open_spirits":
            if player.get("classId") != "spiritist":
                await interaction.response.send_message("정령사 전용 메뉴입니다.", ephemeral=True)
                return
            if ensure_spiritist_fields(player):
                set_player(player)
            embed, view = build_spirits_view(player)
            await interaction.response.edit_message(**_edit_kwargs(embed, view))
            return

        if action in (
            "spirit_pick",
            "spirit_contract",
            "spirit_rename_modal",
            "spirit_skill_modal",
            "spirit_train",
            "spirit_promote",
            "spirit_release_ask",
            "spirit_release_confirm",
            "spirit_release_cancel",
        ):
            if player.get("classId") != "spiritist":
                await interaction.response.send_message("정령사만 사용할 수 있는 기능입니다.", ephemeral=True)
                return
            if ensure_spiritist_fields(player):
                set_player(player)
            if action == "spirit_pick" and values:
                embed, view = build_spirits_view(player, selected_id=values[0])
                await interaction.response.edit_message(**_edit_kwargs(embed, view))
                return
            if action == "spirit_contract":
                ok, msg, sp = contract_new_spirit(player)
                if not ok:
                    await interaction.response.send_message(msg, ephemeral=True)
                    return
                set_player(player)
                embed, view = build_spirits_view(player, selected_id=sp["id"] if sp else None, feedback=msg)
                await interaction.response.edit_message(**_edit_kwargs(embed, view))
                return
            if action == "spirit_rename_modal":
                sp = next((x for x in (player.get("spirits") or []) if x.get("id") == param), None)
                if not sp:
                    await interaction.response.send_message("이름을 바꿀 정령을 찾을 수 없습니다.", ephemeral=True)
                    return
                await interaction.response.send_modal(_SpiritRenameModal(owner_id, param, sp.get("name", "")))
                return
            if action == "spirit_skill_modal":
                sp = next((x for x in (player.get("spirits") or []) if x.get("id") == param), None)
                if not sp:
                    await interaction.response.send_message("스킬을 만들 정령을 찾을 수 없습니다.", ephemeral=True)
                    return
                if int(sp.get("skillDesignCharges", 0)) <= 0:
                    await interaction.response.send_message(
                        "남은 스킬 개화 횟수가 없습니다. 정령 계약, 승급, 또는 5레벨 성장마다 1회 충전됩니다.",
                        ephemeral=True,
                    )
                    return
                el_name = SPIRIT_ELEMENTS.get(sp.get("element", "fire"), SPIRIT_ELEMENTS["fire"])["name"]
                await interaction.response.send_modal(_SpiritSkillAIModal(owner_id, param, f"{sp.get('name', '정령')} ({el_name})"))
                return
            if action == "spirit_train":
                ok, msg = train_spirit(player, param)
                if not ok:
                    await interaction.response.send_message(msg, ephemeral=True)
                    return
                set_player(player)
                embed, view = build_spirits_view(player, selected_id=param, feedback=msg)
                await interaction.response.edit_message(**_edit_kwargs(embed, view))
                return
            if action == "spirit_promote":
                ok, msg = promote_spirit(player, param)
                if not ok:
                    await interaction.response.send_message(msg, ephemeral=True)
                    return
                set_player(player)
                embed, view = build_spirits_view(player, selected_id=param, feedback=msg)
                await interaction.response.edit_message(**_edit_kwargs(embed, view))
                return
            if action == "spirit_release_ask":
                sp = next((x for x in (player.get("spirits") or []) if x.get("id") == param), None)
                if not sp:
                    await interaction.response.send_message("방생할 정령을 찾을 수 없습니다.", ephemeral=True)
                    return
                embed, view = build_spirit_release_confirm_view(player, sp)
                await interaction.response.edit_message(**_edit_kwargs(embed, view))
                return
            if action == "spirit_release_cancel":
                embed, view = build_spirits_view(player, selected_id=param if param != "none" else None)
                await interaction.response.edit_message(**_edit_kwargs(embed, view))
                return
            if action == "spirit_release_confirm":
                ok, msg = release_spirit(player, param)
                if not ok:
                    await interaction.response.send_message(msg, ephemeral=True)
                    return
                set_player(player)
                embed, view = build_spirits_view(player, feedback=msg)
                await interaction.response.edit_message(**_edit_kwargs(embed, view))
                return

        await interaction.response.send_message("이미 만료되었거나 지원하지 않는 버튼입니다.", ephemeral=True)

    async def on_interaction(self, interaction: discord.Interaction) -> None:
        if interaction.type != discord.InteractionType.component:
            return
        custom_id = (interaction.data or {}).get("custom_id", "")
        if not custom_id:
            return
        try:
            if custom_id.startswith("ptc:"):
                await self._handle_party_combat_button(interaction, custom_id)
            elif custom_id.startswith("pt:"):
                await self._handle_party_button(interaction, custom_id)
            elif custom_id.startswith("pvpc:"):
                await self._handle_pvp_combat_button(interaction, custom_id)
            elif custom_id.startswith("pvp:"):
                await self._handle_pvp_invite_button(interaction, custom_id)
            elif custom_id.startswith("trd:"):
                await self._handle_trade_button(interaction, custom_id)
            elif custom_id.startswith("dex:"):
                cat = custom_id.split(":", 1)[1]
                embed, view = build_drop_table_view(cat)
                await interaction.response.edit_message(**_edit_kwargs(embed, view))
            elif custom_id.startswith("rpg:"):
                await self._handle_rpg_component(interaction, custom_id)
            if custom_id.startswith(("ptc:", "pt:", "pvpc:", "pvp:", "trd:", "dex:", "rpg:")) and not interaction.response.is_done():
                await interaction.response.send_message("요청을 처리하지 못했습니다. 명령어를 다시 입력해 주세요.", ephemeral=True)
        except Exception as err:
            print(f"[on_interaction] 오류 ({custom_id}): {err}")
            traceback.print_exc()
            msg = "요청 처리 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."
            try:
                if interaction.response.is_done():
                    await interaction.followup.send(msg, ephemeral=True)
                else:
                    await interaction.response.send_message(msg, ephemeral=True)
            except Exception:
                pass

    def _register_commands(self) -> None:
        @self.tree.command(name="도움말", description="FANTASY RPG 명령어 안내")
        async def cmd_help(interaction: discord.Interaction) -> None:
            p = get_player(interaction.user.id)
            await interaction.response.send_message(embed=build_help_embed(p))

        @self.tree.command(name="시작", description="새 모험가 캐릭터 생성 (계정당 최대 2슬롯 · Lv.1 · 3스탯)")
        @app_commands.describe(슬롯="생성할 슬롯 번호 (1 또는 2)")
        @app_commands.choices(슬롯=[app_commands.Choice(name="슬롯 1", value=1), app_commands.Choice(name="슬롯 2", value=2)])
        async def cmd_start(interaction: discord.Interaction, 슬롯: int | None = None) -> None:
            acc = get_or_create_account(interaction.user.id)
            if 슬롯 is not None:
                idx = 슬롯 - 1
                if acc["slots"][idx]:
                    await interaction.response.send_message(
                        f"슬롯 {슬롯}에는 이미 캐릭터가 있습니다. `/슬롯`으로 전환하거나 빈 슬롯을 선택하세요.",
                        ephemeral=True,
                    )
                    return
                p = create_new_player(interaction.user.id, interaction.user.display_name, idx)
                set_player_in_slot(interaction.user.id, idx, p)
                embed, view = build_status_view(p)
                await interaction.response.send_message(**_send_kwargs(embed, view))
                return

            empty_idx = next((i for i, s in enumerate(acc["slots"]) if s is None), None)
            if empty_idx is None:
                await interaction.response.send_message(
                    f"계정당 최대 {MAX_CHARACTER_SLOTS}개 슬롯을 모두 사용 중입니다. `/슬롯`에서 전환하세요.",
                    ephemeral=True,
                )
                return
            p = create_new_player(interaction.user.id, interaction.user.display_name, empty_idx)
            set_player_in_slot(interaction.user.id, empty_idx, p)
            embed, view = build_status_view(p)
            await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="슬롯", description="캐릭터 슬롯 확인, 전환 및 삭제")
        @app_commands.describe(번호="전환할 슬롯 번호 (1 또는 2)")
        @app_commands.choices(번호=[app_commands.Choice(name="슬롯 1", value=1), app_commands.Choice(name="슬롯 2", value=2)])
        async def cmd_slot(interaction: discord.Interaction, 번호: int | None = None) -> None:
            acc = get_or_create_account(interaction.user.id)
            if 번호 is not None:
                if has_active_trade(interaction.user.id):
                    await interaction.response.send_message("거래 진행(대기) 중에는 캐릭터 슬롯을 전환할 수 없습니다.", ephemeral=True)
                    return
                active = get_active_combat(interaction.user.id)
                if active and active["mode"] == "dungeon" and len(active.get("participantIds") or []) > 1:
                    await interaction.response.send_message("파티 던전 진행 중에는 캐릭터 슬롯을 전환할 수 없습니다.", ephemeral=True)
                    return
                switched = switch_active_slot(interaction.user.id, 번호 - 1)
                if not switched:
                    await interaction.response.send_message(f"슬롯 {번호}이(가) 비어 있습니다.", ephemeral=True)
                    return
                clear_active_combat(interaction.user.id)
            embed, view = build_slot_view(interaction.user.id, acc)
            await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="상태", description="내 캐릭터 상태 확인")
        async def cmd_status(interaction: discord.Interaction) -> None:
            p = await self._require_player(interaction)
            if p:
                embed, view = build_status_view(p)
                await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="스탯", description="6종 스탯 확인, 분배 및 초기화 (레벨×500G)")
        @app_commands.describe(항목="투자할 스탯", 수치="투자할 포인트")
        @app_commands.choices(
            항목=[
                app_commands.Choice(name="물리 공격", value="physAtk"),
                app_commands.Choice(name="마법 공격", value="magAtk"),
                app_commands.Choice(name="체력", value="vit"),
                app_commands.Choice(name="방어력", value="def"),
                app_commands.Choice(name="민첩", value="agi"),
                app_commands.Choice(name="기력", value="stm"),
            ]
        )
        async def cmd_stats(interaction: discord.Interaction, 항목: str | None = None, 수치: int | None = None) -> None:
            p = await self._require_player(interaction)
            if not p:
                return
            if 항목 and 수치:
                err = allocate_stat(p, 항목, 수치)
                if err:
                    await interaction.response.send_message(err, ephemeral=True)
                    return
            embed, view = build_stats_view(p)
            await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="장비", description="착용 장비, 인벤토리, 물약 관리")
        async def cmd_equip(interaction: discord.Interaction) -> None:
            p = await self._require_player(interaction)
            if p:
                embed, view = build_equip_view(p)
                await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="일괄판매", description="가방에서 지정 레벨 이하 장비를 일괄 판매 (구매가의 50%)")
        @app_commands.describe(
            레벨="판매할 최대 장비 레벨 (n렙 이하)",
            강화포함="강화된 장비(+1 이상)도 함께 판매할지 여부 (기본: 제외)",
        )
        async def cmd_bulk_sell(
            interaction: discord.Interaction,
            레벨: app_commands.Range[int, 1, 50],
            강화포함: bool = False,
        ) -> None:
            p = await self._require_player(interaction)
            if not p:
                return
            sold, gain, skipped_enh, skipped_locked = bulk_sell_by_level(p, int(레벨), include_enhanced=bool(강화포함))
            if sold > 0:
                set_player(p)
            embed, view = build_equip_view(p)
            embed.set_footer(text=_format_bulk_sell_summary(int(레벨), sold, gain, skipped_enh, skipped_locked))
            await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="상점", description="장비와 물약 구매")
        async def cmd_shop(interaction: discord.Interaction) -> None:
            p = await self._require_player(interaction)
            if p:
                embed, view = build_shop_view(p, "weapon")
                await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="직업", description="직업 도감 둘러보기")
        async def cmd_classes(interaction: discord.Interaction) -> None:
            p = await self._require_player(interaction)
            if p:
                embed, view = build_classes_view(p)
                await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="도감", description="몬스터·보스 장비 및 재료 드랍률 표 확인")
        @app_commands.describe(분류="볼 몬스터 분류 (기본: 일반 몬스터)")
        @app_commands.choices(
            분류=[
                app_commands.Choice(name="일반 몬스터", value="normal"),
                app_commands.Choice(name="보스 몬스터", value="boss"),
            ]
        )
        async def cmd_dex(interaction: discord.Interaction, 분류: str = "normal") -> None:
            embed, view = build_drop_table_view(분류)
            await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="스킬", description="현재 직업 및 전직 스킬 확인")
        async def cmd_skills(interaction: discord.Interaction) -> None:
            p = await self._require_player(interaction)
            if p:
                embed, view = build_skills_view(p)
                await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="정령", description="[정령사] 정령 계약 · 이름 짓기 · 훈련 · 승급 · 방생")
        async def cmd_spirits(interaction: discord.Interaction) -> None:
            p = await self._require_player(interaction)
            if not p:
                return
            if p.get("classId") != "spiritist":
                await interaction.response.send_message(
                    "정령 관리 기능은 **[희귀] 정령사** 전용입니다.\n"
                    "마법사 계열(마법사·대마도사·흑마법사)로 사냥 승리 시 **1% 확률**로 등장하는 **정령의 호수**에 들어가면 각성할 수 있습니다.",
                    ephemeral=True,
                )
                return
            if ensure_spiritist_fields(p):
                set_player(p)
            embed, view = build_spirits_view(p)
            await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="전직", description="1차(Lv.5) · 2차(Lv.20) 전직 안내")
        async def cmd_advance(interaction: discord.Interaction) -> None:
            p = await self._require_player(interaction)
            if p:
                embed, view = build_advancement_view(p)
                await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="사냥", description="Lv.1~30 일반·보스 및 Lv.40 신성의 대리인 사냥")
        @app_commands.choices(
            몬스터=[app_commands.Choice(name=f"{m['name']} ({m['levelRange']})", value=m["id"]) for m in MONSTERS]
        )
        async def cmd_hunt(interaction: discord.Interaction, 몬스터: str | None = None) -> None:
            p = await self._require_player(interaction)
            if not p:
                return
            if not 몬스터:
                embed, view = build_hunt_picker_view(p)
                await interaction.response.send_message(**_send_kwargs(embed, view))
                return
            session = create_solo_combat(p, 몬스터)
            if not session:
                await interaction.response.send_message("몬스터를 찾을 수 없습니다.", ephemeral=True)
                return
            embed, view = build_combat_view(session, p)
            await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="던전", description="최대 4인 파티 던전 모집/입장")
        @app_commands.choices(
            이름=[app_commands.Choice(name=f"{d['name']} ({d['levelRange']})", value=d["id"]) for d in DUNGEONS]
        )
        async def cmd_dungeon(interaction: discord.Interaction, 이름: str | None = None) -> None:
            p = await self._require_player(interaction)
            if not p:
                return
            if not 이름:
                embed, view = build_dungeon_picker_view(p)
                await interaction.response.send_message(**_send_kwargs(embed, view))
                return
            room = create_party_room(p, 이름)
            if not room:
                await interaction.response.send_message("던전을 찾을 수 없습니다.", ephemeral=True)
                return
            embed, view = build_dungeon_lobby_view(room)
            await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="휴식", description="체력과 기력을 모두 회복")
        async def cmd_rest(interaction: discord.Interaction) -> None:
            p = await self._require_player(interaction)
            if not p:
                return
            if get_active_combat(interaction.user.id):
                await interaction.response.send_message("전투 중에는 휴식할 수 없습니다.", ephemeral=True)
                return
            d = compute_derived_stats(p)
            before_hp, before_stm = p["hp"], p["stm"]
            p["hp"] = d["maxHp"]
            p["stm"] = d["maxStm"]
            set_player(p)
            await interaction.response.send_message(embed=build_rest_embed(before_hp, before_stm, d["maxHp"], d["maxStm"]))

        @self.tree.command(name="출석", description="일일 출석 보상 수령 (골드 100 · 물약 2)")
        async def cmd_daily(interaction: discord.Interaction) -> None:
            p = await self._require_player(interaction)
            if not p:
                return
            now_ms = int(time.time() * 1000)
            remain = DAILY_COOLDOWN_MS - (now_ms - int(p.get("dailyClaimedAt", 0)))
            if remain > 0:
                hours = (remain + 3_599_999) // 3_600_000
                await interaction.response.send_message(f"다음 출석 보상까지 약 {hours}시간 남았습니다.", ephemeral=True)
                return
            p["dailyClaimedAt"] = now_ms
            p["gold"] += 100
            p["consumables"]["pot_hp_small"] = p["consumables"].get("pot_hp_small", 0) + 2
            set_player(p)
            await interaction.response.send_message(
                embed=discord.Embed(color=COLORS["success"], title="출석 보상 지급", description="**+100 G · 하급 체력 물약 2개**가 지급되었습니다.")
            )

        @self.tree.command(name="랭킹", description="서버 모험가 랭킹 상위 10명")
        async def cmd_rank(interaction: discord.Interaction) -> None:
            embed, view = build_leaderboard_view(get_all_players())
            await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="각인", description="15레벨마다 해금되는 영구 각인 관리")
        async def cmd_engrave(interaction: discord.Interaction) -> None:
            p = await self._require_player(interaction)
            if p:
                embed, view = build_engravings_view(p)
                await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="제작", description="일반 재료와 보스 재료로 장비·상급 강화석 제작")
        async def cmd_craft(interaction: discord.Interaction) -> None:
            p = await self._require_player(interaction)
            if p:
                embed, view = build_craft_view(p)
                await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="강화", description="착용 중인 장비 강화 (장비별 개별 귀속 · 교체·거래 시 유지 · 최대 +15)")
        async def cmd_enhance(interaction: discord.Interaction) -> None:
            p = await self._require_player(interaction)
            if p:
                embed, view = build_enhance_view(p)
                await interaction.response.send_message(**_send_kwargs(embed, view))

        @self.tree.command(name="대결", description="다른 유저와 1:1 턴제 PvP 결투")
        @app_commands.describe(상대="대결할 유저")
        async def cmd_pvp(interaction: discord.Interaction, 상대: discord.Member) -> None:
            p = await self._require_player(interaction)
            if not p:
                return
            if 상대.bot:
                await interaction.response.send_message("봇과는 대결할 수 없습니다.", ephemeral=True)
                return
            target = get_player(상대.id)
            if not target:
                await interaction.response.send_message("상대방이 아직 캐릭터를 생성하지 않았습니다.", ephemeral=True)
                return
            invite, err = create_pvp_invite(p, target)
            if err or not invite:
                await interaction.response.send_message(err or "대결을 신청할 수 없습니다.", ephemeral=True)
                return
            embed, view = build_pvp_invite_view(invite)
            await interaction.response.send_message(content=f"{상대.mention}", **_send_kwargs(embed, view))

        @self.tree.command(name="거래", description="다른 유저와 장비/골드 거래 (레벨 차이 10 이상 불가)")
        @app_commands.describe(상대="거래할 유저")
        async def cmd_trade(interaction: discord.Interaction, 상대: discord.Member) -> None:
            p = await self._require_player(interaction)
            if not p:
                return
            if 상대.bot:
                await interaction.response.send_message("봇과는 거래할 수 없습니다.", ephemeral=True)
                return
            target = get_player(상대.id)
            if not target:
                await interaction.response.send_message("상대방이 아직 캐릭터를 생성하지 않았습니다.", ephemeral=True)
                return
            trade, err = create_trade(p, target)
            if err or not trade:
                await interaction.response.send_message(err or "거래를 요청할 수 없습니다.", ephemeral=True)
                return
            embed, view = build_trade_invite_view(trade)
            await interaction.response.send_message(content=f"{상대.mention}", **_send_kwargs(embed, view))

        _rarity_tags = {"rare": "[희귀] ", "hidden": "[히든] "}
        _admin_class_options: list[tuple[str, str]] = []
        for c in get_all_classes():
            tag = _rarity_tags.get(get_class_rarity(c["id"]), "")
            _admin_class_options.append((f"{tag}{c['name']}", c["id"]))
        for c in get_all_classes():
            for node in (c.get("advancements") or {}).get("tier2") or []:
                _admin_class_options.append((f"[2차] {node['name']} ({c['name']})", node["id"]))

        async def _class_autocomplete(
            interaction: discord.Interaction,
            current: str,
        ) -> list[app_commands.Choice[str]]:
            q = (current or "").strip().lower()
            matched = [
                app_commands.Choice(name=label[:100], value=cid)
                for label, cid in _admin_class_options
                if not q or q in label.lower() or q in cid.lower()
            ]
            return matched[:25]

        @self.tree.command(name="직업변경", description="[관리자] 대상 유저의 직업 변경 (기본·1차·2차·희귀·히든)")
        @app_commands.default_permissions(administrator=True)
        @app_commands.describe(유저="직업을 바꿀 대상 유저", 직업="변경할 직업 (자동완성 지원)", 슬롯="변경할 캐릭터 슬롯 (미입력 시 현재 활성 슬롯)")
        @app_commands.autocomplete(직업=_class_autocomplete)
        async def cmd_admin_set_class(
            interaction: discord.Interaction,
            유저: discord.Member,
            직업: str,
            슬롯: app_commands.Range[int, 1, MAX_CHARACTER_SLOTS] | None = None,
        ) -> None:
            admin_ids = {
                x.strip()
                for x in os.environ.get("DISCORD_ADMIN_IDS", "").split(",")
                if x.strip()
            }
            is_guild_admin = bool(
                interaction.guild is not None
                and isinstance(interaction.user, discord.Member)
                and interaction.user.guild_permissions.administrator
            )
            if not is_guild_admin and str(interaction.user.id) not in admin_ids:
                await interaction.response.send_message("관리자만 사용할 수 있는 명령어입니다.", ephemeral=True)
                return
            if 유저.bot:
                await interaction.response.send_message("봇의 직업은 변경할 수 없습니다.", ephemeral=True)
                return
            if 슬롯 is not None:
                slot_idx = int(슬롯) - 1
                target = get_player_in_slot(유저.id, slot_idx)
            else:
                target = get_player(유저.id)
                slot_idx = int(target.get("slotIndex", 0)) if target else 0
            if not target:
                slot_label = f"{슬롯}번 슬롯에 " if 슬롯 is not None else ""
                await interaction.response.send_message(
                    f"{유저.display_name}님의 {slot_label}캐릭터가 없습니다.",
                    ephemeral=True,
                )
                return
            active_combat = get_active_combat(유저.id)
            if active_combat and int(target.get("slotIndex", 0)) == int((get_player(유저.id) or {}).get("slotIndex", -1)):
                await interaction.response.send_message("대상 유저가 전투 중이라 직업을 변경할 수 없습니다.", ephemeral=True)
                return
            ok, old_name, new_name = admin_set_player_class(target, 직업)
            if not ok:
                await interaction.response.send_message(new_name, ephemeral=True)
                return
            set_player_in_slot(유저.id, slot_idx, target)
            await interaction.response.send_message(
                f"관리자 권한으로 **{유저.display_name}** (슬롯 {slot_idx + 1})의 직업을 **{old_name} → {new_name}**(으)로 변경했습니다.",
                ephemeral=True,
            )
