import {
  DEFENSE_CURVE_CONSTANT,
  START_STAT_POINTS,
  STAT_POINTS_PER_LEVEL,
  STARTER_CLASS,
  HIDDEN_CLASS,
  PARTY_BOT_NAMES,
  getClassMeta,
  getEquipmentById,
  getMonsterById,
} from '../data/gameData.js';

export function getExpToNext(level) {
  return Math.round(50 + Math.pow(level, 1.55) * 32);
}

// 점진적으로 상승폭이 적어지는 방어력 피해 감소 공식: DEF / (DEF + 100)
export function calcDamageReduction(defense) {
  const safeDef = Math.max(0, defense);
  return Math.min(0.95, safeDef / (safeDef + DEFENSE_CURVE_CONSTANT));
}

export function calcCritChance(agi) {
  return Math.min(75, Number((5 + agi * 0.65).toFixed(1)));
}

export function calcCritDamage(agi) {
  return Number((150 + agi * 1.1).toFixed(1));
}

export function getActiveAdvancementNames(player) {
  const cls = getClassMeta(player.classId);
  if (player.classId === HIDDEN_CLASS.id || player.classId === STARTER_CLASS.id || !cls.advancements) {
    return [cls.name];
  }
  const names = [];
  for (const [tierKey, chosenId] of [
    ['tier1', player.advancementTier1],
    ['tier2', player.advancementTier2],
    ['tier3', player.advancementTier3],
  ]) {
    if (!chosenId) continue;
    const node = cls.advancements[tierKey]?.find((n) => n.id === chosenId);
    if (node) names.push(node.name);
  }
  return names.length > 0 ? names : [cls.name];
}

export function getDisplayClassName(player) {
  const names = getActiveAdvancementNames(player);
  return names[names.length - 1];
}

export function getAdvancementStatBonus(player) {
  const bonus = { physAtk: 0, magAtk: 0, vit: 0, def: 0, agi: 0, stm: 0 };
  const cls = getClassMeta(player.classId);
  if (player.classId === HIDDEN_CLASS.id || player.classId === STARTER_CLASS.id || !cls.advancements) {
    return bonus;
  }
  for (const [tierKey, chosenId] of [
    ['tier1', player.advancementTier1],
    ['tier2', player.advancementTier2],
    ['tier3', player.advancementTier3],
  ]) {
    if (!chosenId) continue;
    const node = cls.advancements[tierKey]?.find((n) => n.id === chosenId);
    if (!node?.statBonus) continue;
    for (const [k, v] of Object.entries(node.statBonus)) {
      bonus[k] = (bonus[k] || 0) + v;
    }
  }
  return bonus;
}

export function computeDerivedStats(player) {
  const isGolem = player.classId === HIDDEN_CLASS.id;
  const advBonus = getAdvancementStatBonus(player);

  const total = {
    physAtk: isGolem ? 0 : player.baseStats.physAtk + advBonus.physAtk,
    magAtk: isGolem ? 0 : player.baseStats.magAtk + advBonus.magAtk,
    vit: player.baseStats.vit + advBonus.vit,
    def: player.baseStats.def + advBonus.def,
    agi: player.baseStats.agi + advBonus.agi,
    stm: player.baseStats.stm + advBonus.stm,
  };

  let flatHp = 0;
  let flatStm = 0;
  let flatPhysPower = 0;
  let flatMagPower = 0;

  for (const itemId of Object.values(player.equipped || {})) {
    const item = getEquipmentById(itemId);
    if (!item) continue;
    if (!isGolem) {
      total.physAtk += item.bonuses.physAtk || 0;
      total.magAtk += item.bonuses.magAtk || 0;
      flatPhysPower += item.bonuses.flatPhysPower || 0;
      flatMagPower += item.bonuses.flatMagPower || 0;
    }
    total.vit += item.bonuses.vit || 0;
    total.def += item.bonuses.def || 0;
    total.agi += item.bonuses.agi || 0;
    total.stm += item.bonuses.stm || 0;
    flatHp += item.bonuses.flatHp || 0;
    flatStm += item.bonuses.flatStm || 0;
  }

  // 골렘 패시브 [부동(不動)]: 체력/방어력 스탯 효율 +50%, 물/마공 0 고정
  const vitMultiplier = isGolem ? 1.5 : 1.0;
  const defMultiplier = isGolem ? 1.5 : 1.0;

  const effectiveDef = Math.round(total.def * defMultiplier);
  const maxHp = Math.round(80 + total.vit * 14 * vitMultiplier + player.level * 10 + flatHp);
  const maxStm = Math.round(40 + total.stm * 6 + player.level * 3 + flatStm);
  const physPower = isGolem ? 0 : Math.round(total.physAtk * 2 + player.level * 2 + flatPhysPower);
  const magPower = isGolem ? 0 : Math.round(total.magAtk * 2 + player.level * 2 + flatMagPower);
  const damageReduction = calcDamageReduction(effectiveDef);

  return {
    totalStats: total,
    isGolem,
    maxHp,
    maxStm,
    physPower,
    magPower,
    defense: effectiveDef,
    damageReductionPct: Number((damageReduction * 100).toFixed(1)),
    initiative: Number((total.agi + player.level * 0.5).toFixed(1)),
    critChance: calcCritChance(total.agi),
    critDamage: calcCritDamage(total.agi),
    combatPower: isGolem
      ? Math.round(maxHp * 0.35 + effectiveDef * 3.8 + maxStm * 1.1)
      : Math.round(
          physPower * 1.1 + magPower * 1.1 + maxHp * 0.25 + effectiveDef * 1.8 + total.agi * 2.2,
        ),
  };
}

// 시작 캐릭터: 0차 기본 직업 [모험가], Lv.1, 3스탯
export function createNewPlayer(userId, displayName, slotIndex = 0) {
  const player = {
    userId,
    slotIndex,
    name: displayName,
    classId: STARTER_CLASS.id,
    level: 1,
    exp: 0,
    expToNext: getExpToNext(1),
    gold: 120,
    baseStats: { ...STARTER_CLASS.baseStats },
    statPoints: START_STAT_POINTS,
    equipped: {
      weapon: STARTER_CLASS.starterEquipmentIds.weapon,
      armor: STARTER_CLASS.starterEquipmentIds.armor,
      offhand: null,
      accessory: null,
    },
    inventory: ['r_slime_charm'],
    consumables: {
      pot_hp_small: 3,
      pot_stm_small: 2,
      pot_hp_mid: 0,
    },
    advancementTier1: null,
    advancementTier2: null,
    advancementTier3: null,
    hiddenClassUnlocked: false,
    dailyClaimedAt: 0,
    statsRecord: {
      monstersDefeated: 0,
      dungeonsCleared: 0,
      orcChieftainSolos: 0,
      fadedGolemDefeatedAsAdventurer: false,
    },
  };
  const d = computeDerivedStats(player);
  player.hp = d.maxHp;
  player.stm = d.maxStm;
  return player;
}

/**
 * 골렘 전직 시 물리/마법 공격 스탯을 0으로 고정하고,
 * 기존에 투자했던 물리/마법 공격 스탯 전액을 자유 분배 포인트로 환급.
 */
export function convertPlayerToGolem(player) {
  const refunded = (player.baseStats.physAtk || 0) + (player.baseStats.magAtk || 0);
  player.classId = HIDDEN_CLASS.id;
  player.baseStats.physAtk = 0;
  player.baseStats.magAtk = 0;
  player.statPoints += refunded;
  player.advancementTier1 = null;
  player.advancementTier2 = null;
  player.advancementTier3 = null;
  const d = computeDerivedStats(player);
  player.hp = d.maxHp;
  player.stm = d.maxStm;
  return refunded;
}

export function getUnlockedSkills(classId, level) {
  const meta = getClassMeta(classId);
  return meta.skills.filter((s) => s.unlockLevel <= level || s.kind === 'tbd');
}

export function playerToCombatant(player) {
  const d = computeDerivedStats(player);
  const meta = getClassMeta(player.classId);
  return {
    id: `user_${player.userId}`,
    userId: player.userId,
    name: `${player.name} (${meta.name})`,
    isPlayer: true,
    isBot: false,
    classId: player.classId,
    isGolem: player.classId === HIDDEN_CLASS.id,
    maxHp: d.maxHp,
    hp: Math.min(d.maxHp, Math.max(1, player.hp ?? d.maxHp)),
    maxStm: d.maxStm,
    stm: Math.min(d.maxStm, Math.max(0, player.stm ?? d.maxStm)),
    physPower: d.physPower,
    magPower: d.magPower,
    def: d.defense,
    agi: d.totalStats.agi,
    critChance: d.critChance,
    critDamage: d.critDamage,
    shield: 0,
    tauntTurns: 0,
    stunTurns: 0,
    buffTurns: 0,
    dodgeBonusPct: 0,
    critChanceBonus: 0,
    critDmgBonus: 0,
    damageBuffPct: 0,
    reflectTurns: 0,
    reflectPct: 0,
    dmgTakenThisTurn: 0,
    dmgReduceTurns: 0,
    dmgReducePct: 0,
    storeBlockedPct: 0,
    storedOffenseDamage: 0,
    cooldowns: {},
    skills: getUnlockedSkills(player.classId, player.level),
  };
}

export function createAiAllyCombatant(classId, targetLevel) {
  const cls = getClassMeta(classId);
  const lv = Math.max(1, targetLevel);
  const stats = {
    physAtk: cls.baseStats.physAtk + Math.round((lv - 1) * (cls.primaryStats?.includes('physAtk') ? 1.8 : 0.6)),
    magAtk: cls.baseStats.magAtk + Math.round((lv - 1) * (cls.primaryStats?.includes('magAtk') ? 1.8 : 0.5)),
    vit: cls.baseStats.vit + Math.round((lv - 1) * (cls.primaryStats?.includes('vit') ? 1.9 : 0.9)),
    def: cls.baseStats.def + Math.round((lv - 1) * (cls.primaryStats?.includes('def') ? 3.2 : 1.1)),
    agi: cls.baseStats.agi + Math.round((lv - 1) * (cls.primaryStats?.includes('agi') ? 1.9 : 0.8)),
    stm: cls.baseStats.stm + Math.round((lv - 1) * (cls.primaryStats?.includes('stm') ? 1.8 : 0.7)),
  };
  const maxHp = Math.round(80 + stats.vit * 14 + lv * 10);
  const maxStm = Math.round(40 + stats.stm * 6 + lv * 3);
  return {
    id: `ai_${classId}_${Math.random().toString(36).slice(2, 6)}`,
    name: PARTY_BOT_NAMES[classId] || cls.name,
    isPlayer: true,
    isBot: true,
    classId,
    isGolem: false,
    maxHp,
    hp: maxHp,
    maxStm,
    stm: maxStm,
    physPower: Math.round(stats.physAtk * 2 + lv * 3.2),
    magPower: Math.round(stats.magAtk * 2 + lv * 3.2),
    def: stats.def,
    agi: stats.agi,
    critChance: calcCritChance(stats.agi),
    critDamage: calcCritDamage(stats.agi),
    shield: 0,
    tauntTurns: 0,
    stunTurns: 0,
    buffTurns: 0,
    dodgeBonusPct: 0,
    critChanceBonus: 0,
    critDmgBonus: 0,
    damageBuffPct: 0,
    reflectTurns: 0,
    reflectPct: 0,
    dmgTakenThisTurn: 0,
    dmgReduceTurns: 0,
    dmgReducePct: 0,
    storeBlockedPct: 0,
    storedOffenseDamage: 0,
    cooldowns: {},
    skills: getUnlockedSkills(classId, lv + 1),
  };
}

export function monsterToCombatant(monsterId, idx = 0) {
  const m = getMonsterById(monsterId);
  return {
    id: `mob_${monsterId}_${idx}`,
    name: idx > 0 ? `${m.name} #${idx + 1}` : m.name,
    isPlayer: false,
    isGolem: false,
    monsterId: m.id,
    maxHp: m.hp,
    hp: m.hp,
    maxStm: 100,
    stm: 100,
    physPower: m.physPower,
    magPower: m.magPower,
    def: m.def,
    agi: m.agi,
    critChance: calcCritChance(m.agi * 0.5),
    critDamage: 145,
    shield: 0,
    tauntTurns: 0,
    stunTurns: 0,
    buffTurns: 0,
    dodgeBonusPct: 0,
    critChanceBonus: 0,
    critDmgBonus: 0,
    damageBuffPct: 0,
    reflectTurns: 0,
    reflectPct: 0,
    dmgTakenThisTurn: 0,
    dmgReduceTurns: 0,
    dmgReducePct: 0,
    storeBlockedPct: 0,
    storedOffenseDamage: 0,
    cooldowns: {},
  };
}

export function resolveTurnOrder(allies, enemies, priorityUnitId = null) {
  return [...allies, ...enemies]
    .filter((u) => u.hp > 0)
    .sort((a, b) => {
      if (priorityUnitId) {
        if (a.id === priorityUnitId) return -1;
        if (b.id === priorityUnitId) return 1;
      }
      if (b.agi !== a.agi) return b.agi - a.agi;
      if (a.isPlayer !== b.isPlayer) return a.isPlayer ? -1 : 1;
      return a.id.localeCompare(b.id);
    })
    .map((u) => u.id);
}

/**
 * 데미지 계산:
 * - 대상이 골렘(부동)이면 치명타 면역
 * - 회피율 체크 (대상 dodgeBonusPct)
 * - 전사 [꿰뚫기]: 치명타 발동 시 추가 +300% 데미지 (critExtraBonusPct)
 */
export function resolveDamage({
  rawPower,
  targetDef,
  targetIsGolem = false,
  targetDodgePct = 0,
  ignoreDefPct = 0,
  critChance = 5,
  critDamage = 150,
  extraCritChance = 0,
  extraCritDamage = 0,
  critExtraBonusPct = 0,
  attackerDmgBuffPct = 0,
  multiplier = 1,
}) {
  if (targetDodgePct > 0 && Math.random() * 100 < targetDodgePct) {
    return { dodged: true, damage: 0, isCrit: false, reductionPct: 0 };
  }

  const effectiveDef = Math.max(0, targetDef * (1 - ignoreDefPct / 100));
  const reduction = calcDamageReduction(effectiveDef);
  const variance = 0.92 + Math.random() * 0.16;

  const isCrit =
    !targetIsGolem && Math.random() * 100 < Math.min(95, critChance + extraCritChance);

  const totalMult =
    (multiplier + (isCrit && critExtraBonusPct ? critExtraBonusPct / 100 : 0)) *
    (1 + attackerDmgBuffPct / 100);
  const critMult = isCrit ? (critDamage + extraCritDamage) / 100 : 1;

  const damage = Math.max(1, Math.round(rawPower * totalMult * (1 - reduction) * critMult * variance));
  return {
    dodged: false,
    damage,
    isCrit,
    reductionPct: Number((reduction * 100).toFixed(1)),
  };
}

/**
 * 보호막 & 골렘 [디펜스] 50% 피해 감소 적용 후
 * 실제 입은 피해와 막은 피해를 반환한다.
 */
export function applyDamageWithMitigation(target, incomingDamage) {
  let remaining = incomingDamage;
  let reducedBySkill = 0;

  if (target.dmgReduceTurns > 0 && target.dmgReducePct > 0) {
    const afterReduce = Math.max(0, Math.round(remaining * (1 - target.dmgReducePct / 100)));
    reducedBySkill = remaining - afterReduce;
    remaining = afterReduce;
  }

  let absorbedByShield = 0;
  if (target.shield > 0 && remaining > 0) {
    absorbedByShield = Math.min(target.shield, remaining);
    target.shield -= absorbedByShield;
    remaining -= absorbedByShield;
  }

  const prevHp = target.hp;
  target.hp = Math.max(0, target.hp - remaining);
  const hpLost = prevHp - target.hp;
  const totalBlocked = reducedBySkill + absorbedByShield;

  target.dmgTakenThisTurn = (target.dmgTakenThisTurn || 0) + hpLost;

  if (target.storeBlockedPct > 0 && totalBlocked > 0) {
    const stored = Math.round(totalBlocked * (target.storeBlockedPct / 100));
    target.storedOffenseDamage = (target.storedOffenseDamage || 0) + stored;
  }

  return { hpLost, absorbedByShield, reducedBySkill, totalBlocked };
}

export function grantExp(player, gainedExp) {
  player.exp += gainedExp;
  let levelsGained = 0;
  while (player.exp >= player.expToNext) {
    player.exp -= player.expToNext;
    player.level += 1;
    player.statPoints += STAT_POINTS_PER_LEVEL;
    player.expToNext = getExpToNext(player.level);
    levelsGained += 1;
  }
  if (levelsGained > 0) {
    const d = computeDerivedStats(player);
    player.hp = d.maxHp;
    player.stm = d.maxStm;
  }
  return levelsGained;
}

export function bar(current, max, len = 10) {
  const ratio = max > 0 ? Math.max(0, Math.min(1, current / max)) : 0;
  const filled = Math.round(ratio * len);
  return '█'.repeat(filled) + '░'.repeat(len - filled);
}

export function formatEquipBonuses(item) {
  if (!item?.bonuses) return '-';
  const parts = [];
  if (item.bonuses.physAtk) parts.push(`물공 +${item.bonuses.physAtk}`);
  if (item.bonuses.magAtk) parts.push(`마공 +${item.bonuses.magAtk}`);
  if (item.bonuses.vit) parts.push(`체력 +${item.bonuses.vit}`);
  if (item.bonuses.def) parts.push(`방어 +${item.bonuses.def}`);
  if (item.bonuses.agi) parts.push(`민첩 +${item.bonuses.agi}`);
  if (item.bonuses.stm) parts.push(`기력 +${item.bonuses.stm}`);
  if (item.bonuses.flatPhysPower) parts.push(`물리피해 +${item.bonuses.flatPhysPower}`);
  if (item.bonuses.flatMagPower) parts.push(`마법피해 +${item.bonuses.flatMagPower}`);
  return parts.join(' · ') || '-';
}
