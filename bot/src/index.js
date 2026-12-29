import 'dotenv/config';
import {
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  Client,
  EmbedBuilder,
  GatewayIntentBits,
} from 'discord.js';
import {
  ADVANCEMENT_LEVELS,
  COLORS,
  DAILY_COOLDOWN_MS,
  HIDDEN_CLASS,
  MAX_CHARACTER_SLOTS,
  STAT_META,
  getClassMeta,
  getConsumableById,
  getDungeonById,
  getEquipmentById,
} from './data/gameData.js';
import { computeDerivedStats, createNewPlayer } from './engine/formulas.js';
import {
  getAccount,
  getAllPlayers,
  getOrCreateAccount,
  getPlayer,
  getPlayerInSlot,
  loadPlayers,
  setPlayer,
  setPlayerInSlot,
  switchActiveSlot,
} from './engine/storage.js';
import {
  clearActiveCombat,
  createPartyRoom,
  createSoloCombat,
  deletePartyRoom,
  fillPartyWithAi,
  fleeSession,
  getActiveCombat,
  getPartyRoom,
  getSessionById,
  joinPartyRoom,
  leavePartyRoom,
  resolveCombatRound,
  startDungeonCombat,
  stepCombatTurn,
  submitPartyAction,
} from './engine/combat.js';
import {
  buildAdvancementView,
  buildClassesView,
  buildCombatView,
  buildDungeonLobbyView,
  buildDungeonPickerView,
  buildEquipView,
  buildHelpEmbed,
  buildHuntPickerView,
  buildLeaderboardView,
  buildShopView,
  buildSkillsView,
  buildSlotView,
  buildStatsView,
  buildStatusView,
} from './engine/ui.js';

if (!process.env.DISCORD_TOKEN) {
  console.error('DISCORD_TOKEN 환경 변수가 설정되지 않았습니다.');
  process.exit(1);
}

loadPlayers();

const client = new Client({
  intents: [GatewayIntentBits.Guilds],
});

client.once('ready', () => {
  console.log(`${client.user.tag} 온라인 — 에테르 연대기 RPG 봇`);
});

function requirePlayerReply(interaction) {
  return interaction.reply({
    content: '아직 생성된 캐릭터가 없습니다. `/시작` 명령어로 모험가를 생성하세요.',
    ephemeral: true,
  });
}

function allocateStat(player, key, amount) {
  if (!STAT_META[key]) return '올바른 스탯 항목이 아닙니다.';
  if (player.classId === HIDDEN_CLASS.id && (key === 'physAtk' || key === 'magAtk')) {
    return '[부동(不動)] 패시브로 인해 골렘은 물리/마법 공격 스탯을 올릴 수 없습니다.';
  }
  if (player.statPoints < amount) {
    return `잔여 스탯 포인트가 부족합니다. (현재 ${player.statPoints} pt)`;
  }
  player.baseStats[key] += amount;
  player.statPoints -= amount;
  const d = computeDerivedStats(player);
  const vitGain = player.classId === HIDDEN_CLASS.id ? 21 : 14;
  if (key === 'vit') player.hp = Math.min(d.maxHp, player.hp + amount * vitGain);
  if (key === 'stm') player.stm = Math.min(d.maxStm, player.stm + amount * 6);
  setPlayer(player);
  return null;
}

function buildResultEmbed(result, player) {
  if (result.status === 'fled') {
    return {
      embeds: [
        new EmbedBuilder()
          .setColor(COLORS.neutral)
          .setTitle('전투 이탈')
          .setDescription('안전한 곳으로 도망쳤습니다.'),
      ],
      components: [],
    };
  }

  if (result.status === 'defeat') {
    return {
      embeds: [
        new EmbedBuilder()
          .setColor(COLORS.danger)
          .setTitle('전투 패배')
          .setDescription(
            `\`\`\`\n${result.logs.slice(-5).join('\n')}\n\`\`\`\n마을로 귀환해 체력과 기력 일부가 회복되었습니다.`,
          ),
      ],
      components: [],
    };
  }

  const r = result.rewards;
  const fields = [
    { name: '획득 경험치', value: `+${r.exp} EXP`, inline: true },
    { name: '획득 골드', value: `+${r.gold} G`, inline: true },
    {
      name: '현재 레벨',
      value: `Lv.${player.level}${r.levelsGained > 0 ? ` (+${r.levelsGained} UP · 스탯 +${r.levelsGained * 3})` : ''}`,
      inline: true,
    },
  ];
  if (r.dropNames.length > 0) {
    fields.push({ name: '전리품 드롭', value: r.dropNames.join(', '), inline: false });
  }
  if (r.unlockedHidden) {
    fields.push({
      name: '전 서버 유일 히든 직업 [골렘] 획득!',
      value:
        `축하합니다! 모험가로 [잊혀진 골렘]을 쓰러뜨려 전 서버 유일 히든 직업 **[골렘]**을 획득했습니다.\n` +
        `패시브 [부동(不動)] 적용 · 사라진 물/마공 스탯 **+${r.refundedStats} pt**가 자유 분배 포인트로 환급되었습니다!`,
      inline: false,
    });
  }
  if (r.dungeonId && r.participantCount >= 2) {
    fields.push({
      name: '파티 보상 지급',
      value: `참여 유저 **${r.participantCount}명** 전원에게 경험치·골드·전리품이 지급되었습니다.`,
      inline: false,
    });
  }

  const components = r.dungeonId
    ? []
    : [
        new ActionRowBuilder().addComponents(
          new ButtonBuilder()
            .setCustomId(`rpg:${player.userId}:rehunt:${r.monsterId || 'slime'}`)
            .setLabel('같은 몬스터 재도전')
            .setStyle(ButtonStyle.Danger),
        ),
      ];

  return {
    embeds: [
      new EmbedBuilder()
        .setColor(r.unlockedHidden ? COLORS.hidden : COLORS.success)
        .setTitle(
          r.dungeonId
            ? `${getDungeonById(r.dungeonId)?.name || '파티 던전'} 클리어!`
            : '전투 승리!',
        )
        .setDescription(`\`\`\`\n${result.logs.slice(-6).join('\n')}\n\`\`\``)
        .addFields(fields),
    ],
    components,
  };
}

async function handlePartyButton(interaction) {
  const [, roomId, action] = interaction.customId.split(':');
  const room = getPartyRoom(roomId);
  if (!room) {
    return interaction.reply({ content: '만료되었거나 해산된 파티방입니다.', ephemeral: true });
  }

  const user = getPlayer(interaction.user.id);
  if (!user) return requirePlayerReply(interaction);

  if (action === 'join') {
    const err = joinPartyRoom(room, user);
    if (err) return interaction.reply({ content: err, ephemeral: true });
    return interaction.update(buildDungeonLobbyView(room));
  }

  if (action === 'leave') {
    if (room.hostId === interaction.user.id) {
      deletePartyRoom(room.id);
      return interaction.update({
        embeds: [
          new EmbedBuilder()
            .setColor(COLORS.neutral)
            .setTitle('파티 해산')
            .setDescription('파티장이 방을 나가 파티가 해산되었습니다.'),
        ],
        components: [],
      });
    }
    leavePartyRoom(room, interaction.user.id);
    return interaction.update(buildDungeonLobbyView(room));
  }

  if (interaction.user.id !== room.hostId) {
    return interaction.reply({ content: '파티장만 실행할 수 있습니다.', ephemeral: true });
  }

  if (action === 'fill_ai') {
    fillPartyWithAi(room);
    return interaction.update(buildDungeonLobbyView(room));
  }

  if (action === 'disband') {
    deletePartyRoom(room.id);
    return interaction.update({
      embeds: [
        new EmbedBuilder()
          .setColor(COLORS.neutral)
          .setTitle('파티 해산')
          .setDescription('파티 모집이 취소되었습니다.'),
      ],
      components: [],
    });
  }

  if (action === 'start') {
    if (getActiveCombat(room.hostId)) {
      return interaction.reply({ content: '진행 중인 전투를 먼저 마쳐주세요.', ephemeral: true });
    }
    const session = startDungeonCombat(room);
    if (!session) return interaction.reply({ content: '참여자 중 이미 전투 중인 유저가 있어 던전을 시작할 수 없습니다.', ephemeral: true });
    session.channelId = interaction.channelId;
    session.messageId = interaction.message?.id;
    return interaction.update(buildCombatView(session, user));
  }
}

async function updateSharedDungeonMessage(session, view) {
  if (!session.channelId || !session.messageId) return;
  try {
    const channel = await client.channels.fetch(session.channelId);
    const msg = await channel.messages.fetch(session.messageId);
    await msg.edit(view);
  } catch (err) {
    console.error('[party] 공유 던전 메시지 갱신 실패:', err);
  }
}

async function handlePartyCombatButton(interaction) {
  const parts = interaction.customId.split(':');
  const sessionId = parts[1];
  const action = parts[2];
  const param = parts.slice(3).join(':');

  const session = getSessionById(sessionId);
  if (!session) {
    return interaction.reply({ content: '종료되었거나 만료된 파티 전투입니다.', ephemeral: true });
  }

  const user = getPlayer(interaction.user.id);
  const ally = session.allies.find((a) => a.userId === interaction.user.id);
  if (!user || !ally) {
    return interaction.reply({ content: '이 파티 던전의 참여자만 조작할 수 있습니다.', ephemeral: true });
  }

  // 개인 행동 메뉴 (ephemeral) 열기
  if (action === 'open') {
    if (ally.hp <= 0) {
      return interaction.reply({ content: '전투불능 상태라 행동할 수 없습니다.', ephemeral: true });
    }
    const row1 = new ActionRowBuilder().addComponents(
      new ButtonBuilder()
        .setCustomId(`ptc:${session.id}:act:attack`)
        .setLabel('기본 공격 (+6)')
        .setStyle(ButtonStyle.Primary),
      ...(ally.skills || []).slice(0, 3).map((sk) => {
        const cd = ally.cooldowns[sk.id] || 0;
        const isTbd = sk.kind === 'tbd' || sk.disabled;
        const disabled = isTbd || cd > 0 || ally.stm < sk.stmCost;
        const label = isTbd
          ? sk.name
          : `${sk.name}${sk.kind === 'golem_offense' && ally.storedOffenseDamage > 0 ? `[${ally.storedOffenseDamage}]` : ''} (${sk.stmCost}${cd > 0 ? `·${cd}T` : ''})`;
        return new ButtonBuilder()
          .setCustomId(`ptc:${session.id}:act:skill_${sk.id}`)
          .setLabel(label.slice(0, 80))
          .setStyle(ButtonStyle.Secondary)
          .setDisabled(disabled);
      }),
    );
    const row2 = new ActionRowBuilder().addComponents(
      new ButtonBuilder()
        .setCustomId(`ptc:${session.id}:act:item_pot_hp_small`)
        .setLabel(`하급 체력 물약 (${user.consumables.pot_hp_small || 0})`)
        .setStyle(ButtonStyle.Success)
        .setDisabled((user.consumables.pot_hp_small || 0) <= 0),
      new ButtonBuilder()
        .setCustomId(`ptc:${session.id}:act:item_pot_hp_mid`)
        .setLabel(`중급 체력 물약 (${user.consumables.pot_hp_mid || 0})`)
        .setStyle(ButtonStyle.Success)
        .setDisabled((user.consumables.pot_hp_mid || 0) <= 0),
      new ButtonBuilder()
        .setCustomId(`ptc:${session.id}:act:item_pot_stm_small`)
        .setLabel(`기력 물약 (${user.consumables.pot_stm_small || 0})`)
        .setStyle(ButtonStyle.Secondary)
        .setDisabled((user.consumables.pot_stm_small || 0) <= 0),
    );

    return interaction.reply({
      content: `**${ally.name}** — 이번 턴 행동을 선택하세요. (HP ${ally.hp}/${ally.maxHp} · 기력 ${ally.stm}/${ally.maxStm})`,
      components: [row1, row2],
      ephemeral: true,
    });
  }

  // 개인 행동 제출
  if (action === 'act') {
    const res = submitPartyAction(session, interaction.user.id, param);
    if (res.error) return interaction.reply({ content: res.error, ephemeral: true });

    if (res.allReady) {
      const outcome = resolveCombatRound(session, { ...session.pendingActions });
      const ownerPlayer = getPlayer(session.ownerId) || user;
      const nextView =
        outcome.status === 'continue'
          ? buildCombatView(session, ownerPlayer)
          : buildResultEmbed(outcome, ownerPlayer);
      await interaction.update({ content: '전원 선택 완료! 이번 턴이 진행되었습니다.', components: [] });
      await updateSharedDungeonMessage(session, nextView);
      return;
    }

    await interaction.update({
      content: `행동 선택 완료 (${res.readyCount}/${res.totalLiving}명 준비됨). 나머지 파티원을 기다리는 중입니다.`,
      components: [],
    });
    await updateSharedDungeonMessage(session, buildCombatView(session, getPlayer(session.ownerId) || user));
    return;
  }

  // 파티장 전용 강제 진행 / 포기
  if (interaction.user.id !== session.ownerId) {
    return interaction.reply({ content: '파티장만 실행할 수 있습니다.', ephemeral: true });
  }

  if (action === 'force') {
    const outcome = resolveCombatRound(session, { ...session.pendingActions });
    const nextView =
      outcome.status === 'continue'
        ? buildCombatView(session, user)
        : buildResultEmbed(outcome, user);
    return interaction.update(nextView);
  }

  if (action === 'flee') {
    const outcome = fleeSession(session);
    return interaction.update(buildResultEmbed(outcome, user));
  }
}

async function handleRpgComponent(interaction) {
  const parts = interaction.customId.split(':');
  const ownerId = parts[1];
  const action = parts[2];
  const param = parts.slice(3).join(':');

  if (interaction.user.id !== ownerId) {
    return interaction.reply({ content: '본인의 메뉴만 조작할 수 있습니다.', ephemeral: true });
  }

  // 슬롯 생성 / 전환
  if (action === 'slot_create') {
    const slotIndex = Number(param);
    if (slotIndex !== 0 && slotIndex !== 1) return;
    if (getPlayerInSlot(ownerId, slotIndex)) {
      return interaction.reply({ content: `슬롯 ${slotIndex + 1}에는 이미 캐릭터가 있습니다.`, ephemeral: true });
    }
    const newPlayer = createNewPlayer(ownerId, interaction.user.displayName, slotIndex);
    setPlayerInSlot(ownerId, slotIndex, newPlayer);
    return interaction.update(buildStatusView(newPlayer));
  }

  if (action === 'slot_switch') {
    const slotIndex = Number(param);
    const active = getActiveCombat(ownerId);
    if (active && active.mode === 'dungeon' && active.participantIds?.length > 1) {
      return interaction.reply({ content: '파티 던전 진행 중에는 캐릭터 슬롯을 전환할 수 없습니다.', ephemeral: true });
    }
    clearActiveCombat(ownerId);
    const switched = switchActiveSlot(ownerId, slotIndex);
    if (!switched) {
      return interaction.reply({ content: '비어 있는 슬롯입니다.', ephemeral: true });
    }
    return interaction.update(buildSlotView(ownerId, getAccount(ownerId)));
  }

  const player = getPlayer(ownerId);
  if (!player) return requirePlayerReply(interaction);

  // 스탯 투자
  if (action === 'stat_pick' && interaction.isStringSelectMenu()) {
    const err = allocateStat(player, interaction.values[0], Number(param) || 1);
    if (err) return interaction.reply({ content: err, ephemeral: true });
    return interaction.update(buildStatsView(player));
  }

  if (action === 'stat_btn') {
    const [key, amtStr] = param.split('_');
    const err = allocateStat(player, key, Number(amtStr) || 1);
    if (err) return interaction.reply({ content: err, ephemeral: true });
    return interaction.update(buildStatsView(player));
  }

  // 장비
  if (action === 'equip_item' && interaction.isStringSelectMenu()) {
    const itemId = interaction.values[0];
    const item = getEquipmentById(itemId);
    const idx = player.inventory.indexOf(itemId);
    if (!item || idx === -1) {
      return interaction.reply({ content: '해당 장비를 찾을 수 없습니다.', ephemeral: true });
    }
    if (player.level < item.levelReq) {
      return interaction.reply({ content: `요구 레벨(Lv.${item.levelReq})이 부족합니다.`, ephemeral: true });
    }
    if (item.allowedClasses && !item.allowedClasses.includes(player.classId)) {
      return interaction.reply({ content: '현재 직업은 착용할 수 없는 장비입니다.', ephemeral: true });
    }
    player.inventory.splice(idx, 1);
    const prev = player.equipped[item.slot];
    if (prev) player.inventory.push(prev);
    player.equipped[item.slot] = itemId;
    setPlayer(player);
    return interaction.update(buildEquipView(player));
  }

  if (action === 'sell_item' && interaction.isStringSelectMenu()) {
    const itemId = interaction.values[0];
    const item = getEquipmentById(itemId);
    const idx = player.inventory.indexOf(itemId);
    if (!item || idx === -1) {
      return interaction.reply({ content: '판매할 장비를 찾을 수 없습니다.', ephemeral: true });
    }
    player.inventory.splice(idx, 1);
    player.gold += Math.round(item.price * 0.5);
    setPlayer(player);
    return interaction.update(buildEquipView(player));
  }

  if (action === 'unequip_all') {
    for (const slot of ['weapon', 'armor', 'offhand', 'accessory']) {
      if (player.equipped[slot]) {
        player.inventory.push(player.equipped[slot]);
        player.equipped[slot] = null;
      }
    }
    setPlayer(player);
    return interaction.update(buildEquipView(player));
  }

  if (action === 'use_pot') {
    const pot = getConsumableById(param);
    if (!pot || (player.consumables[param] || 0) <= 0) {
      return interaction.reply({ content: '보유한 물약이 없습니다.', ephemeral: true });
    }
    const d = computeDerivedStats(player);
    player.consumables[param] -= 1;
    if (pot.restoreHp) player.hp = Math.min(d.maxHp, player.hp + pot.restoreHp);
    if (pot.restoreStm) player.stm = Math.min(d.maxStm, player.stm + pot.restoreStm);
    setPlayer(player);
    return interaction.update(buildEquipView(player));
  }

  // 상점
  if (action === 'shop_tab') {
    return interaction.update(buildShopView(player, param));
  }

  if (action === 'buy_equip' && interaction.isStringSelectMenu()) {
    const itemId = interaction.values[0];
    const item = getEquipmentById(itemId);
    if (!item) return interaction.reply({ content: '없는 상품입니다.', ephemeral: true });
    if (player.gold < item.price) {
      return interaction.reply({ content: `골드가 부족합니다. (${player.gold}/${item.price} G)`, ephemeral: true });
    }
    player.gold -= item.price;
    player.inventory.push(itemId);
    setPlayer(player);
    const tab = item.slot === 'offhand' || item.slot === 'accessory' ? 'sub' : item.slot;
    return interaction.update(buildShopView(player, tab));
  }

  if (action === 'buy_cons' && interaction.isStringSelectMenu()) {
    const itemId = interaction.values[0];
    const item = getConsumableById(itemId);
    if (!item) return interaction.reply({ content: '없는 상품입니다.', ephemeral: true });
    if (player.gold < item.price) {
      return interaction.reply({ content: `골드가 부족합니다. (${player.gold}/${item.price} G)`, ephemeral: true });
    }
    player.gold -= item.price;
    player.consumables[itemId] = (player.consumables[itemId] || 0) + 1;
    setPlayer(player);
    return interaction.update(buildShopView(player, 'consumable'));
  }

  // 직업 미리보기 & 변경
  if (action === 'preview_class' && interaction.isStringSelectMenu()) {
    return interaction.update(buildClassesView(player, interaction.values[0]));
  }

  if (action === 'switch_class') {
    if (param === HIDDEN_CLASS.id) {
      return interaction.reply({ content: '히든 직업 [골렘]은 직접 선택할 수 없습니다.', ephemeral: true });
    }
    const meta = getClassMeta(param);
    player.classId = param;
    player.baseStats = { ...meta.baseStats };
    player.statPoints = Math.max(player.statPoints, (player.level - 1) * 3 + 3);
    player.advancementTier1 = null;
    player.advancementTier2 = null;
    player.advancementTier3 = null;
    if (meta.starterEquipmentIds) {
      player.equipped.weapon = meta.starterEquipmentIds.weapon || null;
      player.equipped.armor = meta.starterEquipmentIds.armor || null;
      player.equipped.offhand = meta.starterEquipmentIds.offhand || null;
    }
    const d = computeDerivedStats(player);
    player.hp = d.maxHp;
    player.stm = d.maxStm;
    setPlayer(player);
    return interaction.update(buildClassesView(player, param));
  }

  // 전직 선택
  if (action === 'advance') {
    const splitIdx = param.indexOf('_');
    const tierNum = Number(param.slice(0, splitIdx));
    const nodeId = param.slice(splitIdx + 1);
    const reqLv = ADVANCEMENT_LEVELS[`tier${tierNum}`];
    if (!reqLv || player.level < reqLv) {
      return interaction.reply({ content: `아직 ${tierNum}차 전직 레벨(Lv.${reqLv})이 되지 않았습니다.`, ephemeral: true });
    }
    player[`advancementTier${tierNum}`] = nodeId;
    const d = computeDerivedStats(player);
    player.hp = d.maxHp;
    player.stm = d.maxStm;
    setPlayer(player);
    return interaction.update(buildAdvancementView(player));
  }

  // 사냥
  if (action === 'start_hunt' && interaction.isStringSelectMenu()) {
    const session = createSoloCombat(player, interaction.values[0]);
    if (!session) return interaction.reply({ content: '몬스터를 찾을 수 없습니다.', ephemeral: true });
    return interaction.update(buildCombatView(session, player));
  }

  if (action === 'rehunt') {
    const session = createSoloCombat(player, param);
    if (!session) return interaction.reply({ content: '몬스터를 찾을 수 없습니다.', ephemeral: true });
    return interaction.update(buildCombatView(session, player));
  }

  // 던전 모집방 열기
  if (action === 'dungeon_open' && interaction.isStringSelectMenu()) {
    const room = createPartyRoom(player, interaction.values[0]);
    if (!room) return interaction.reply({ content: '던전을 찾을 수 없습니다.', ephemeral: true });
    return interaction.update(buildDungeonLobbyView(room));
  }

  // 전투 턴 처리
  if (action === 'cbt') {
    const session = getActiveCombat(ownerId);
    if (!session) {
      return interaction.reply({ content: '진행 중인 전투가 만료되었거나 종료되었습니다.', ephemeral: true });
    }
    const result = stepCombatTurn(player, session, param);
    if (result.status === 'continue') {
      return interaction.update(buildCombatView(session, player));
    }
    return interaction.update(buildResultEmbed(result, player));
  }
}

client.on('interactionCreate', async (interaction) => {
  try {
    if (interaction.isButton() || interaction.isStringSelectMenu()) {
      if (interaction.customId.startsWith('ptc:')) return await handlePartyCombatButton(interaction);
      if (interaction.customId.startsWith('pt:')) return await handlePartyButton(interaction);
      if (interaction.customId.startsWith('rpg:')) return await handleRpgComponent(interaction);
      return;
    }

    if (!interaction.isChatInputCommand()) return;
    const cmd = interaction.commandName;

    if (cmd === '도움말') {
      return interaction.reply({ embeds: [buildHelpEmbed()] });
    }

    if (cmd === '시작') {
      const requestedSlot = interaction.options.getInteger('슬롯');
      const acc = getOrCreateAccount(interaction.user.id);
      if (requestedSlot) {
        const idx = requestedSlot - 1;
        if (acc.slots[idx]) {
          return interaction.reply({
            content: `슬롯 ${requestedSlot}에는 이미 캐릭터가 있습니다. \`/슬롯\`으로 전환하거나 다른 빈 슬롯을 선택하세요.`,
            ephemeral: true,
          });
        }
        const player = createNewPlayer(interaction.user.id, interaction.user.displayName, idx);
        setPlayerInSlot(interaction.user.id, idx, player);
        return interaction.reply(buildStatusView(player));
      }

      const emptyIdx = acc.slots.findIndex((s) => s === null);
      if (emptyIdx === -1) {
        return interaction.reply({
          content: `계정당 최대 ${MAX_CHARACTER_SLOTS}개 슬롯을 모두 사용 중입니다. \`/슬롯\`에서 캐릭터를 전환하세요.`,
          ephemeral: true,
        });
      }
      const player = createNewPlayer(interaction.user.id, interaction.user.displayName, emptyIdx);
      setPlayerInSlot(interaction.user.id, emptyIdx, player);
      return interaction.reply(buildStatusView(player));
    }

    if (cmd === '슬롯') {
      const num = interaction.options.getInteger('번호');
      const acc = getOrCreateAccount(interaction.user.id);
      if (num) {
        const active = getActiveCombat(interaction.user.id);
        if (active && active.mode === 'dungeon' && active.participantIds?.length > 1) {
          return interaction.reply({ content: '파티 던전 진행 중에는 캐릭터 슬롯을 전환할 수 없습니다.', ephemeral: true });
        }
        const switched = switchActiveSlot(interaction.user.id, num - 1);
        if (!switched) {
          return interaction.reply({ content: `슬롯 ${num}이(가) 비어 있습니다.`, ephemeral: true });
        }
        clearActiveCombat(interaction.user.id);
      }
      return interaction.reply(buildSlotView(interaction.user.id, acc));
    }

    const player = getPlayer(interaction.user.id);
    if (!player) return requirePlayerReply(interaction);

    if (cmd === '상태') return interaction.reply(buildStatusView(player));
    if (cmd === '장비') return interaction.reply(buildEquipView(player));
    if (cmd === '상점') return interaction.reply(buildShopView(player, 'weapon'));
    if (cmd === '직업') return interaction.reply(buildClassesView(player));
    if (cmd === '스킬') return interaction.reply(buildSkillsView(player));
    if (cmd === '전직' || cmd === '히든') return interaction.reply(buildAdvancementView(player));
    if (cmd === '랭킹') return interaction.reply(buildLeaderboardView(getAllPlayers()));

    if (cmd === '스탯') {
      const key = interaction.options.getString('항목');
      const amt = interaction.options.getInteger('수치');
      if (key && amt) {
        const err = allocateStat(player, key, amt);
        if (err) return interaction.reply({ content: err, ephemeral: true });
      }
      return interaction.reply(buildStatsView(player));
    }

    if (cmd === '사냥') {
      const mId = interaction.options.getString('몬스터');
      if (!mId) return interaction.reply(buildHuntPickerView(player));
      const session = createSoloCombat(player, mId);
      if (!session) return interaction.reply({ content: '몬스터를 찾을 수 없습니다.', ephemeral: true });
      return interaction.reply(buildCombatView(session, player));
    }

    if (cmd === '던전') {
      const dId = interaction.options.getString('이름');
      if (!dId) return interaction.reply(buildDungeonPickerView(player));
      const room = createPartyRoom(player, dId);
      if (!room) return interaction.reply({ content: '던전을 찾을 수 없습니다.', ephemeral: true });
      return interaction.reply(buildDungeonLobbyView(room));
    }

    if (cmd === '휴식') {
      const d = computeDerivedStats(player);
      player.hp = d.maxHp;
      player.stm = d.maxStm;
      setPlayer(player);
      return interaction.reply(buildStatusView(player));
    }

    if (cmd === '출석') {
      const remain = DAILY_COOLDOWN_MS - (Date.now() - (player.dailyClaimedAt || 0));
      if (remain > 0) {
        const hours = Math.ceil(remain / (60 * 60 * 1000));
        return interaction.reply({ content: `다음 출석 보상까지 약 ${hours}시간 남았습니다.`, ephemeral: true });
      }
      player.dailyClaimedAt = Date.now();
      player.gold += 100;
      player.consumables.pot_hp_small = (player.consumables.pot_hp_small || 0) + 2;
      setPlayer(player);
      return interaction.reply({
        embeds: [
          new EmbedBuilder()
            .setColor(COLORS.success)
            .setTitle('출석 보상 지급')
            .setDescription('**+100 G · 하급 체력 물약 2개**가 지급되었습니다.'),
        ],
      });
    }
  } catch (err) {
    console.error('[interactionCreate] 오류:', err);
    const msg = '요청 처리 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.';
    if (interaction.replied || interaction.deferred) {
      await interaction.followUp({ content: msg, ephemeral: true }).catch(() => {});
    } else {
      await interaction.reply({ content: msg, ephemeral: true }).catch(() => {});
    }
  }
});

client.login(process.env.DISCORD_TOKEN);
