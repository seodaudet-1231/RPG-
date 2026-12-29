import {
  HIDDEN_CLASS,
  STARTER_CLASS,
  getConsumableById,
  getDungeonById,
  getEquipmentById,
  getMonsterById,
} from '../data/gameData.js';
import {
  applyDamageWithMitigation,
  computeDerivedStats,
  convertPlayerToGolem,
  createAiAllyCombatant,
  grantExp,
  monsterToCombatant,
  playerToCombatant,
  resolveDamage,
  resolveTurnOrder,
} from './formulas.js';
import {
  claimHiddenClass,
  getHiddenOwner,
  getPlayer,
  setPlayer,
} from './storage.js';

// sessionId -> session (1~4인 실유저 파티 공유 세션 지원)
const activeSessions = new Map();
// userId -> sessionId (중복 전투 방지 및 모든 파티원 세션 조회)
const userToSessionId = new Map();
// roomId -> room
const partyRooms = new Map();

const COMBAT_TIMEOUT_MS = 10 * 60 * 1000;

function registerSession(session) {
  activeSessions.set(session.id, session);
  const ids = session.participantIds?.length ? session.participantIds : [session.ownerId];
  for (const uid of ids) {
    userToSessionId.set(uid, session.id);
  }
}

function unregisterSession(session) {
  activeSessions.delete(session.id);
  const ids = session.participantIds?.length ? session.participantIds : [session.ownerId];
  for (const uid of ids) {
    if (userToSessionId.get(uid) === session.id) {
      userToSessionId.delete(uid);
    }
  }
}

export function getSessionById(sessionId) {
  const s = activeSessions.get(sessionId);
  if (!s) return null;
  if (Date.now() - s.updatedAt > COMBAT_TIMEOUT_MS) {
    unregisterSession(s);
    return null;
  }
  return s;
}

export function getActiveCombat(userId) {
  const sid = userToSessionId.get(userId);
  if (!sid) return null;
  return getSessionById(sid);
}

export function clearActiveCombat(userId) {
  const s = getActiveCombat(userId);
  if (!s) return;
  if (s.mode === 'dungeon' && s.participantIds?.length > 1) return; // 다인 파티는 본인 이탈로 전체 삭제하지 않음
  unregisterSession(s);
}

export function createSoloCombat(player, monsterId) {
  const monster = getMonsterById(monsterId);
  if (!monster) return null;
  const hero = playerToCombatant(player);
  const enemy = monsterToCombatant(monster.id, 0);
  const order = resolveTurnOrder([hero], [enemy]);
  const session = {
    id: `solo_${player.userId}_${Date.now().toString(36)}`,
    mode: 'solo',
    ownerId: player.userId,
    participantIds: [player.userId],
    pendingActions: {},
    stageIndex: 0,
    totalStages: 1,
    turn: 1,
    allies: [hero],
    enemies: [enemy],
    logs: [
      `${monster.name} (${monster.levelRange}) 등장!`,
      `선공: ${order[0] === hero.id ? hero.name : enemy.name}`,
    ],
    updatedAt: Date.now(),
  };
  registerSession(session);
  return session;
}

export function createPartyRoom(hostPlayer, dungeonId) {
  const dungeon = getDungeonById(dungeonId);
  if (!dungeon) return null;
  const roomId = `${hostPlayer.userId}_${Date.now().toString(36)}`;
  const room = {
    id: roomId,
    hostId: hostPlayer.userId,
    dungeonId: dungeon.id,
    humanMembers: [{ userId: hostPlayer.userId, name: hostPlayer.name, classId: hostPlayer.classId }],
    aiClasses: [],
    createdAt: Date.now(),
  };
  partyRooms.set(roomId, room);
  return room;
}

export function getPartyRoom(roomId) {
  return partyRooms.get(roomId) || null;
}

export function deletePartyRoom(roomId) {
  partyRooms.delete(roomId);
}

export function joinPartyRoom(room, player) {
  const dungeon = getDungeonById(room.dungeonId);
  const total = room.humanMembers.length + room.aiClasses.length;
  if (room.humanMembers.some((m) => m.userId === player.userId)) return '이미 파티에 참가 중입니다.';
  if (getActiveCombat(player.userId)) return '현재 다른 전투에 참여 중입니다. 전투를 마친 뒤 참가하세요.';
  if (total >= dungeon.maxPartySize) return '파티 인원이 가득 찼습니다.';
  room.humanMembers.push({ userId: player.userId, name: player.name, classId: player.classId });
  return null;
}

export function leavePartyRoom(room, userId) {
  room.humanMembers = room.humanMembers.filter((m) => m.userId !== userId);
}

export function fillPartyWithAi(room) {
  const dungeon = getDungeonById(room.dungeonId);
  const preferredOrder = ['guardian', 'priest', 'mage', 'archer', 'rogue', 'warrior'];
  const existing = new Set([
    ...room.humanMembers.map((m) => m.classId),
    ...room.aiClasses,
  ]);
  for (const cId of preferredOrder) {
    if (room.humanMembers.length + room.aiClasses.length >= dungeon.maxPartySize) break;
    if (!existing.has(cId)) {
      room.aiClasses.push(cId);
      existing.add(cId);
    }
  }
}

export function startDungeonCombat(room) {
  const dungeon = getDungeonById(room.dungeonId);
  const host = getPlayer(room.hostId);
  if (!host || !dungeon) return null;

  // 모든 실유저가 이미 전투 중인지 확인
  for (const member of room.humanMembers) {
    if (getActiveCombat(member.userId)) return null;
  }

  const allies = [];
  for (const member of room.humanMembers) {
    const p = getPlayer(member.userId);
    if (p) allies.push(playerToCombatant(p));
  }
  for (const cId of room.aiClasses) {
    allies.push(createAiAllyCombatant(cId, host.level));
  }

  const firstWave = dungeon.stages[0].map((mId, idx) => monsterToCombatant(mId, idx));
  const session = {
    id: `dng_${room.hostId}_${Date.now().toString(36)}`,
    mode: 'dungeon',
    dungeonId: dungeon.id,
    ownerId: room.hostId,
    participantIds: room.humanMembers.map((m) => m.userId),
    pendingActions: {},
    stageIndex: 0,
    totalStages: dungeon.stages.length,
    turn: 1,
    allies,
    enemies: firstWave,
    logs: [
      `[${dungeon.name}] 1/${dungeon.stages.length} 구간 입장! (실유저 ${room.humanMembers.length}명 · AI ${room.aiClasses.length}명)`,
      `등장: ${firstWave.map((e) => e.name).join(', ')}`,
    ],
    updatedAt: Date.now(),
  };

  deletePartyRoom(room.id);
  registerSession(session);
  return session;
}

export function getLivingHumanAllies(session) {
  return session.allies.filter((a) => !a.isBot && a.userId && a.hp > 0);
}

export function submitPartyAction(session, userId, action) {
  const ally = session.allies.find((a) => a.userId === userId);
  if (!ally) return { error: '이 파티의 참여자가 아닙니다.' };
  if (ally.hp <= 0) return { error: '전투불능 상태에서는 행동할 수 없습니다.' };
  session.pendingActions[userId] = action;
  session.updatedAt = Date.now();

  const living = getLivingHumanAllies(session);
  const readyCount = living.filter((a) => Boolean(session.pendingActions[a.userId])).length;
  const allReady = readyCount === living.length;
  return { error: null, allReady, readyCount, totalLiving: living.length };
}

function tryApplyStun(target, chance, turns, logs) {
  if (Math.random() >= chance) return;
  if (target.isGolem) {
    logs.push(`${target.name} [부동] 효과로 상태이상(스턴) 면역!`);
    return;
  }
  target.stunTurns = Math.max(target.stunTurns, turns);
  logs.push(`${target.name} ${turns}턴 스턴!`);
}

function executeSkill(actor, skill, allies, enemies, logs) {
  if (skill.kind === 'tbd' || skill.disabled) {
    logs.push(`${actor.name} · 아직 미정인 스킬입니다.`);
    return;
  }

  actor.stm = Math.max(0, actor.stm - skill.stmCost);
  if (skill.cooldown > 0) actor.cooldowns[skill.id] = skill.cooldown;

  // 모험가: 응급 처치 (최대 체력 15%)
  if (skill.kind === 'heal_pct') {
    const amt = Math.round(actor.maxHp * (skill.healMaxHpPct / 100));
    actor.hp = Math.min(actor.maxHp, actor.hp + amt);
    logs.push(`${actor.name} [${skill.name}] -> 체력 +${amt} (${skill.healMaxHpPct}%)`);
    return;
  }

  // 사제: 치유의 기도 (최대 체력 25% + 마공)
  if (skill.kind === 'heal_hybrid') {
    const target = allies.filter((a) => a.hp > 0).sort((a, b) => a.hp / a.maxHp - b.hp / b.maxHp)[0];
    if (!target) return;
    const amt = Math.round(target.maxHp * (skill.healMaxHpPct / 100) + actor.magPower * (skill.multiplier || 1));
    target.hp = Math.min(target.maxHp, target.hp + amt);
    logs.push(`${actor.name} [${skill.name}] -> ${target.name} 체력 +${amt}`);
    return;
  }

  // 사제: 축복 (정화 + 회복 + 보호막)
  if (skill.kind === 'sanctuary') {
    for (const a of allies.filter((x) => x.hp > 0)) {
      const healAmt = Math.round(a.maxHp * (skill.healMaxHpPct / 100));
      const shieldAmt = Math.round(a.maxHp * (skill.shieldMaxHpPct / 100));
      a.hp = Math.min(a.maxHp, a.hp + healAmt);
      a.shield += shieldAmt;
      if (skill.cleanse) a.stunTurns = 0;
      logs.push(`${actor.name} [${skill.name}] -> ${a.name} 회복+${healAmt}, 보호막+${shieldAmt}`);
    }
    return;
  }

  // 궁수 폭풍도약 / 도적 연막 은신 버프
  if (skill.kind === 'buff') {
    actor.buffTurns = skill.buffTurns || 2;
    actor.dodgeBonusPct = Math.max(actor.dodgeBonusPct, skill.dodgeBonusPct || 0);
    actor.critChanceBonus = Math.max(actor.critChanceBonus, skill.critChanceBonus || 0);
    actor.critDmgBonus = Math.max(actor.critDmgBonus, skill.critDmgBonus || 0);
    actor.damageBuffPct = Math.max(actor.damageBuffPct, skill.damageBuffPct || 0);
    logs.push(
      `${actor.name} [${skill.name}] (${actor.buffTurns}턴) 회피+${actor.dodgeBonusPct}% 치확+${actor.critChanceBonus}% 치피+${actor.critDmgBonus}% 피해+${actor.damageBuffPct}%`,
    );
    return;
  }

  // 호위 카운터 (이번 턴 입은 피해 80% 반사)
  if (skill.kind === 'counter') {
    actor.reflectTurns = 1;
    actor.reflectPct = skill.reflectPct || 80;
    if (skill.tauntTurns) actor.tauntTurns = skill.tauntTurns;
    logs.push(`${actor.name} [${skill.name}] 준비! (입은 피해 ${actor.reflectPct}% 반사 · 도발)`);
    return;
  }

  // 골렘 1스킬: 디펜스
  if (skill.kind === 'golem_defense') {
    const shieldAmt = Math.round(actor.maxHp * (skill.shieldMaxHpPct / 100));
    actor.shield += shieldAmt;
    actor.dmgReduceTurns = 1;
    actor.dmgReducePct = skill.dmgReducePct || 50;
    actor.storeBlockedPct = skill.storeBlockedPct || 75;
    logs.push(`${actor.name} [디펜스] 보호막 +${shieldAmt} · 1턴 피해감소 50% · 막은 피해 75% 저장`);
    return;
  }

  // 골렘 2스킬: 오펜스
  if (skill.kind === 'golem_offense') {
    const target = enemies.find((e) => e.hp > 0);
    if (!target) return;
    const stored = actor.storedOffenseDamage || 0;
    const defAmp = 1 + actor.def / 150;
    const baseFromDef = Math.round(actor.def * 1.2);
    const totalRaw = Math.round((stored + baseFromDef) * defAmp);
    actor.storedOffenseDamage = 0;

    const dmgRes = resolveDamage({
      rawPower: totalRaw,
      targetDef: target.def,
      targetIsGolem: target.isGolem,
      targetDodgePct: target.buffTurns > 0 ? target.dodgeBonusPct : 0,
      critChance: 0,
      critDamage: 100,
      multiplier: 1,
    });
    if (dmgRes.dodged) {
      logs.push(`${actor.name} [오펜스] -> ${target.name} 회피!`);
      return;
    }
    applyDamageWithMitigation(target, dmgRes.damage);
    logs.push(
      `${actor.name} [오펜스] 방출(저장 ${stored} · 방어증폭 x${defAmp.toFixed(2)}) -> ${target.name} ${dmgRes.damage}`,
    );
    return;
  }

  const targets =
    skill.targetType === 'all_enemies'
      ? enemies.filter((e) => e.hp > 0)
      : [enemies.find((e) => e.hp > 0)].filter(Boolean);

  if (skill.shieldMaxHpPct) {
    const shieldAmt = Math.round(actor.maxHp * (skill.shieldMaxHpPct / 100));
    actor.shield += shieldAmt;
    logs.push(`${actor.name} 보호막 +${shieldAmt}`);
  }
  if (skill.tauntTurns) {
    actor.tauntTurns = skill.tauntTurns;
  }

  const rawPower = skill.scalingStat === 'magAtk' ? actor.magPower : actor.physPower;

  for (const target of targets) {
    const hitCount =
      skill.minHits && skill.maxHits
        ? skill.minHits + Math.floor(Math.random() * (skill.maxHits - skill.minHits + 1))
        : skill.hits || 1;

    let totalDmg = 0;
    let critCount = 0;
    let dodgeCount = 0;

    for (let h = 0; h < hitCount; h++) {
      if (target.hp <= 0) break;
      const res = resolveDamage({
        rawPower,
        targetDef: target.def,
        targetIsGolem: target.isGolem,
        targetDodgePct: target.buffTurns > 0 ? target.dodgeBonusPct : 0,
        ignoreDefPct: skill.ignoreDefPct || 0,
        critChance: actor.critChance,
        critDamage: actor.critDamage,
        extraCritChance: (skill.critBonus || 0) + (actor.buffTurns > 0 ? actor.critChanceBonus : 0),
        extraCritDamage: actor.buffTurns > 0 ? actor.critDmgBonus : 0,
        critExtraBonusPct: skill.critExtraBonusPct || 0,
        attackerDmgBuffPct: actor.buffTurns > 0 ? actor.damageBuffPct : 0,
        multiplier: skill.multiplier,
      });
      if (res.dodged) {
        dodgeCount += 1;
        continue;
      }
      applyDamageWithMitigation(target, res.damage);
      totalDmg += res.damage;
      if (res.isCrit) critCount += 1;
    }

    const hitText = hitCount > 1 ? ` ${hitCount}타` : '';
    const critText = critCount > 0 ? ` (치명타 ${critCount})` : '';
    const dodgeText = dodgeCount > 0 ? ` (회피 ${dodgeCount})` : '';
    logs.push(`${actor.name} [${skill.name}]${hitText} -> ${target.name} ${totalDmg}${critText}${dodgeText}`);

    if (target.hp > 0 && skill.stunChance) {
      tryApplyStun(target, skill.stunChance, skill.stunTurns || 1, logs);
    }
  }
}

function executeHumanAction(actor, action, allies, enemies, logs) {
  if (actor.hp <= 0) return;
  if (actor.stunTurns > 0) {
    logs.push(`${actor.name} 스턴으로 행동 불가!`);
    return;
  }

  const playerRecord = getPlayer(actor.userId);

  if (action === 'attack' || !action) {
    const target = enemies.find((e) => e.hp > 0);
    if (!target) return;
    actor.stm = Math.min(actor.maxStm, actor.stm + 6);
    const rawPower = actor.isGolem
      ? Math.max(1, Math.round(actor.def * 0.45))
      : actor.magPower > actor.physPower
        ? actor.magPower
        : actor.physPower;

    const res = resolveDamage({
      rawPower,
      targetDef: target.def,
      targetIsGolem: target.isGolem,
      critChance: actor.isGolem ? 0 : actor.critChance,
      critDamage: actor.critDamage,
      extraCritChance: actor.buffTurns > 0 ? actor.critChanceBonus : 0,
      extraCritDamage: actor.buffTurns > 0 ? actor.critDmgBonus : 0,
      attackerDmgBuffPct: actor.buffTurns > 0 ? actor.damageBuffPct : 0,
    });
    if (res.dodged) {
      logs.push(`${actor.name} 기본공격 -> ${target.name} 회피!`);
    } else {
      applyDamageWithMitigation(target, res.damage);
      logs.push(`${actor.name} 기본공격 -> ${target.name} ${res.damage}${res.isCrit ? ' 치명타!' : ''} (+6 기력)`);
    }
    return;
  }

  if (action.startsWith('skill_')) {
    const skId = action.slice(6);
    const sk = (actor.skills || []).find((s) => s.id === skId);
    if (sk && actor.stm >= sk.stmCost && !(actor.cooldowns[sk.id] > 0)) {
      executeSkill(actor, sk, allies, enemies, logs);
    } else {
      // 기력/쿨타임 부족 시 기본 공격으로 폴백
      executeHumanAction(actor, 'attack', allies, enemies, logs);
    }
    return;
  }

  if (action.startsWith('item_') && playerRecord) {
    const itemId = action.slice(5);
    const pot = getConsumableById(itemId);
    if (pot && (playerRecord.consumables[itemId] || 0) > 0) {
      playerRecord.consumables[itemId] -= 1;
      if (pot.restoreHp) actor.hp = Math.min(actor.maxHp, actor.hp + pot.restoreHp);
      if (pot.restoreStm) actor.stm = Math.min(actor.maxStm, actor.stm + pot.restoreStm);
      setPlayer(playerRecord);
      logs.push(`${actor.name} [${pot.name}] 사용!`);
    }
  }
}

function executeAiAlly(bot, allies, enemies, logs) {
  if (bot.stunTurns > 0) {
    logs.push(`${bot.name} 스턴으로 행동 불가!`);
    return;
  }
  const skills = (bot.skills || []).filter((s) => !s.disabled && s.kind !== 'tbd');
  const lowestRatio = allies.filter((a) => a.hp > 0).reduce((m, a) => Math.min(m, a.hp / a.maxHp), 1);

  if (bot.classId === 'priest' && lowestRatio < 0.72) {
    const heal = skills.find(
      (s) => (s.kind === 'heal_hybrid' || s.kind === 'sanctuary') && bot.stm >= s.stmCost && !(bot.cooldowns[s.id] > 0),
    );
    if (heal) return executeSkill(bot, heal, allies, enemies, logs);
  }
  if (bot.classId === 'guardian' && bot.tauntTurns === 0) {
    const tank = skills.find((s) => s.tauntTurns && bot.stm >= s.stmCost && !(bot.cooldowns[s.id] > 0));
    if (tank) return executeSkill(bot, tank, allies, enemies, logs);
  }
  const readySkill = skills.find(
    (s) => bot.stm >= s.stmCost && !(bot.cooldowns[s.id] > 0) && s.kind !== 'heal_hybrid' && s.kind !== 'sanctuary',
  );
  if (readySkill && Math.random() < 0.6) return executeSkill(bot, readySkill, allies, enemies, logs);

  const target = enemies.find((e) => e.hp > 0);
  if (!target) return;
  bot.stm = Math.min(bot.maxStm, bot.stm + 6);
  const res = resolveDamage({
    rawPower: bot.magPower > bot.physPower ? bot.magPower : bot.physPower,
    targetDef: target.def,
    targetIsGolem: target.isGolem,
    critChance: bot.critChance,
    critDamage: bot.critDamage,
  });
  if (!res.dodged) {
    applyDamageWithMitigation(target, res.damage);
    logs.push(`${bot.name} 기본공격 -> ${target.name} ${res.damage}${res.isCrit ? ' 치명타!' : ''}`);
  }
}

function executeEnemy(enemy, allies, logs) {
  if (enemy.stunTurns > 0) {
    logs.push(`${enemy.name} 스턴으로 행동 불가!`);
    return;
  }
  const alive = allies.filter((a) => a.hp > 0);
  if (alive.length === 0) return;

  const mDef = getMonsterById(enemy.monsterId);
  const skill = mDef?.skills.find((s) => Math.random() < s.chance);

  const hitOne = (target, dmgType, mult, skillLabel) => {
    const res = resolveDamage({
      rawPower: dmgType === 'magical' ? enemy.magPower : enemy.physPower,
      targetDef: target.def,
      targetIsGolem: target.isGolem,
      targetDodgePct: target.buffTurns > 0 ? target.dodgeBonusPct : 0,
      critChance: enemy.critChance,
      critDamage: enemy.critDamage,
      multiplier: mult,
    });
    if (res.dodged) {
      logs.push(`${enemy.name} ${skillLabel} -> ${target.name} 회피!`);
      return;
    }
    const mit = applyDamageWithMitigation(target, res.damage);
    const blockNote = mit.totalBlocked > 0 ? ` (방어/감소 ${mit.totalBlocked})` : '';
    logs.push(`${enemy.name} ${skillLabel} -> ${target.name} ${mit.hpLost}${res.isCrit ? ' 치명타!' : ''}${blockNote}`);

    if (skill?.stunChance && target.hp > 0) {
      tryApplyStun(target, skill.stunChance, 1, logs);
    }

    // 호위 카운터 반사
    if (target.reflectTurns > 0 && target.reflectPct > 0 && mit.hpLost > 0 && enemy.hp > 0) {
      const reflected = Math.max(1, Math.round(mit.hpLost * (target.reflectPct / 100)));
      applyDamageWithMitigation(enemy, reflected);
      logs.push(`${target.name} [카운터] -> ${enemy.name} ${reflected} 반사!`);
    }
  };

  if (skill?.aoe) {
    for (const t of alive) {
      hitOne(t, skill.damageType, skill.multiplier, `[${skill.name}]`);
    }
    return;
  }

  const taunter = alive.find((a) => a.tauntTurns > 0);
  const target = taunter || alive[Math.floor(Math.random() * alive.length)];
  hitOne(target, skill?.damageType || 'physical', skill?.multiplier || 1, skill ? `[${skill.name}]` : '공격');
}

/**
 * 1~4인 실유저 파티 & 1인 사냥 공통 라운드 해석 함수.
 * actionByUserMap: { [userId]: 'attack' | 'skill_xxx' | 'item_xxx' }
 */
export function resolveCombatRound(session, actionByUserMap) {
  session.updatedAt = Date.now();
  const { allies, enemies, logs } = session;

  // 턴 시작 시 쿨다운/턴제 감소
  for (const unit of [...allies, ...enemies]) {
    for (const k of Object.keys(unit.cooldowns)) {
      if (unit.cooldowns[k] > 0) unit.cooldowns[k] -= 1;
    }
    if (unit.tauntTurns > 0) unit.tauntTurns -= 1;
    unit.dmgTakenThisTurn = 0;
  }

  // 호위 [돌진] 선공 우선권자 목록 수집
  const priorityIds = new Set();
  for (const ally of allies) {
    if (ally.isBot || !ally.userId || ally.hp <= 0) continue;
    const act = actionByUserMap[ally.userId] || 'attack';
    if (act.startsWith('skill_')) {
      const sk = (ally.skills || []).find((s) => s.id === act.slice(6));
      if (sk?.priorityMove) priorityIds.add(ally.id);
    }
  }

  const order = [...allies, ...enemies]
    .filter((u) => u.hp > 0)
    .sort((a, b) => {
      const aP = priorityIds.has(a.id) ? 1 : 0;
      const bP = priorityIds.has(b.id) ? 1 : 0;
      if (bP !== aP) return bP - aP;
      if (b.agi !== a.agi) return b.agi - a.agi;
      if (a.isPlayer !== b.isPlayer) return a.isPlayer ? -1 : 1;
      return a.id.localeCompare(b.id);
    })
    .map((u) => u.id);

  for (const unitId of order) {
    if (allies.every((a) => a.hp <= 0) || enemies.every((e) => e.hp <= 0)) break;
    const ally = allies.find((a) => a.id === unitId);
    if (ally) {
      if (!ally.isBot && ally.userId) {
        executeHumanAction(ally, actionByUserMap[ally.userId] || 'attack', allies, enemies, logs);
      } else if (ally.hp > 0) {
        executeAiAlly(ally, allies, enemies, logs);
      }
    } else {
      const enemy = enemies.find((e) => e.id === unitId);
      if (enemy && enemy.hp > 0) executeEnemy(enemy, allies, logs);
    }
  }

  // 턴 종료 시 1턴 효과 감소
  for (const unit of [...allies, ...enemies]) {
    if (unit.stunTurns > 0) unit.stunTurns -= 1;
    if (unit.buffTurns > 0) {
      unit.buffTurns -= 1;
      if (unit.buffTurns === 0) {
        unit.dodgeBonusPct = 0;
        unit.critChanceBonus = 0;
        unit.critDmgBonus = 0;
        unit.damageBuffPct = 0;
      }
    }
    if (unit.reflectTurns > 0) {
      unit.reflectTurns -= 1;
      unit.reflectPct = 0;
    }
    if (unit.dmgReduceTurns > 0) {
      unit.dmgReduceTurns -= 1;
      unit.dmgReducePct = 0;
      unit.storeBlockedPct = 0;
    }
  }

  session.pendingActions = {};

  // 전멸 체크 (실유저 파티원 전원 쓰러짐 또는 전원 전멸)
  const humanAllies = allies.filter((a) => !a.isBot && a.userId);
  if (allies.every((a) => a.hp <= 0) || (humanAllies.length > 0 && humanAllies.every((a) => a.hp <= 0))) {
    for (const ha of humanAllies) {
      const p = getPlayer(ha.userId);
      if (!p) continue;
      const d = computeDerivedStats(p);
      p.hp = Math.max(1, Math.round(d.maxHp * 0.25));
      p.stm = Math.max(10, Math.round(d.maxStm * 0.5));
      setPlayer(p);
    }
    unregisterSession(session);
    return { status: 'defeat', logs };
  }

  // 구간 클리어 / 최종 승리
  if (enemies.every((e) => e.hp <= 0)) {
    if (session.mode === 'dungeon' && session.stageIndex + 1 < session.totalStages) {
      const dungeon = getDungeonById(session.dungeonId);
      session.stageIndex += 1;
      session.turn += 1;
      session.enemies = dungeon.stages[session.stageIndex].map((mId, idx) => monsterToCombatant(mId, idx));
      for (const a of allies) {
        if (a.hp > 0) a.stm = Math.min(a.maxStm, a.stm + 15);
      }
      logs.push(`--- ${session.stageIndex + 1}/${session.totalStages} 구간 돌입 (아군 기력 +15) ---`);
      return { status: 'continue', logs };
    }

    let totalExp = 0;
    let totalGold = 0;
    const dropIds = [];
    if (session.mode === 'dungeon') {
      const dungeon = getDungeonById(session.dungeonId);
      for (const wave of dungeon.stages) {
        for (const mId of wave) {
          const m = getMonsterById(mId);
          totalExp += m.expReward;
          totalGold += m.goldReward;
          for (const dr of m.drops) {
            if (Math.random() < dr.chance) dropIds.push(dr.itemId);
          }
        }
      }
      totalExp += dungeon.clearExpBonus;
      totalGold += dungeon.clearGoldBonus;
      if (dungeon.rewardItemIds.length > 0 && Math.random() < 0.7) {
        dropIds.push(dungeon.rewardItemIds[Math.floor(Math.random() * dungeon.rewardItemIds.length)]);
      }
    } else {
      for (const e of session.enemies) {
        const m = getMonsterById(e.monsterId);
        if (!m) continue;
        totalExp += m.expReward;
        totalGold += m.goldReward;
        for (const dr of m.drops) {
          if (Math.random() < dr.chance) dropIds.push(dr.itemId);
        }
      }
    }

    const rewardTargets = session.participantIds?.length ? session.participantIds : [session.ownerId];
    let ownerLevelsGained = 0;
    let unlockedHidden = false;
    let refundedStats = 0;

    for (const uid of rewardTargets) {
      const targetPlayer = getPlayer(uid);
      if (!targetPlayer) continue;
      const combatant = allies.find((a) => a.userId === uid);
      targetPlayer.gold += totalGold;
      targetPlayer.hp = Math.max(1, combatant?.hp ?? targetPlayer.hp);
      targetPlayer.stm = combatant?.stm ?? targetPlayer.stm;
      targetPlayer.inventory.push(...dropIds);
      targetPlayer.statsRecord.monstersDefeated += session.mode === 'dungeon' ? 3 : session.enemies.length;
      if (session.mode === 'dungeon') targetPlayer.statsRecord.dungeonsCleared += 1;

      const killedOrcBoss =
        session.mode === 'solo' && session.enemies.some((e) => e.monsterId === 'orc_chieftain');
      if (killedOrcBoss) targetPlayer.statsRecord.orcChieftainSolos += 1;

      // 전 서버 유일 히든 직업 [골렘] 해금 체크:
      // 기본 0차 직업 [모험가]로 [잊혀진 골렘] 처치 && 전 서버 미획득
      const killedForgottenGolem =
        session.mode === 'solo' && session.enemies.some((e) => e.monsterId === 'faded_ancient_golem');
      if (
        killedForgottenGolem &&
        targetPlayer.classId === STARTER_CLASS.id &&
        !getHiddenOwner('golem')
      ) {
        targetPlayer.statsRecord.fadedGolemDefeatedAsAdventurer = true;
        if (claimHiddenClass('golem', targetPlayer)) {
          refundedStats = convertPlayerToGolem(targetPlayer);
          unlockedHidden = true;
        }
      }

      const gained = grantExp(targetPlayer, totalExp);
      setPlayer(targetPlayer);
      if (uid === session.ownerId) ownerLevelsGained = gained;
    }

    unregisterSession(session);
    return {
      status: 'victory',
      logs,
      rewards: {
        exp: totalExp,
        gold: totalGold,
        dropNames: dropIds.map((id) => getEquipmentById(id)?.name || id),
        levelsGained: ownerLevelsGained,
        unlockedHidden,
        refundedStats,
        hiddenName: HIDDEN_CLASS.name,
        monsterId: session.enemies[0]?.monsterId,
        dungeonId: session.dungeonId,
        participantCount: rewardTargets.length,
      },
    };
  }

  // 라운드 진행 중 실유저 체력/기력 실시간 동기화
  session.turn += 1;
  for (const ha of humanAllies) {
    const p = getPlayer(ha.userId);
    if (!p) continue;
    p.hp = Math.max(0, ha.hp);
    p.stm = ha.stm;
    setPlayer(p);
  }
  return { status: 'continue', logs };
}

export function fleeSession(session) {
  const humanAllies = session.allies.filter((a) => !a.isBot && a.userId);
  for (const ha of humanAllies) {
    const p = getPlayer(ha.userId);
    if (!p) continue;
    p.hp = Math.max(1, ha.hp);
    p.stm = ha.stm;
    setPlayer(p);
  }
  unregisterSession(session);
  return { status: 'fled', logs: session.logs };
}

export function stepCombatTurn(player, session, action) {
  if (action === 'flee') return fleeSession(session);
  return resolveCombatRound(session, { [player.userId]: action });
}
