import {
  DEFENSE_CURVE_CONSTANT,
  HIDDEN_CLASS,
  PARTY_BOT_NAMES,
  getAnyClassMeta,
  getBaseClassById,
  getEquipmentById,
  getMonsterById,
} from '../data/gameData';
import type {
  AdvancementNode,
  AnyClassId,
  BaseClassId,
  CharacterState,
  Combatant,
  CustomAdvancements,
  DerivedStats,
  SkillDef,
  StatKey,
  Stats,
} from '../types/rpg';

export function getExpToNext(level: number): number {
  return Math.round(50 + Math.pow(level, 1.55) * 32);
}

/**
 * Diminishing-returns defense reduction formula:
 * DR = DEF / (DEF + K), where K = 100
 * Example:
 * - DEF 25 -> 20.0%
 * - DEF 50 -> 33.3%
 * - DEF 100 -> 50.0%
 * - DEF 200 -> 66.7%
 * - DEF 400 -> 80.0%
 */
export function calcDamageReduction(defense: number): number {
  const safeDef = Math.max(0, defense);
  return Math.min(0.95, safeDef / (safeDef + DEFENSE_CURVE_CONSTANT));
}

export function calcCritChance(agi: number): number {
  return Math.min(75, Number((5 + agi * 0.65).toFixed(1)));
}

export function calcCritDamage(agi: number): number {
  return Number((150 + agi * 1.1).toFixed(1));
}

export function getActiveAdvancementBonuses(
  character: CharacterState,
  customAdvancements: CustomAdvancements,
): { bonus: Partial<Stats>; activeNames: string[] } {
  const bonus: Partial<Stats> = {};
  const activeNames: string[] = [];

  if (character.classId === 'astral_wanderer') {
    return { bonus, activeNames };
  }

  const tree = customAdvancements[character.classId];
  const tiers: Array<{ id?: string; nodes: AdvancementNode[] }> = [
    { id: character.advancementTier1, nodes: tree.tier1 },
    { id: character.advancementTier2, nodes: tree.tier2 },
    { id: character.advancementTier3, nodes: tree.tier3 },
  ];

  for (const tier of tiers) {
    if (!tier.id) continue;
    const found = tier.nodes.find((n) => n.id === tier.id);
    if (!found) continue;
    activeNames.push(found.name);
    for (const [k, v] of Object.entries(found.statBonus)) {
      const key = k as StatKey;
      bonus[key] = (bonus[key] ?? 0) + (v ?? 0);
    }
  }

  return { bonus, activeNames };
}

export function getTotalStats(
  character: CharacterState,
  customAdvancements: CustomAdvancements,
): Stats {
  const total: Stats = { ...character.baseStats };

  // Equipment bonuses
  for (const itemId of Object.values(character.equipped)) {
    const item = getEquipmentById(itemId);
    if (!item) continue;
    total.physAtk += item.bonuses.physAtk ?? 0;
    total.magAtk += item.bonuses.magAtk ?? 0;
    total.vit += item.bonuses.vit ?? 0;
    total.def += item.bonuses.def ?? 0;
    total.agi += item.bonuses.agi ?? 0;
    total.stm += item.bonuses.stm ?? 0;
  }

  // Advancement bonuses
  const { bonus } = getActiveAdvancementBonuses(character, customAdvancements);
  total.physAtk += bonus.physAtk ?? 0;
  total.magAtk += bonus.magAtk ?? 0;
  total.vit += bonus.vit ?? 0;
  total.def += bonus.def ?? 0;
  total.agi += bonus.agi ?? 0;
  total.stm += bonus.stm ?? 0;

  return total;
}

export function computeDerivedStats(
  character: CharacterState,
  customAdvancements: CustomAdvancements,
): DerivedStats {
  const totalStats = getTotalStats(character, customAdvancements);

  let flatHp = 0;
  let flatStm = 0;
  let flatPhysPower = 0;
  let flatMagPower = 0;

  for (const itemId of Object.values(character.equipped)) {
    const item = getEquipmentById(itemId);
    if (!item) continue;
    flatHp += item.bonuses.flatHp ?? 0;
    flatStm += item.bonuses.flatStm ?? 0;
    flatPhysPower += item.bonuses.flatPhysPower ?? 0;
    flatMagPower += item.bonuses.flatMagPower ?? 0;
  }

  const maxHp = Math.round(80 + totalStats.vit * 14 + character.level * 10 + flatHp);
  const maxStm = Math.round(40 + totalStats.stm * 6 + character.level * 3 + flatStm);
  const physPower = Math.round(totalStats.physAtk * 2 + character.level * 2 + flatPhysPower);
  const magPower = Math.round(totalStats.magAtk * 2 + character.level * 2 + flatMagPower);
  const defense = Math.round(totalStats.def);
  const damageReduction = calcDamageReduction(defense);
  const damageReductionPct = Number((damageReduction * 100).toFixed(1));
  const initiative = Number((totalStats.agi + character.level * 0.5).toFixed(1));
  const critChance = calcCritChance(totalStats.agi);
  const critDamage = calcCritDamage(totalStats.agi);

  return {
    maxHp,
    maxStm,
    physPower,
    magPower,
    defense,
    damageReduction,
    damageReductionPct,
    initiative,
    critChance,
    critDamage,
  };
}

export function createInitialCharacter(
  classId: BaseClassId,
  name = '모험가',
  customAdvancements?: CustomAdvancements,
): CharacterState {
  const cls = getBaseClassById(classId);
  const char: CharacterState = {
    name,
    classId,
    level: 1,
    exp: 0,
    expToNext: getExpToNext(1),
    gold: 120,
    baseStats: { ...cls.baseStats },
    statPoints: 3,
    currentHp: 100,
    currentStm: 60,
    equipped: {
      weapon: cls.starterEquipmentIds.weapon,
      armor: cls.starterEquipmentIds.armor,
      offhand: cls.starterEquipmentIds.offhand,
      accessory: cls.starterEquipmentIds.accessory,
    },
    inventory: ['r_slime_charm'],
    consumables: {
      pot_hp_small: 3,
      pot_stm_small: 2,
    },
    hiddenClassUnlocked: false,
    statsRecord: {
      monstersDefeated: 0,
      dungeonsCleared: 0,
      orcChieftainSolos: 0,
      winStreak: 0,
      lowHpVictory: false,
    },
  };

  if (customAdvancements) {
    const derived = computeDerivedStats(char, customAdvancements);
    char.currentHp = derived.maxHp;
    char.currentStm = derived.maxStm;
  } else {
    char.currentHp = 80 + cls.baseStats.vit * 14 + 10;
    char.currentStm = 40 + cls.baseStats.stm * 6 + 3;
  }
  return char;
}

export function getUnlockedSkills(classId: AnyClassId, level: number): SkillDef[] {
  const meta = getAnyClassMeta(classId);
  return meta.skills.filter((s) => s.unlockLevel <= level);
}

export function characterToCombatant(
  character: CharacterState,
  customAdvancements: CustomAdvancements,
): Combatant {
  const d = computeDerivedStats(character, customAdvancements);
  const meta = getAnyClassMeta(character.classId);
  return {
    id: 'hero',
    name: `${character.name} (${meta.name})`,
    isPlayer: true,
    isHero: true,
    classId: character.classId,
    maxHp: d.maxHp,
    hp: Math.min(d.maxHp, Math.max(1, character.currentHp)),
    maxStm: d.maxStm,
    stm: Math.min(d.maxStm, Math.max(0, character.currentStm)),
    physPower: d.physPower,
    magPower: d.magPower,
    def: d.defense,
    agi: getTotalStats(character, customAdvancements).agi,
    critChance: d.critChance,
    critDamage: d.critDamage,
    shield: 0,
    tauntTurns: 0,
    defBuffTurns: 0,
    defBuffPct: 0,
    cooldowns: {},
    skills: meta.skills,
  };
}

export function createPartyBotCombatant(classId: BaseClassId, targetLevel: number): Combatant {
  const cls = getBaseClassById(classId);
  const levelScale = Math.max(1, targetLevel);
  const stats: Stats = {
    physAtk: cls.baseStats.physAtk + Math.round((levelScale - 1) * (cls.primaryStats.includes('physAtk') ? 2.1 : 0.7)),
    magAtk: cls.baseStats.magAtk + Math.round((levelScale - 1) * (cls.primaryStats.includes('magAtk') ? 2.1 : 0.6)),
    vit: cls.baseStats.vit + Math.round((levelScale - 1) * (cls.primaryStats.includes('vit') ? 2.2 : 1.0)),
    def: cls.baseStats.def + Math.round((levelScale - 1) * (cls.primaryStats.includes('def') ? 3.5 : 1.3)),
    agi: cls.baseStats.agi + Math.round((levelScale - 1) * (cls.primaryStats.includes('agi') ? 2.2 : 0.9)),
    stm: cls.baseStats.stm + Math.round((levelScale - 1) * (cls.primaryStats.includes('stm') ? 2.0 : 0.8)),
  };

  const maxHp = Math.round(80 + stats.vit * 14 + levelScale * 10);
  const maxStm = Math.round(40 + stats.stm * 6 + levelScale * 3);

  return {
    id: `ally_${classId}`,
    name: PARTY_BOT_NAMES[classId],
    isPlayer: true,
    isHero: false,
    classId,
    maxHp,
    hp: maxHp,
    maxStm,
    stm: maxStm,
    physPower: Math.round(stats.physAtk * 2 + levelScale * 2 + levelScale * 1.5),
    magPower: Math.round(stats.magAtk * 2 + levelScale * 2 + levelScale * 1.5),
    def: stats.def,
    agi: stats.agi,
    critChance: calcCritChance(stats.agi),
    critDamage: calcCritDamage(stats.agi),
    shield: 0,
    tauntTurns: 0,
    defBuffTurns: 0,
    defBuffPct: 0,
    cooldowns: {},
    skills: cls.skills.filter((s) => s.unlockLevel <= levelScale + 1),
  };
}

export function monsterToCombatant(monsterId: string, index: number): Combatant {
  const m = getMonsterById(monsterId);
  if (!m) {
    throw new Error(`Unknown monster: ${monsterId}`);
  }
  return {
    id: `enemy_${monsterId}_${index}`,
    name: index > 0 ? `${m.name} #${index + 1}` : m.name,
    isPlayer: false,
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
    defBuffTurns: 0,
    defBuffPct: 0,
    cooldowns: {},
  };
}

export function resolveTurnOrder(allies: Combatant[], enemies: Combatant[]): string[] {
  return [...allies, ...enemies]
    .filter((c) => c.hp > 0)
    .sort((a, b) => {
      if (b.agi !== a.agi) return b.agi - a.agi;
      if (a.isPlayer !== b.isPlayer) return a.isPlayer ? -1 : 1;
      return a.id.localeCompare(b.id);
    })
    .map((c) => c.id);
}

export function computeDamage(params: {
  rawPower: number;
  targetDef: number;
  targetDefBuffPct?: number;
  ignoreDefPct?: number;
  critChance: number;
  critDamage: number;
  extraCritChance?: number;
  multiplier?: number;
}): { damage: number; isCrit: boolean; reductionPct: number } {
  const {
    rawPower,
    targetDef,
    targetDefBuffPct = 0,
    ignoreDefPct = 0,
    critChance,
    critDamage,
    extraCritChance = 0,
    multiplier = 1,
  } = params;

  const effectiveDef = Math.max(
    0,
    targetDef * (1 + targetDefBuffPct / 100) * (1 - ignoreDefPct / 100),
  );
  const reduction = calcDamageReduction(effectiveDef);
  const variance = 0.92 + Math.random() * 0.16;
  const isCrit = Math.random() * 100 < Math.min(95, critChance + extraCritChance);
  const critMult = isCrit ? critDamage / 100 : 1;

  const damage = Math.max(1, Math.round(rawPower * multiplier * (1 - reduction) * critMult * variance));
  return {
    damage,
    isCrit,
    reductionPct: Number((reduction * 100).toFixed(1)),
  };
}

export function applyDamageToTarget(target: Combatant, damage: number): {
  absorbed: number;
  hpLost: number;
} {
  let remaining = damage;
  let absorbed = 0;
  if (target.shield > 0) {
    absorbed = Math.min(target.shield, remaining);
    target.shield -= absorbed;
    remaining -= absorbed;
  }
  const prevHp = target.hp;
  target.hp = Math.max(0, target.hp - remaining);
  return { absorbed, hpLost: prevHp - target.hp };
}

export function formatHpBar(current: number, max: number, length = 10): string {
  const ratio = max > 0 ? Math.max(0, Math.min(1, current / max)) : 0;
  const filled = Math.round(ratio * length);
  return '█'.repeat(filled) + '░'.repeat(length - filled);
}

export function grantExpAndLevelUp(
  char: CharacterState,
  gainedExp: number,
  customAdvancements: CustomAdvancements,
): { char: CharacterState; leveledUp: boolean; levelsGained: number } {
  const next = { ...char, exp: char.exp + gainedExp };
  let levelsGained = 0;
  while (next.exp >= next.expToNext) {
    next.exp -= next.expToNext;
    next.level += 1;
    next.statPoints += 3;
    next.expToNext = getExpToNext(next.level);
    levelsGained += 1;
  }
  if (levelsGained > 0) {
    const derived = computeDerivedStats(next, customAdvancements);
    next.currentHp = derived.maxHp;
    next.currentStm = derived.maxStm;
  }
  return { char: next, leveledUp: levelsGained > 0, levelsGained };
}

export function checkHiddenClassUnlock(char: CharacterState): boolean {
  if (char.hiddenClassUnlocked) return false;
  return char.statsRecord.orcChieftainSolos >= 1 || char.statsRecord.lowHpVictory;
}

export function getAdvancementDisplayName(
  character: CharacterState,
  customAdvancements: CustomAdvancements,
): string {
  if (character.classId === 'astral_wanderer') return HIDDEN_CLASS.name;
  const tree = customAdvancements[character.classId];
  const baseName = getBaseClassById(character.classId).name;
  const t3 = character.advancementTier3 && tree.tier3.find((n) => n.id === character.advancementTier3);
  if (t3) return t3.name;
  const t2 = character.advancementTier2 && tree.tier2.find((n) => n.id === character.advancementTier2);
  if (t2) return t2.name;
  const t1 = character.advancementTier1 && tree.tier1.find((n) => n.id === character.advancementTier1);
  if (t1) return t1.name;
  return baseName;
}
