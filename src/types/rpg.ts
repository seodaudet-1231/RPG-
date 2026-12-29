export type BaseClassId =
  | 'warrior'
  | 'archer'
  | 'guardian'
  | 'mage'
  | 'rogue'
  | 'priest';

export type HiddenClassId = 'astral_wanderer';
export type AnyClassId = BaseClassId | HiddenClassId;

export type StatKey = 'physAtk' | 'magAtk' | 'vit' | 'def' | 'agi' | 'stm';

export type Stats = Record<StatKey, number>;

export interface DerivedStats {
  maxHp: number;
  maxStm: number;
  physPower: number;
  magPower: number;
  defense: number;
  damageReduction: number; // 0..0.95 ratio using def / (def + K)
  damageReductionPct: number; // 0..95 percent
  initiative: number; // turn order score from agility
  critChance: number; // percent 0..75
  critDamage: number; // percent e.g. 150..350
}

export type SkillDamageType = 'physical' | 'magical' | 'heal' | 'shield' | 'buff';
export type SkillTargetType = 'enemy' | 'all_enemies' | 'self' | 'ally' | 'all_allies';

export interface SkillDef {
  id: string;
  name: string;
  description: string;
  stmCost: number;
  cooldown: number;
  damageType: SkillDamageType;
  targetType: SkillTargetType;
  multiplier: number; // scales off physPower, magPower, or maxHp for shield
  scalingStat: 'physAtk' | 'magAtk' | 'vit' | 'def' | 'agi' | 'stm';
  critBonus?: number; // extra crit chance percent
  tauntTurns?: number;
  defenseBuffPct?: number;
  ignoreDefPct?: number;
  unlockLevel: number;
}

export interface AdvancementNode {
  id: string;
  tier: 1 | 2 | 3; // 5 / 20 / 40
  requiredLevel: 5 | 20 | 40;
  name: string;
  summary: string;
  statBonus: Partial<Stats>;
  isPlaceholder: boolean;
}

export interface ClassDef {
  id: BaseClassId;
  name: string;
  role: string;
  primaryStats: StatKey[];
  description: string;
  accentColor: string;
  baseStats: Stats;
  starterEquipmentIds: {
    weapon: string;
    armor: string;
    offhand?: string;
    accessory?: string;
  };
  skills: SkillDef[];
  advancements: {
    tier1: AdvancementNode[];
    tier2: AdvancementNode[];
    tier3: AdvancementNode[];
  };
}

export interface HiddenClassDef {
  id: HiddenClassId;
  name: string;
  role: string;
  description: string;
  unlockConditionLabel: string;
  unlockHint: string;
  accentColor: string;
  baseStats: Stats;
  skills: SkillDef[];
}

export type EquipSlot = 'weapon' | 'armor' | 'offhand' | 'accessory';
export type ItemRarity = '일반' | '고급' | '희귀' | '영웅';

export interface EquipmentItem {
  id: string;
  name: string;
  slot: EquipSlot;
  rarity: ItemRarity;
  levelReq: number;
  allowedClasses?: AnyClassId[];
  price: number;
  bonuses: Partial<Stats> & {
    flatHp?: number;
    flatStm?: number;
    flatPhysPower?: number;
    flatMagPower?: number;
  };
  description: string;
}

export interface ConsumableItem {
  id: string;
  name: string;
  price: number;
  description: string;
  restoreHp?: number;
  restoreStm?: number;
}

export interface MonsterSkillDef {
  name: string;
  damageType: 'physical' | 'magical';
  multiplier: number;
  chance: number; // 0..1
  aoe?: boolean;
}

export interface MonsterDef {
  id: string;
  name: string;
  level: number;
  levelRange: string;
  isBoss?: boolean;
  region: string;
  description: string;
  imagePath?: string;
  hp: number;
  physPower: number;
  magPower: number;
  def: number;
  agi: number;
  expReward: number;
  goldReward: number;
  drops: Array<{
    itemId: string;
    chance: number;
  }>;
  skills: MonsterSkillDef[];
}

export interface DungeonDef {
  id: string;
  name: string;
  levelRange: string;
  minLevel: number;
  maxPartySize: number;
  bannerImage?: string;
  description: string;
  stages: string[][]; // arrays of monster IDs per wave
  clearGoldBonus: number;
  clearExpBonus: number;
  rewardItemIds: string[];
}

export interface CharacterState {
  name: string;
  classId: AnyClassId;
  level: number;
  exp: number;
  expToNext: number;
  gold: number;
  baseStats: Stats;
  statPoints: number;
  currentHp: number;
  currentStm: number;
  equipped: Partial<Record<EquipSlot, string>>;
  inventory: string[]; // equipment item IDs
  consumables: Record<string, number>;
  advancementTier1?: string;
  advancementTier2?: string;
  advancementTier3?: string;
  hiddenClassUnlocked: boolean;
  statsRecord: {
    monstersDefeated: number;
    dungeonsCleared: number;
    orcChieftainSolos: number;
    winStreak: number;
    lowHpVictory: boolean;
  };
}

export interface Combatant {
  id: string;
  name: string;
  isPlayer: boolean;
  isHero?: boolean;
  classId?: AnyClassId;
  monsterId?: string;
  maxHp: number;
  hp: number;
  maxStm: number;
  stm: number;
  physPower: number;
  magPower: number;
  def: number;
  agi: number;
  critChance: number;
  critDamage: number;
  shield: number;
  tauntTurns: number;
  defBuffTurns: number;
  defBuffPct: number;
  cooldowns: Record<string, number>;
  skills?: SkillDef[];
}

export interface CombatState {
  mode: 'solo' | 'dungeon';
  dungeonId?: string;
  stageIndex: number;
  totalStages: number;
  turn: number;
  allies: Combatant[];
  enemies: Combatant[];
  turnOrder: string[];
  activeLog: string[];
  status: 'active' | 'victory' | 'defeat' | 'fled';
  rewardSummary?: {
    exp: number;
    gold: number;
    drops: string[];
    leveledUp: boolean;
    newLevel: number;
    unlockedHidden?: boolean;
  };
}

export interface EmbedField {
  name: string;
  value: string;
  inline?: boolean;
}

export interface MessageButton {
  id: string;
  label: string;
  style: 'primary' | 'secondary' | 'success' | 'danger';
  action: string;
  disabled?: boolean;
}

export interface BotEmbed {
  title: string;
  description?: string;
  color: string;
  fields?: EmbedField[];
  footer?: string;
  thumbnailUrl?: string;
  bannerUrl?: string;
}

export interface ChatMessage {
  id: string;
  sender: 'user' | 'bot';
  authorName: string;
  timestamp: string;
  channel: WorkspaceChannel;
  text?: string;
  slashCommand?: string;
  embed?: BotEmbed;
  buttons?: MessageButton[];
}

export type WorkspaceChannel =
  | 'play'
  | 'dungeon'
  | 'character'
  | 'classes'
  | 'monsters'
  | 'code';

export type CustomAdvancements = Record<
  BaseClassId,
  {
    tier1: AdvancementNode[];
    tier2: AdvancementNode[];
    tier3: AdvancementNode[];
  }
>;
