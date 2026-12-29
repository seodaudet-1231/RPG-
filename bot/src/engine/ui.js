import {
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  EmbedBuilder,
  StringSelectMenuBuilder,
} from 'discord.js';
import {
  ADVANCEMENT_LEVELS,
  CLASSES,
  COLORS,
  CONSUMABLES,
  DEFENSE_CURVE_CONSTANT,
  DUNGEONS,
  EQUIPMENT,
  HIDDEN_CLASS,
  MONSTERS,
  PARTY_BOT_NAMES,
  SLOT_LABELS,
  STARTER_CLASS,
  STAT_KEYS,
  STAT_META,
  getClassMeta,
  getDungeonById,
  getEquipmentById,
} from '../data/gameData.js';
import {
  bar,
  calcDamageReduction,
  computeDerivedStats,
  formatEquipBonuses,
  getDisplayClassName,
  getUnlockedSkills,
} from './formulas.js';
import { getHiddenOwner } from './storage.js';

const cid = (ownerId, action, param = '') =>
  param ? `rpg:${ownerId}:${action}:${param}` : `rpg:${ownerId}:${action}`;

export function buildSlotView(userId, account) {
  const fields = [0, 1].map((idx) => {
    const p = account?.slots?.[idx];
    const isActive = account?.activeSlot === idx;
    if (!p) {
      return {
        name: `슬롯 ${idx + 1} — 비어 있음`,
        value: '`/시작` 또는 아래 버튼으로 **모험가 (Lv.1 · 3스탯)** 캐릭터를 생성할 수 있습니다.',
        inline: false,
      };
    }
    const d = computeDerivedStats(p);
    return {
      name: `슬롯 ${idx + 1}${isActive ? ' [사용 중]' : ''} — ${p.name} · Lv.${p.level} ${getDisplayClassName(p)}`,
      value: `HP ${p.hp}/${d.maxHp} · 기력 ${p.stm}/${d.maxStm} · 전투력 ${d.combatPower} · 골드 ${p.gold}G`,
      inline: false,
    };
  });

  const embed = new EmbedBuilder()
    .setColor(COLORS.primary)
    .setTitle('캐릭터 슬롯 (계정당 최대 2캐릭터)')
    .setDescription('사용하거나 새로 생성할 슬롯을 선택하세요.')
    .addFields(fields);

  const row = new ActionRowBuilder().addComponents(
    ...[0, 1].map((idx) => {
      const p = account?.slots?.[idx];
      if (!p) {
        return new ButtonBuilder()
          .setCustomId(cid(userId, 'slot_create', String(idx)))
          .setLabel(`슬롯 ${idx + 1} 모험가 생성`)
          .setStyle(ButtonStyle.Success);
      }
      return new ButtonBuilder()
        .setCustomId(cid(userId, 'slot_switch', String(idx)))
        .setLabel(account.activeSlot === idx ? `슬롯 ${idx + 1} (현재)` : `슬롯 ${idx + 1} 선택`)
        .setStyle(account.activeSlot === idx ? ButtonStyle.Primary : ButtonStyle.Secondary)
        .setDisabled(account.activeSlot === idx);
    }),
  );

  return { embeds: [embed], components: [row] };
}

export function buildStatusView(player) {
  const d = computeDerivedStats(player);
  const meta = getClassMeta(player.classId);
  const displayClass = getDisplayClassName(player);
  const equippedText = ['weapon', 'armor', 'offhand', 'accessory']
    .map((slot) => {
      const item = getEquipmentById(player.equipped?.[slot]);
      return `**${SLOT_LABELS[slot]}**: ${item ? `${item.name} (${item.rarity})` : '비어 있음'}`;
    })
    .join('\n');

  const embed = new EmbedBuilder()
    .setColor(meta.color || COLORS.primary)
    .setTitle(`[슬롯 ${(player.slotIndex ?? 0) + 1}] ${player.name} — Lv.${player.level} ${displayClass}`)
    .setDescription(
      `\`\`\`\n` +
        `HP   ${bar(player.hp, d.maxHp, 12)} ${player.hp}/${d.maxHp}\n` +
        `기력 ${bar(player.stm, d.maxStm, 12)} ${player.stm}/${d.maxStm}\n` +
        `EXP  ${bar(player.exp, player.expToNext, 12)} ${player.exp}/${player.expToNext}\n` +
        `\`\`\``,
    )
    .addFields(
      {
        name: d.isGolem ? '공격 스탯 (부동 고정)' : '물리 / 마법 공격력',
        value: d.isGolem ? '0 / 0 (방어력 증폭 사용)' : `${d.physPower} / ${d.magPower}`,
        inline: true,
      },
      { name: '방어력 (피해감소)', value: `${d.defense} (${d.damageReductionPct}%)`, inline: true },
      {
        name: '선공 / 치명타',
        value: d.isGolem ? `${d.initiative} / 치명타 면역` : `${d.initiative} / ${d.critChance}% (${d.critDamage}%)`,
        inline: true,
      },
      { name: '전투력 / 골드', value: `${d.combatPower} / ${player.gold} G`, inline: true },
      { name: '잔여 스탯 포인트', value: `${player.statPoints} pt`, inline: true },
      {
        name: '기록',
        value: `처치 ${player.statsRecord.monstersDefeated} · 던전 ${player.statsRecord.dungeonsCleared}`,
        inline: true,
      },
      { name: '착용 장비', value: equippedText, inline: false },
    );

  if (d.isGolem) {
    embed.setFooter({ text: `패시브 [부동(不動)]: 상태이상·치명타 면역 · 체력/방어 +50% · 물/마공 0 고정` });
  } else {
    embed.setFooter({ text: `방어력 공식: DEF / (DEF + ${DEFENSE_CURVE_CONSTANT}) · 시작/레벨업 +3스탯` });
  }

  return { embeds: [embed], components: [] };
}

export function buildStatsView(player) {
  const d = computeDerivedStats(player);
  const isGolem = player.classId === HIDDEN_CLASS.id;
  const availableKeys = isGolem ? STAT_KEYS.filter((k) => k !== 'physAtk' && k !== 'magAtk') : STAT_KEYS;

  const lines = STAT_KEYS.map((k) => {
    const locked = isGolem && (k === 'physAtk' || k === 'magAtk');
    const base = locked ? 0 : player.baseStats[k];
    const total = locked ? 0 : d.totalStats[k];
    const bonus = total - base;
    return `**${STAT_META[k].label}**: \`${total}\`${
      locked ? ' (부동: 0 고정)' : ` (기본 ${base}${bonus > 0 ? ` + ${bonus}` : ''})`
    } — ${STAT_META[k].desc}`;
  }).join('\n');

  const embed = new EmbedBuilder()
    .setColor(COLORS.primary)
    .setTitle(`스탯 분배 — 잔여 ${player.statPoints} pt`)
    .setDescription(
      `${lines}\n\n방어력 감소 곡선 (\`DEF/(DEF+${DEFENSE_CURVE_CONSTANT})\`): 50→33.3% · 100→50.0% · 200→66.7% · 400→80.0%`,
    )
    .addFields(
      { name: '최대 체력 / 기력', value: `${d.maxHp} / ${d.maxStm}`, inline: true },
      { name: '물공 / 마공', value: isGolem ? '0 / 0 (고정)' : `${d.physPower} / ${d.magPower}`, inline: true },
      { name: '피해감소 / 치명타', value: `${d.damageReductionPct}% / ${isGolem ? '면역' : `${d.critChance}% (${d.critDamage}%)`}`, inline: true },
    );

  const select = new StringSelectMenuBuilder()
    .setCustomId(cid(player.userId, 'stat_pick', '1'))
    .setPlaceholder('투자할 스탯 선택 (+1 pt)')
    .setDisabled(player.statPoints < 1)
    .addOptions(
      availableKeys.map((k) => ({
        label: `${STAT_META[k].label} +1 (현재 ${d.totalStats[k]})`,
        value: k,
        description: STAT_META[k].desc,
      })),
    );

  const quickRow = new ActionRowBuilder().addComponents(
    ...availableKeys.slice(0, 5).map((k) =>
      new ButtonBuilder()
        .setCustomId(cid(player.userId, 'stat_btn', `${k}_3`))
        .setLabel(`${STAT_META[k].short} +3`)
        .setStyle(ButtonStyle.Secondary)
        .setDisabled(player.statPoints < 3),
    ),
  );

  return {
    embeds: [embed],
    components: [new ActionRowBuilder().addComponents(select), quickRow],
  };
}

export function buildEquipView(player) {
  const slotsText = ['weapon', 'armor', 'offhand', 'accessory']
    .map((s) => {
      const item = getEquipmentById(player.equipped?.[s]);
      return item
        ? `**${SLOT_LABELS[s]}**: ${item.name} [${item.rarity}] — ${formatEquipBonuses(item)}`
        : `**${SLOT_LABELS[s]}**: 비어 있음`;
    })
    .join('\n');

  const invCounts = new Map();
  for (const id of player.inventory) {
    invCounts.set(id, (invCounts.get(id) || 0) + 1);
  }
  const uniqueInvIds = [...invCounts.keys()];
  const invText =
    uniqueInvIds.length > 0
      ? uniqueInvIds
          .slice(0, 15)
          .map((id) => {
            const item = getEquipmentById(id);
            if (!item) return null;
            return `• ${item.name} x${invCounts.get(id)} (${SLOT_LABELS[item.slot]} · Lv.${item.levelReq}) — ${formatEquipBonuses(item)}`;
          })
          .filter(Boolean)
          .join('\n')
      : '보유 중인 여분 장비가 없습니다.';

  const potText = CONSUMABLES.map((c) => `• ${c.name}: ${player.consumables[c.id] || 0}개`).join('\n');

  const embed = new EmbedBuilder()
    .setColor(COLORS.primary)
    .setTitle(`${player.name} — 장비 · 인벤토리`)
    .addFields(
      { name: '착용 중인 장비', value: slotsText, inline: false },
      { name: `가방 (${player.inventory.length}개)`, value: invText, inline: false },
      { name: '소비 아이템', value: potText, inline: false },
    );

  const components = [];

  if (uniqueInvIds.length > 0) {
    components.push(
      new ActionRowBuilder().addComponents(
        new StringSelectMenuBuilder()
          .setCustomId(cid(player.userId, 'equip_item'))
          .setPlaceholder('가방에서 장착할 장비 선택')
          .addOptions(
            uniqueInvIds.slice(0, 25).map((id) => {
              const item = getEquipmentById(id);
              return {
                label: `${item.name} (${SLOT_LABELS[item.slot]} · Lv.${item.levelReq})`,
                value: id,
                description: formatEquipBonuses(item).slice(0, 100),
              };
            }),
          ),
      ),
    );
    components.push(
      new ActionRowBuilder().addComponents(
        new StringSelectMenuBuilder()
          .setCustomId(cid(player.userId, 'sell_item'))
          .setPlaceholder('판매할 장비 선택 (구매가의 50%)')
          .addOptions(
            uniqueInvIds.slice(0, 25).map((id) => {
              const item = getEquipmentById(id);
              return {
                label: `${item.name} — +${Math.round(item.price * 0.5)} G`,
                value: id,
                description: `등급: ${item.rarity} · 보유 ${invCounts.get(id)}개`,
              };
            }),
          ),
      ),
    );
  }

  components.push(
    new ActionRowBuilder().addComponents(
      ...CONSUMABLES.map((c) =>
        new ButtonBuilder()
          .setCustomId(cid(player.userId, 'use_pot', c.id))
          .setLabel(`${c.name} (${player.consumables[c.id] || 0})`)
          .setStyle(ButtonStyle.Success)
          .setDisabled((player.consumables[c.id] || 0) <= 0),
      ),
      new ButtonBuilder()
        .setCustomId(cid(player.userId, 'unequip_all'))
        .setLabel('장비 해제')
        .setStyle(ButtonStyle.Secondary),
    ),
  );

  return { embeds: [embed], components };
}

export function buildShopView(player, tab = 'weapon') {
  const tabRow = new ActionRowBuilder().addComponents(
    new ButtonBuilder()
      .setCustomId(cid(player.userId, 'shop_tab', 'weapon'))
      .setLabel('무기')
      .setStyle(tab === 'weapon' ? ButtonStyle.Primary : ButtonStyle.Secondary),
    new ButtonBuilder()
      .setCustomId(cid(player.userId, 'shop_tab', 'armor'))
      .setLabel('갑옷')
      .setStyle(tab === 'armor' ? ButtonStyle.Primary : ButtonStyle.Secondary),
    new ButtonBuilder()
      .setCustomId(cid(player.userId, 'shop_tab', 'sub'))
      .setLabel('방패·장신구')
      .setStyle(tab === 'sub' ? ButtonStyle.Primary : ButtonStyle.Secondary),
    new ButtonBuilder()
      .setCustomId(cid(player.userId, 'shop_tab', 'consumable'))
      .setLabel('물약·소모품')
      .setStyle(tab === 'consumable' ? ButtonStyle.Primary : ButtonStyle.Secondary),
  );

  const isCons = tab === 'consumable';
  const list = isCons
    ? CONSUMABLES
    : EQUIPMENT.filter((e) =>
        tab === 'sub' ? e.slot === 'offhand' || e.slot === 'accessory' : e.slot === tab,
      );

  const embed = new EmbedBuilder()
    .setColor(COLORS.warning)
    .setTitle(`상점 — 보유 골드 ${player.gold} G`)
    .setDescription(
      isCons
        ? list.map((c) => `• **${c.name}** (${c.price} G) — ${c.description}`).join('\n')
        : list
            .map(
              (item) =>
                `• **${item.name}** [${item.rarity}] · Lv.${item.levelReq} · **${item.price} G**\n  └ ${formatEquipBonuses(item)}`,
            )
            .join('\n'),
    );

  const select = new StringSelectMenuBuilder()
    .setCustomId(cid(player.userId, isCons ? 'buy_cons' : 'buy_equip'))
    .setPlaceholder(isCons ? '구매할 물약 선택' : '구매할 장비 선택')
    .addOptions(
      list.slice(0, 25).map((item) => ({
        label: `${item.name} — ${item.price} G`,
        value: item.id,
        description: isCons
          ? item.description
          : `Lv.${item.levelReq} · ${formatEquipBonuses(item)}`.slice(0, 100),
      })),
    );

  return { embeds: [embed], components: [tabRow, new ActionRowBuilder().addComponents(select)] };
}

export function buildSkillsView(player) {
  const meta = getClassMeta(player.classId);
  const fields = meta.skills.map((s, idx) => ({
    name: `${idx + 1}스킬 · ${s.name}${s.stmCost > 0 ? ` (기력 ${s.stmCost} · 쿨 ${s.cooldown}턴)` : ''}`,
    value: s.description,
    inline: false,
  }));

  if (meta.passiveName) {
    fields.unshift({
      name: `패시브 · ${meta.passiveName}`,
      value: meta.passiveSummary,
      inline: false,
    });
  }

  return {
    embeds: [
      new EmbedBuilder()
        .setColor(meta.color || COLORS.primary)
        .setTitle(`${meta.name} (${meta.role}) — 스킬 정보`)
        .addFields(fields),
    ],
    components: [],
  };
}

export function buildClassesView(player, previewClassId = null) {
  const targetId = previewClassId || player.classId;
  const meta = getClassMeta(targetId);

  const skillText = meta.skills
    .map((s) => `• **${s.name}** — ${s.description}`)
    .join('\n');

  const embed = new EmbedBuilder()
    .setColor(meta.color || COLORS.primary)
    .setTitle(`${meta.name} (${meta.role})${targetId === player.classId ? ' — 현재 직업' : ''}`)
    .setDescription(
      `${meta.description}\n\n` +
        `기본 스탯: 물공 ${meta.baseStats.physAtk} · 마공 ${meta.baseStats.magAtk} · 체력 ${meta.baseStats.vit} · 방어 ${meta.baseStats.def} · 민첩 ${meta.baseStats.agi} · 기력 ${meta.baseStats.stm}`,
    )
    .addFields(
      ...(meta.passiveName ? [{ name: `패시브 · ${meta.passiveName}`, value: meta.passiveSummary, inline: false }] : []),
      { name: '스킬 구성', value: skillText, inline: false },
    );

  const options = [
    {
      label: `${STARTER_CLASS.name} (${STARTER_CLASS.role})`,
      value: STARTER_CLASS.id,
      description: '휘두르기 · 응급 처치 (히든 직업 골렘 도전 조건)',
      default: targetId === STARTER_CLASS.id,
    },
    ...CLASSES.map((c) => ({
      label: `${c.name} (${c.role})`,
      value: c.id,
      description: c.description.slice(0, 90),
      default: c.id === targetId,
    })),
  ];

  const components = [
    new ActionRowBuilder().addComponents(
      new StringSelectMenuBuilder()
        .setCustomId(cid(player.userId, 'preview_class'))
        .setPlaceholder('직업과 스킬 둘러보기')
        .addOptions(options),
    ),
  ];

  // 모험가 상태에서 6대 기본 직업으로 변경 가능 (또는 테스트 전환)
  if (targetId !== player.classId && targetId !== HIDDEN_CLASS.id) {
    components.push(
      new ActionRowBuilder().addComponents(
        new ButtonBuilder()
          .setCustomId(cid(player.userId, 'switch_class', targetId))
          .setLabel(`${meta.name}(으)로 직업 선택`)
          .setStyle(ButtonStyle.Primary),
      ),
    );
  }

  return { embeds: [embed], components };
}

export function buildAdvancementView(player) {
  const cls = getClassMeta(player.classId);
  const golemOwner = getHiddenOwner('golem');
  const fields = [];
  const components = [];

  if (player.classId === STARTER_CLASS.id) {
    fields.push({
      name: '현재: 0차 기본 직업 [모험가]',
      value: '`/직업` 명령어로 6대 기본 직업(전사·궁수·호위·마법사·도적·사제) 중 하나를 선택하거나, 모험가 상태로 Lv.20 [잊혀진 골렘]을 처치해 히든 직업 [골렘]에 도전할 수 있습니다.',
      inline: false,
    });
  } else if (player.classId !== HIDDEN_CLASS.id && cls.advancements) {
    for (const [tierNum, key, reqLv, currentId] of [
      [1, 'tier1', ADVANCEMENT_LEVELS.tier1, player.advancementTier1],
      [2, 'tier2', ADVANCEMENT_LEVELS.tier2, player.advancementTier2],
      [3, 'tier3', ADVANCEMENT_LEVELS.tier3, player.advancementTier3],
    ]) {
      const nodes = cls.advancements[key] || [];
      const unlocked = player.level >= reqLv;
      fields.push({
        name: `${tierNum}차 전직 (요구 Lv.${reqLv} · ${unlocked ? '가능' : '미달'})`,
        value: nodes
          .map(
            (n) =>
              `${currentId === n.id ? '▶ ' : '• '}**${n.name}**${currentId === n.id ? ' [적용됨]' : ''}\n  └ ${n.summary}`,
          )
          .join('\n'),
        inline: false,
      });
      if (unlocked && !currentId && nodes.length > 0) {
        components.push(
          new ActionRowBuilder().addComponents(
            ...nodes.slice(0, 5).map((n) =>
              new ButtonBuilder()
                .setCustomId(cid(player.userId, 'advance', `${tierNum}_${n.id}`))
                .setLabel(`${tierNum}차: ${n.name}`.slice(0, 80))
                .setStyle(ButtonStyle.Success),
            ),
          ),
        );
      }
    }
  }

  fields.push({
    name: `전 서버 유일 히든 직업 · ${HIDDEN_CLASS.name}`,
    value: golemOwner
      ? `현재 소유자: **${golemOwner.name}** (전 서버 1명 선점 완료)`
      : `미획득 — 조건: ${HIDDEN_CLASS.unlockConditionLabel}`,
    inline: false,
  });

  if (player.classId === HIDDEN_CLASS.id) {
    fields.push({
      name: `패시브 · ${HIDDEN_CLASS.passiveName}`,
      value: HIDDEN_CLASS.passiveSummary,
      inline: false,
    });
  }

  return {
    embeds: [
      new EmbedBuilder()
        .setColor(COLORS.hidden)
        .setTitle(`${cls.name} — 전직 & 히든 직업 현황 (Lv.${player.level})`)
        .addFields(fields),
    ],
    components: components.slice(0, 5),
  };
}

export function buildHuntPickerView(player) {
  const listText = MONSTERS.map(
    (m) =>
      `• **${m.name}** (${m.levelRange}) — HP ${m.hp} · 물공 ${m.physPower} · 방어 ${m.def}(${(
        calcDamageReduction(m.def) * 100
      ).toFixed(0)}%) · 민첩 ${m.agi} · 보상 ${m.expReward}EXP/${m.goldReward}G`,
  ).join('\n');

  const select = new StringSelectMenuBuilder()
    .setCustomId(cid(player.userId, 'start_hunt'))
    .setPlaceholder('전투할 몬스터 선택')
    .addOptions(
      MONSTERS.map((m) => ({
        label: `${m.name} (${m.levelRange})`,
        value: m.id,
        description: `${m.region} · HP ${m.hp} · ${m.expReward}EXP/${m.goldReward}G`,
      })),
    );

  return {
    embeds: [
      new EmbedBuilder()
        .setColor(COLORS.danger)
        .setTitle('사냥터 몬스터 선택')
        .setDescription(listText),
    ],
    components: [new ActionRowBuilder().addComponents(select)],
  };
}

export function buildCombatView(session, player) {
  const isDungeon = session.mode === 'dungeon';
  const isMultiHuman = isDungeon && (session.participantIds?.length || 0) >= 2;
  const hero = session.allies.find((a) => a.userId === player?.userId) || session.allies[0];
  const title = isDungeon
    ? `${getDungeonById(session.dungeonId)?.name || '파티 던전'} (${session.stageIndex + 1}/${session.totalStages} 구간) · 턴 ${session.turn}`
    : `${session.enemies[0]?.name || '몬스터'} 전투 · 턴 ${session.turn}`;

  const alliesText = session.allies
    .map((a) => {
      const tags = [
        a.tauntTurns > 0 ? '도발' : null,
        a.stunTurns > 0 ? '스턴' : null,
        a.buffTurns > 0 ? `버프${a.buffTurns}T` : null,
        a.reflectTurns > 0 ? '카운터' : null,
        a.dmgReduceTurns > 0 ? '피해감소50%' : null,
        a.storedOffenseDamage > 0 ? `저장:${a.storedOffenseDamage}` : null,
      ]
        .filter(Boolean)
        .join(' · ');
      const readyMark =
        isMultiHuman && !a.isBot && a.hp > 0
          ? session.pendingActions?.[a.userId]
            ? ' [선택완료]'
            : ' [대기중]'
          : '';
      return (
        `${a.hp <= 0 ? '~~' : ''}**${a.name}**${a.shield > 0 ? ` [+${a.shield}]` : ''}${
          tags ? ` [${tags}]` : ''
        }${a.hp <= 0 ? '~~ (전투불능)' : ''}${readyMark}\n` +
        `HP ${bar(a.hp, a.maxHp, 8)} ${a.hp}/${a.maxHp} · 기력 ${a.stm}/${a.maxStm}`
      );
    })
    .join('\n');

  const enemiesText = session.enemies
    .map(
      (e) =>
        `${e.hp <= 0 ? '~~' : ''}**${e.name}** (방어 ${e.def} · 민첩 ${e.agi})${
          e.stunTurns > 0 ? ' [스턴]' : ''
        }${e.hp <= 0 ? '~~ (처치)' : ''}\nHP ${bar(e.hp, e.maxHp, 8)} ${e.hp}/${e.maxHp}`,
    )
    .join('\n');

  const embed = new EmbedBuilder()
    .setColor(COLORS.warning)
    .setTitle(title)
    .addFields(
      { name: '아군', value: alliesText, inline: true },
      { name: '적', value: enemiesText, inline: true },
      {
        name: '최근 전투 로그',
        value: `\`\`\`\n${session.logs.slice(-6).join('\n')}\n\`\`\``,
        inline: false,
      },
    )
    .setFooter({
      text: isMultiHuman
        ? '전원 행동 선택 시 턴이 자동 진행됩니다 · 파티장은 강제 진행 가능'
        : '민첩 순 선공 · 돌진은 무조건 선공 · 기본 공격 시 기력 +6',
    });

  // 2~4인 실유저 파티 던전: 각 유저가 자기 스킬/물약을 고르는 개인 메뉴 버튼
  if (isMultiHuman) {
    const row = new ActionRowBuilder().addComponents(
      new ButtonBuilder()
        .setCustomId(`ptc:${session.id}:open`)
        .setLabel('내 행동 선택')
        .setStyle(ButtonStyle.Primary),
      new ButtonBuilder()
        .setCustomId(`ptc:${session.id}:force`)
        .setLabel('턴 강제 진행 (파티장)')
        .setStyle(ButtonStyle.Secondary),
      new ButtonBuilder()
        .setCustomId(`ptc:${session.id}:flee`)
        .setLabel('파티 포기 (파티장)')
        .setStyle(ButtonStyle.Danger),
    );
    return { embeds: [embed], components: [row] };
  }

  const actionRow1 = new ActionRowBuilder().addComponents(
    new ButtonBuilder()
      .setCustomId(cid(player.userId, 'cbt', 'attack'))
      .setLabel('기본 공격 (+6)')
      .setStyle(ButtonStyle.Primary),
    ...(hero.skills || []).slice(0, 3).map((sk) => {
      const cd = hero.cooldowns[sk.id] || 0;
      const isTbd = sk.kind === 'tbd' || sk.disabled;
      const disabled = isTbd || cd > 0 || hero.stm < sk.stmCost;
      const label = isTbd
        ? sk.name
        : `${sk.name}${sk.kind === 'golem_offense' && hero.storedOffenseDamage > 0 ? `[${hero.storedOffenseDamage}]` : ''} (${sk.stmCost}${cd > 0 ? `·${cd}T` : ''})`;
      return new ButtonBuilder()
        .setCustomId(cid(player.userId, 'cbt', `skill_${sk.id}`))
        .setLabel(label.slice(0, 80))
        .setStyle(ButtonStyle.Secondary)
        .setDisabled(disabled);
    }),
  );

  const actionRow2 = new ActionRowBuilder().addComponents(
    new ButtonBuilder()
      .setCustomId(cid(player.userId, 'cbt', 'item_pot_hp_small'))
      .setLabel(`하급 체력 물약 (${player.consumables.pot_hp_small || 0})`)
      .setStyle(ButtonStyle.Success)
      .setDisabled((player.consumables.pot_hp_small || 0) <= 0),
    new ButtonBuilder()
      .setCustomId(cid(player.userId, 'cbt', 'item_pot_hp_mid'))
      .setLabel(`중급 체력 물약 (${player.consumables.pot_hp_mid || 0})`)
      .setStyle(ButtonStyle.Success)
      .setDisabled((player.consumables.pot_hp_mid || 0) <= 0),
    new ButtonBuilder()
      .setCustomId(cid(player.userId, 'cbt', 'item_pot_stm_small'))
      .setLabel(`기력 물약 (${player.consumables.pot_stm_small || 0})`)
      .setStyle(ButtonStyle.Secondary)
      .setDisabled((player.consumables.pot_stm_small || 0) <= 0),
    new ButtonBuilder()
      .setCustomId(cid(player.userId, 'cbt', 'flee'))
      .setLabel('도망')
      .setStyle(ButtonStyle.Danger),
  );

  return { embeds: [embed], components: [actionRow1, actionRow2] };
}

export function buildDungeonPickerView(player) {
  const desc = DUNGEONS.map(
    (d) =>
      `• **${d.name}** (${d.levelRange} · ${d.stages.length}개 구간)\n  └ ${d.description} (+${d.clearExpBonus}EXP / +${d.clearGoldBonus}G)`,
  ).join('\n\n');

  const select = new StringSelectMenuBuilder()
    .setCustomId(cid(player.userId, 'dungeon_open'))
    .setPlaceholder('모집할 파티 던전 선택')
    .addOptions(
      DUNGEONS.map((d) => ({
        label: `${d.name} (${d.levelRange})`,
        value: d.id,
        description: `${d.stages.length}개 구간 · 보너스 ${d.clearExpBonus}EXP / ${d.clearGoldBonus}G`,
      })),
    );

  return {
    embeds: [
      new EmbedBuilder()
        .setColor(COLORS.success)
        .setTitle('파티 던전 선택 (최대 4인)')
        .setDescription(desc),
    ],
    components: [new ActionRowBuilder().addComponents(select)],
  };
}

export function buildDungeonLobbyView(room) {
  const dungeon = getDungeonById(room.dungeonId);
  const humanLines = room.humanMembers.map((m) => `• ${m.name} (${getClassMeta(m.classId).name})`);
  const aiLines = room.aiClasses.map((cId) => `• ${PARTY_BOT_NAMES[cId]} [AI]`);
  const totalCount = humanLines.length + aiLines.length;

  const row = new ActionRowBuilder().addComponents(
    new ButtonBuilder()
      .setCustomId(`pt:${room.id}:join`)
      .setLabel('파티 참가')
      .setStyle(ButtonStyle.Primary)
      .setDisabled(totalCount >= dungeon.maxPartySize),
    new ButtonBuilder()
      .setCustomId(`pt:${room.id}:leave`)
      .setLabel('나가기')
      .setStyle(ButtonStyle.Secondary),
    new ButtonBuilder()
      .setCustomId(`pt:${room.id}:fill_ai`)
      .setLabel('AI 채우기')
      .setStyle(ButtonStyle.Secondary)
      .setDisabled(totalCount >= dungeon.maxPartySize),
    new ButtonBuilder()
      .setCustomId(`pt:${room.id}:start`)
      .setLabel('출발')
      .setStyle(ButtonStyle.Success),
    new ButtonBuilder()
      .setCustomId(`pt:${room.id}:disband`)
      .setLabel('해산')
      .setStyle(ButtonStyle.Danger),
  );

  return {
    embeds: [
      new EmbedBuilder()
        .setColor(COLORS.success)
        .setTitle(`파티 모집 — ${dungeon.name} (${dungeon.levelRange})`)
        .setDescription(dungeon.description)
        .addFields({
          name: `파티 인원 (${totalCount}/${dungeon.maxPartySize})`,
          value: [...humanLines, ...aiLines].join('\n') || '인원 없음',
          inline: false,
        }),
    ],
    components: [row],
  };
}

export function buildLeaderboardView(allPlayers) {
  const sorted = [...allPlayers]
    .sort((a, b) => {
      if (b.level !== a.level) return b.level - a.level;
      return computeDerivedStats(b).combatPower - computeDerivedStats(a).combatPower;
    })
    .slice(0, 10);

  const desc =
    sorted.length > 0
      ? sorted
          .map((p, i) => {
            const d = computeDerivedStats(p);
            return `\`${String(i + 1).padStart(2, '0')}.\` **${p.name}** — Lv.${p.level} ${getDisplayClassName(
              p,
            )} · 전투력 ${d.combatPower} · 처치 ${p.statsRecord.monstersDefeated}`;
          })
          .join('\n')
      : '아직 등록된 모험가가 없습니다.';

  return {
    embeds: [
      new EmbedBuilder()
        .setColor(COLORS.primary)
        .setTitle('서버 모험가 랭킹 (상위 10명)')
        .setDescription(desc),
    ],
    components: [],
  };
}

export function buildHelpEmbed() {
  return new EmbedBuilder()
    .setColor(COLORS.primary)
    .setTitle('에테르 연대기 — 명령어 안내')
    .addFields(
      { name: '계정 · 기본', value: '`/시작` 모험가 생성 (슬롯 1~2)\n`/슬롯` 캐릭터 슬롯 전환\n`/상태` · `/휴식` · `/출석`', inline: true },
      { name: '성장 · 장비', value: '`/스탯` 6종 스탯 분배\n`/장비` 장착·판매·물약\n`/상점` 장비·물약 구매', inline: true },
      { name: '직업 · 전투', value: '`/직업` · `/스킬` · `/전직` · `/히든`\n`/사냥` (Lv.1~20 몬스터)\n`/던전` · `/랭킹`', inline: false },
    )
    .setFooter({ text: '계정당 2슬롯 · 시작 Lv.1 모험가 (3스탯) · 전 서버 유일 히든 직업: 골렘' });
}
