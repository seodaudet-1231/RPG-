import fs from 'fs';
import path from 'path';
import { MAX_CHARACTER_SLOTS, STARTER_CLASS } from '../data/gameData.js';
import { getExpToNext } from './formulas.js';

const DATA_DIR = path.resolve(process.cwd(), 'data');
const ACCOUNTS_FILE = path.join(DATA_DIR, 'players.json');
const ACCOUNTS_TMP = path.join(DATA_DIR, 'players.json.tmp');
const GLOBAL_FILE = path.join(DATA_DIR, 'global.json');
const GLOBAL_TMP = path.join(DATA_DIR, 'global.json.tmp');

const accounts = new Map(); // userId -> { activeSlot: 0|1, slots: [player|null, player|null] }
let globalState = {
  hiddenOwners: {
    golem: null, // { userId, slotIndex, name, unlockedAt }
  },
};

function normalizePlayer(userId, raw, slotIndex = 0) {
  if (!raw) return null;
  return {
    userId,
    slotIndex,
    name: raw.name || '모험가',
    classId: raw.classId || STARTER_CLASS.id,
    level: raw.level ?? 1,
    exp: raw.exp ?? 0,
    expToNext: raw.expToNext ?? getExpToNext(raw.level ?? 1),
    gold: raw.gold ?? 120,
    baseStats: {
      physAtk: raw.classId === 'golem' ? 0 : raw.baseStats?.physAtk ?? 10,
      magAtk: raw.classId === 'golem' ? 0 : raw.baseStats?.magAtk ?? 6,
      vit: raw.baseStats?.vit ?? 10,
      def: raw.baseStats?.def ?? 8,
      agi: raw.baseStats?.agi ?? 9,
      stm: raw.baseStats?.stm ?? 9,
    },
    statPoints: raw.statPoints ?? 3,
    hp: raw.hp ?? 200,
    stm: raw.stm ?? 80,
    equipped: {
      weapon: raw.equipped?.weapon || null,
      armor: raw.equipped?.armor || null,
      offhand: raw.equipped?.offhand || null,
      accessory: raw.equipped?.accessory || null,
    },
    inventory: Array.isArray(raw.inventory) ? raw.inventory : [],
    consumables: {
      pot_hp_small: raw.consumables?.pot_hp_small ?? 0,
      pot_stm_small: raw.consumables?.pot_stm_small ?? 0,
      pot_hp_mid: raw.consumables?.pot_hp_mid ?? 0,
    },
    advancementTier1: raw.advancementTier1 || null,
    advancementTier2: raw.advancementTier2 || null,
    advancementTier3: raw.advancementTier3 || null,
    hiddenClassUnlocked: Boolean(raw.hiddenClassUnlocked),
    dailyClaimedAt: raw.dailyClaimedAt ?? 0,
    statsRecord: {
      monstersDefeated: raw.statsRecord?.monstersDefeated ?? 0,
      dungeonsCleared: raw.statsRecord?.dungeonsCleared ?? 0,
      orcChieftainSolos: raw.statsRecord?.orcChieftainSolos ?? 0,
      fadedGolemDefeatedAsAdventurer: Boolean(raw.statsRecord?.fadedGolemDefeatedAsAdventurer),
    },
  };
}

function normalizeAccount(userId, raw) {
  // 구 단일 캐릭터 포맷 자동 마이그레이션
  if (raw && !Array.isArray(raw.slots)) {
    return {
      activeSlot: 0,
      slots: [normalizePlayer(userId, raw, 0), null],
    };
  }
  const slots = [];
  for (let i = 0; i < MAX_CHARACTER_SLOTS; i++) {
    slots.push(normalizePlayer(userId, raw?.slots?.[i], i));
  }
  const activeSlot = raw?.activeSlot === 1 && slots[1] ? 1 : 0;
  return { activeSlot, slots };
}

export function loadPlayers() {
  try {
    if (!fs.existsSync(DATA_DIR)) fs.mkdirSync(DATA_DIR, { recursive: true });
    if (fs.existsSync(ACCOUNTS_FILE)) {
      const rawObj = JSON.parse(fs.readFileSync(ACCOUNTS_FILE, 'utf-8'));
      for (const [id, data] of Object.entries(rawObj)) {
        accounts.set(id, normalizeAccount(id, data));
      }
    }
    if (fs.existsSync(GLOBAL_FILE)) {
      const g = JSON.parse(fs.readFileSync(GLOBAL_FILE, 'utf-8'));
      globalState = {
        hiddenOwners: {
          golem: g?.hiddenOwners?.golem || null,
        },
      };
    }
  } catch (err) {
    console.error('[storage] 데이터 불러오기 실패:', err);
  }
}

export function savePlayers() {
  try {
    if (!fs.existsSync(DATA_DIR)) fs.mkdirSync(DATA_DIR, { recursive: true });
    fs.writeFileSync(ACCOUNTS_TMP, JSON.stringify(Object.fromEntries(accounts), null, 2), 'utf-8');
    fs.renameSync(ACCOUNTS_TMP, ACCOUNTS_FILE);
  } catch (err) {
    console.error('[storage] players.json 저장 실패:', err);
  }
}

function saveGlobal() {
  try {
    if (!fs.existsSync(DATA_DIR)) fs.mkdirSync(DATA_DIR, { recursive: true });
    fs.writeFileSync(GLOBAL_TMP, JSON.stringify(globalState, null, 2), 'utf-8');
    fs.renameSync(GLOBAL_TMP, GLOBAL_FILE);
  } catch (err) {
    console.error('[storage] global.json 저장 실패:', err);
  }
}

export function getAccount(userId) {
  return accounts.get(userId) || null;
}

export function getOrCreateAccount(userId) {
  let acc = accounts.get(userId);
  if (!acc) {
    acc = { activeSlot: 0, slots: [null, null] };
    accounts.set(userId, acc);
  }
  return acc;
}

export function getPlayer(userId) {
  const acc = accounts.get(userId);
  if (!acc) return null;
  return acc.slots[acc.activeSlot] || acc.slots.find(Boolean) || null;
}

export function getPlayerInSlot(userId, slotIndex) {
  const acc = accounts.get(userId);
  if (!acc) return null;
  return acc.slots[slotIndex] || null;
}

export function setPlayerInSlot(userId, slotIndex, player) {
  const acc = getOrCreateAccount(userId);
  player.slotIndex = slotIndex;
  acc.slots[slotIndex] = player;
  acc.activeSlot = slotIndex;
  savePlayers();
  return player;
}

export function setPlayer(player) {
  const acc = getOrCreateAccount(player.userId);
  const idx = player.slotIndex ?? acc.activeSlot ?? 0;
  player.slotIndex = idx;
  acc.slots[idx] = player;
  savePlayers();
  return player;
}

export function switchActiveSlot(userId, slotIndex) {
  const acc = accounts.get(userId);
  if (!acc || !acc.slots[slotIndex]) return null;
  acc.activeSlot = slotIndex;
  savePlayers();
  return acc.slots[slotIndex];
}

export function getAllPlayers() {
  const list = [];
  for (const acc of accounts.values()) {
    for (const p of acc.slots) {
      if (p) list.push(p);
    }
  }
  return list;
}

// 전 서버 유일 히든 직업 [골렘] 소유자 관리
export function getHiddenOwner(hiddenId = 'golem') {
  return globalState.hiddenOwners[hiddenId] || null;
}

export function claimHiddenClass(hiddenId, player) {
  if (globalState.hiddenOwners[hiddenId]) return false;
  globalState.hiddenOwners[hiddenId] = {
    userId: player.userId,
    slotIndex: player.slotIndex ?? 0,
    name: player.name,
    unlockedAt: new Date().toISOString(),
  };
  player.hiddenClassUnlocked = true;
  saveGlobal();
  savePlayers();
  return true;
}
