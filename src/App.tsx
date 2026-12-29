import { useEffect, useMemo, useState } from 'react';
import {
  Hash,
  Swords,
  Users,
  Shield,
  BookOpen,
  Code2,
  User,
  Menu,
  X,
} from 'lucide-react';
import {
  ADVANCEMENT_LEVELS,
  BASE_CLASSES,
  BOT_AVATAR_URL,
  DUNGEONS,
  HIDDEN_CLASS,
  MONSTERS,
  STAT_META,
  getAnyClassMeta,
  getConsumableById,
  getDefaultCustomAdvancements,
  getDungeonById,
  getEquipmentById,
  getMonsterById,
} from './data/gameData';
import {
  applyDamageToTarget,
  characterToCombatant,
  checkHiddenClassUnlock,
  computeDamage,
  computeDerivedStats,
  createInitialCharacter,
  createPartyBotCombatant,
  getAdvancementDisplayName,
  getExpToNext,
  grantExpAndLevelUp,
  monsterToCombatant,
  resolveTurnOrder,
} from './engine/formulas';
import { DiscordSimulator } from './components/DiscordSimulator';
import { CharacterPanel } from './components/CharacterPanel';
import { ClassTreePanel } from './components/ClassTreePanel';
import { MonsterBestiary } from './components/MonsterBestiary';
import { BotCodeExporter } from './components/BotCodeExporter';
import type {
  BaseClassId,
  CharacterState,
  ChatMessage,
  CombatState,
  Combatant,
  CustomAdvancements,
  EquipSlot,
  SkillDef,
  StatKey,
  WorkspaceChannel,
} from './types/rpg';

const STORAGE_CHAR_KEY = 'aether_rpg_char_v2';
const STORAGE_ADV_KEY = 'aether_rpg_adv_v1';

function nowTime(): string {
  const d = new Date();
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

function makeMsgId(): string {
  return `${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

const CHANNEL_META: Array<{
  id: WorkspaceChannel;
  label: string;
  desc: string;
  icon: typeof Hash;
  group: 'bot' | 'manage';
}> = [
  { id: 'play', label: '봇-플레이', desc: '슬래시 명령어 및 1:1 사냥 테스트', icon: Swords, group: 'bot' },
  { id: 'dungeon', label: '파티-던전', desc: 'AI 파티원 편성 및 다단계 보스 던전', icon: Users, group: 'bot' },
  { id: 'character', label: '캐릭터-장비', desc: '6종 스탯 분배 · 방어력 곡선 · 장비 · 상점', icon: User, group: 'manage' },
  { id: 'classes', label: '직업-전직', desc: '6직업 · 5/20/40 전직 트리 · 히든 직업', icon: Shield, group: 'manage' },
  { id: 'monsters', label: '몬스터-도감', desc: 'Lv.1~15 몬스터 7종 및 보스 오크 족장', icon: BookOpen, group: 'manage' },
  { id: 'code', label: '봇-소스-코드', desc: '실행 가능한 discord.js v14 코드 내보내기', icon: Code2, group: 'manage' },
];

function createWelcomeMessages(): ChatMessage[] {
  return [
    {
      id: 'welcome_play',
      sender: 'bot',
      authorName: '에테르 연대기',
      timestamp: nowTime(),
      channel: 'play',
      embed: {
        title: '에테르 연대기 RPG 봇 시뮬레이터 준비 완료',
        description:
          '6가지 기본 직업(전사 · 궁수 · 호위 · 마법사 · 도적 · 사제)과 6종 스탯(물리 공격 · 마법 공격 · 체력 · 방어력 · 민첩 · 기력), 초반 Lv.1~15 몬스터 7종이 구현되어 있습니다.\n\n전직 트리(Lv.5 / 20 / 40)는 확장 슬롯으로 열어두어 [직업-전직] 채널에서 자유롭게 수정할 수 있습니다.',
        color: '#5865f2',
        fields: [
          { name: '주요 명령어', value: '/시작 · /상태 · /사냥 슬라임\n/던전 · /전직 · /휴식 · /히든', inline: true },
          { name: '방어력 공식', value: 'DEF / (DEF + 100)\n점진적 감소형 피해감소', inline: true },
          { name: '민첩 효과', value: '선공 결정 · 치명타 확률\n치명타 피해 동시 증가', inline: true },
        ],
        footer: '상단 빠른 사냥 버튼을 누르거나 아래 입력창에 명령어를 입력해 보세요.',
      },
      buttons: [
        { id: 'wb_1', label: '슬라임 사냥', style: 'primary', action: 'hunt:slime' },
        { id: 'wb_2', label: '캐릭터 상태', style: 'secondary', action: 'cmd:/상태' },
        { id: 'wb_3', label: '스탯 · 장비 보기', style: 'secondary', action: 'nav:character' },
        { id: 'wb_4', label: '파티 던전 입장', style: 'success', action: 'nav:dungeon' },
      ],
    },
    {
      id: 'welcome_dungeon',
      sender: 'bot',
      authorName: '에테르 연대기',
      timestamp: nowTime(),
      channel: 'dungeon',
      embed: {
        title: '파티 던전 채널 안내',
        description:
          '최대 4인 파티(본인 + AI 동료 3명)를 편성해 슬라임 동굴(Lv.1~4), 고블린 안개숲(Lv.5~9), 오크 요새(Lv.10~15 · 보스 오크 족장)에 도전할 수 있습니다.',
        color: '#23a559',
        fields: [
          { name: '호위 AI', value: '방패 강타 · 철벽 방어로 도발 유지', inline: true },
          { name: '사제 AI', value: '체력이 낮은 아군 우선 치유', inline: true },
          { name: '딜러 AI', value: '기력 상황에 맞춰 광역 · 단일 스킬 사용', inline: true },
        ],
      },
    },
  ];
}

export default function App() {
  const [customAdvancements, setCustomAdvancements] = useState<CustomAdvancements>(() => {
    try {
      const saved = localStorage.getItem(STORAGE_ADV_KEY);
      if (saved) return JSON.parse(saved) as CustomAdvancements;
    } catch {
      // ignore storage errors
    }
    return getDefaultCustomAdvancements();
  });

  const [character, setCharacter] = useState<CharacterState>(() => {
    try {
      const saved = localStorage.getItem(STORAGE_CHAR_KEY);
      if (saved) return JSON.parse(saved) as CharacterState;
    } catch {
      // ignore storage errors
    }
    return createInitialCharacter('warrior', '모험가');
  });

  const [activeChannel, setActiveChannel] = useState<WorkspaceChannel>('play');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>(() => createWelcomeMessages());
  const [combat, setCombat] = useState<CombatState | null>(null);
  const [partyMates, setPartyMates] = useState<BaseClassId[]>(['guardian', 'priest', 'mage']);

  const derived = useMemo(
    () => computeDerivedStats(character, customAdvancements),
    [character, customAdvancements],
  );
  const advDisplayName = getAdvancementDisplayName(character, customAdvancements);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_CHAR_KEY, JSON.stringify(character));
    } catch {
      // ignore storage errors
    }
  }, [character]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_ADV_KEY, JSON.stringify(customAdvancements));
    } catch {
      // ignore storage errors
    }
  }, [customAdvancements]);

  const appendMessage = (msg: Omit<ChatMessage, 'id' | 'timestamp'>) => {
    setMessages((prev) => [
      ...prev.slice(-80),
      { ...msg, id: makeMsgId(), timestamp: nowTime() },
    ]);
  };

  const handleTogglePartyMate = (classId: BaseClassId) => {
    setPartyMates((prev) => {
      if (prev.includes(classId)) return prev.filter((c) => c !== classId);
      if (prev.length >= 3) return prev;
      return [...prev, classId];
    });
  };

  const executeHeroRest = (silent = false) => {
    const d = computeDerivedStats(character, customAdvancements);
    setCharacter((prev) => ({
      ...prev,
      currentHp: d.maxHp,
      currentStm: d.maxStm,
    }));
    if (!silent) {
      appendMessage({
        sender: 'bot',
        authorName: '에테르 연대기',
        channel: activeChannel === 'dungeon' ? 'dungeon' : 'play',
        embed: {
          title: '여관 휴식 완료',
          description: `체력과 기력을 모두 회복했습니다.\n체력: ${d.maxHp} / ${d.maxHp} · 기력: ${d.maxStm} / ${d.maxStm}`,
          color: '#23a559',
        },
      });
    }
  };

  const startHunt = (monsterId: string) => {
    const monster = getMonsterById(monsterId);
    if (!monster) return;
    setActiveChannel('play');

    // Ensure alive hero
    const preparedHero = characterToCombatant(
      { ...character, currentHp: Math.max(1, character.currentHp) },
      customAdvancements,
    );
    const enemy = monsterToCombatant(monster.id, 0);
    const turnOrder = resolveTurnOrder([preparedHero], [enemy]);

    setCombat({
      mode: 'solo',
      stageIndex: 0,
      totalStages: 1,
      turn: 1,
      allies: [preparedHero],
      enemies: [enemy],
      turnOrder,
      activeLog: [
        `${monster.name} (${monster.levelRange})이(가) 나타났습니다!`,
        `민첩 판정 결과 선공: ${
          turnOrder[0] === preparedHero.id ? preparedHero.name : monster.name
        }`,
      ],
      status: 'active',
    });
  };

  const startDungeon = (dungeonId: string) => {
    const dungeon = getDungeonById(dungeonId);
    if (!dungeon) return;
    setActiveChannel('dungeon');

    const hero = characterToCombatant(
      { ...character, currentHp: Math.max(1, character.currentHp) },
      customAdvancements,
    );
    const mates = partyMates.map((cId) => createPartyBotCombatant(cId, character.level));
    const allies = [hero, ...mates];
    const firstWave = dungeon.stages[0].map((mId, idx) => monsterToCombatant(mId, idx));
    const turnOrder = resolveTurnOrder(allies, firstWave);

    setCombat({
      mode: 'dungeon',
      dungeonId: dungeon.id,
      stageIndex: 0,
      totalStages: dungeon.stages.length,
      turn: 1,
      allies,
      enemies: firstWave,
      turnOrder,
      activeLog: [
        `[${dungeon.name}] 1/${dungeon.stages.length} 구간 입장! 파티 인원: ${allies.length}명`,
        `등장 몬스터: ${firstWave.map((e) => e.name).join(', ')}`,
      ],
      status: 'active',
    });
  };

  const applySkill = (
    actor: Combatant,
    skill: SkillDef,
    allies: Combatant[],
    enemies: Combatant[],
    logs: string[],
  ) => {
    actor.stm = Math.max(0, actor.stm - skill.stmCost);
    if (skill.cooldown > 0) actor.cooldowns[skill.id] = skill.cooldown;

    const getPower = () => {
      if (skill.scalingStat === 'magAtk') return actor.magPower;
      if (skill.scalingStat === 'def') return Math.max(actor.physPower * 0.7, actor.def * 2.2);
      if (skill.scalingStat === 'agi') return Math.max(actor.physPower, actor.agi * 2.8);
      if (skill.scalingStat === 'vit') return actor.maxHp;
      return actor.physPower;
    };

    if (skill.damageType === 'heal') {
      const targets =
        skill.targetType === 'all_allies'
          ? allies.filter((a) => a.hp > 0)
          : [
              allies
                .filter((a) => a.hp > 0)
                .sort((a, b) => a.hp / a.maxHp - b.hp / b.maxHp)[0],
            ].filter(Boolean);
      for (const t of targets) {
        const healAmt = Math.round(actor.magPower * skill.multiplier);
        t.hp = Math.min(t.maxHp, t.hp + healAmt);
        logs.push(`${actor.name} · [${skill.name}] → ${t.name} 체력 +${healAmt}`);
      }
      return;
    }

    if (skill.damageType === 'shield') {
      const targets =
        skill.targetType === 'all_allies' ? allies.filter((a) => a.hp > 0) : [actor];
      for (const t of targets) {
        const shieldAmt = Math.round(actor.maxHp * skill.multiplier);
        t.shield += shieldAmt;
        if (skill.defenseBuffPct) {
          t.defBuffPct = Math.max(t.defBuffPct, skill.defenseBuffPct);
          t.defBuffTurns = 2;
        }
        if (skill.tauntTurns) {
          t.tauntTurns = skill.tauntTurns;
        }
        logs.push(
          `${actor.name} · [${skill.name}] → ${t.name} 보호막 +${shieldAmt}${
            skill.tauntTurns ? ' (도발)' : ''
          }`,
        );
      }
      return;
    }

    const targets =
      skill.targetType === 'all_enemies'
        ? enemies.filter((e) => e.hp > 0)
        : [enemies.find((e) => e.hp > 0)].filter((e): e is Combatant => Boolean(e));

    for (const target of targets) {
      const dmgRes = computeDamage({
        rawPower: getPower(),
        targetDef: target.def,
        targetDefBuffPct: target.defBuffTurns > 0 ? target.defBuffPct : 0,
        ignoreDefPct: skill.ignoreDefPct ?? 0,
        critChance: actor.critChance,
        critDamage: actor.critDamage,
        extraCritChance: skill.critBonus ?? 0,
        multiplier: skill.multiplier,
      });
      applyDamageToTarget(target, dmgRes.damage);
      if (skill.tauntTurns) {
        actor.tauntTurns = skill.tauntTurns;
      }
      logs.push(
        `${actor.name} · [${skill.name}] → ${target.name} ${dmgRes.damage}${
          dmgRes.isCrit ? ' 치명타!' : ''
        } (감소 ${dmgRes.reductionPct}%)`,
      );
    }
  };

  const finishCombatVictory = (finalState: CombatState, logs: string[]) => {
    const channel: 'play' | 'dungeon' = finalState.mode === 'dungeon' ? 'dungeon' : 'play';
    const hero = finalState.allies.find((a) => a.isHero)!;
    const isDungeon = finalState.mode === 'dungeon';
    const dungeon = finalState.dungeonId ? getDungeonById(finalState.dungeonId) : undefined;

    let totalExp = 0;
    let totalGold = 0;
    const drops: string[] = [];

    if (isDungeon && dungeon) {
      for (const wave of dungeon.stages) {
        for (const mId of wave) {
          const m = getMonsterById(mId);
          if (!m) continue;
          totalExp += m.expReward;
          totalGold += m.goldReward;
          for (const d of m.drops) {
            if (Math.random() < d.chance) drops.push(d.itemId);
          }
        }
      }
      totalExp += dungeon.clearExpBonus;
      totalGold += dungeon.clearGoldBonus;
      if (dungeon.rewardItemIds.length > 0 && Math.random() < 0.7) {
        drops.push(
          dungeon.rewardItemIds[Math.floor(Math.random() * dungeon.rewardItemIds.length)],
        );
      }
    } else {
      for (const e of finalState.enemies) {
        const m = e.monsterId ? getMonsterById(e.monsterId) : undefined;
        if (!m) continue;
        totalExp += m.expReward;
        totalGold += m.goldReward;
        for (const d of m.drops) {
          if (Math.random() < d.chance) drops.push(d.itemId);
        }
      }
    }

    const soloOrcBoss =
      !isDungeon && finalState.enemies.some((e) => e.monsterId === 'orc_chieftain');
    const lowHpWin = hero.hp / hero.maxHp <= 0.2;

    let updated: CharacterState = {
      ...character,
      gold: character.gold + totalGold,
      currentHp: Math.max(1, hero.hp),
      currentStm: hero.stm,
      inventory: [...character.inventory, ...drops],
      statsRecord: {
        ...character.statsRecord,
        monstersDefeated: character.statsRecord.monstersDefeated + (isDungeon ? 3 : finalState.enemies.length),
        dungeonsCleared: character.statsRecord.dungeonsCleared + (isDungeon ? 1 : 0),
        orcChieftainSolos: character.statsRecord.orcChieftainSolos + (soloOrcBoss ? 1 : 0),
        winStreak: character.statsRecord.winStreak + 1,
        lowHpVictory: character.statsRecord.lowHpVictory || lowHpWin,
      },
    };

    const leveled = grantExpAndLevelUp(updated, totalExp, customAdvancements);
    updated = leveled.char;

    let unlockedHidden = false;
    if (checkHiddenClassUnlock(updated)) {
      updated.hiddenClassUnlocked = true;
      unlockedHidden = true;
    }

    setCharacter(updated);
    setCombat(null);

    const dropNames = drops
      .map((id) => getEquipmentById(id)?.name ?? id)
      .join(', ');

    appendMessage({
      sender: 'bot',
      authorName: '에테르 연대기',
      channel,
      embed: {
        title: isDungeon
          ? `${dungeon?.name ?? '파티 던전'} 클리어!`
          : `${finalState.enemies[0]?.name ?? '몬스터'} 처치 성공`,
        description: logs.slice(-5).join('\n'),
        color: '#23a559',
        fields: [
          { name: '획득 경험치', value: `+${totalExp} EXP`, inline: true },
          { name: '획득 골드', value: `+${totalGold} G`, inline: true },
          {
            name: '현재 레벨',
            value: `Lv.${updated.level}${leveled.leveledUp ? ` (+${leveled.levelsGained} 레벨 업!)` : ''}`,
            inline: true,
          },
          ...(dropNames
            ? [{ name: '전리품 드롭', value: dropNames, inline: false }]
            : []),
          ...(unlockedHidden
            ? [
                {
                  name: '히든 직업 해금!',
                  value: `[${HIDDEN_CLASS.name}]의 자격 조건을 달성했습니다. [직업-전직] 탭에서 확인할 수 있습니다.`,
                  inline: false,
                },
              ]
            : []),
        ],
        footer: leveled.leveledUp
          ? '레벨 업으로 스탯 포인트가 지급되고 체력/기력이 모두 회복되었습니다.'
          : `남은 체력 ${updated.currentHp} · 기력 ${updated.currentStm}`,
      },
      buttons: [
        {
          id: 'win_again',
          label: isDungeon ? '다시 입장' : '재도전',
          style: 'primary',
          action: isDungeon
            ? `dungeon:${finalState.dungeonId}`
            : `hunt:${finalState.enemies[0]?.monsterId ?? 'slime'}`,
        },
        { id: 'win_rest', label: '휴식', style: 'secondary', action: 'cmd:/휴식' },
        { id: 'win_char', label: '스탯 · 장비', style: 'secondary', action: 'nav:character' },
      ],
    });
  };

  const handleCombatAction = (action: string) => {
    if (!combat || combat.status !== 'active') return;
    const channel: 'play' | 'dungeon' = combat.mode === 'dungeon' ? 'dungeon' : 'play';

    if (action === 'flee') {
      const hero = combat.allies.find((a) => a.isHero);
      if (hero) {
        setCharacter((prev) => ({
          ...prev,
          currentHp: Math.max(1, hero.hp),
          currentStm: hero.stm,
        }));
      }
      setCombat(null);
      appendMessage({
        sender: 'bot',
        authorName: '에테르 연대기',
        channel,
        embed: {
          title: '전투 이탈',
          description: '안전한 곳으로 도망쳤습니다.',
          color: '#949ba4',
        },
      });
      return;
    }

    // Clone combat state cleanly
    const allies: Combatant[] = combat.allies.map((a) => ({
      ...a,
      cooldowns: { ...a.cooldowns },
    }));
    const enemies: Combatant[] = combat.enemies.map((e) => ({
      ...e,
      cooldowns: { ...e.cooldowns },
    }));
    const logs = [...combat.activeLog];
    const hero = allies.find((a) => a.isHero)!;

    // Tick cooldowns & buffs on start of turn
    for (const unit of [...allies, ...enemies]) {
      for (const key of Object.keys(unit.cooldowns)) {
        if (unit.cooldowns[key] > 0) unit.cooldowns[key] -= 1;
      }
      if (unit.tauntTurns > 0) unit.tauntTurns -= 1;
      if (unit.defBuffTurns > 0) {
        unit.defBuffTurns -= 1;
        if (unit.defBuffTurns === 0) unit.defBuffPct = 0;
      }
    }

    let heroActed = false;
    let usedConsumableId: string | null = null;

    const performHeroAction = () => {
      if (heroActed || hero.hp <= 0) return;
      heroActed = true;

      if (action === 'attack') {
        const target = enemies.find((e) => e.hp > 0);
        if (!target) return;
        hero.stm = Math.min(hero.maxStm, hero.stm + 6);
        const isMagPrimary = hero.magPower > hero.physPower;
        const dmgRes = computeDamage({
          rawPower: isMagPrimary ? hero.magPower : hero.physPower,
          targetDef: target.def,
          critChance: hero.critChance,
          critDamage: hero.critDamage,
        });
        applyDamageToTarget(target, dmgRes.damage);
        logs.push(
          `${hero.name} 기본 공격 → ${target.name} ${dmgRes.damage}${
            dmgRes.isCrit ? ' 치명타!' : ''
          } (기력 +6)`,
        );
      } else if (action.startsWith('skill:')) {
        const skillId = action.replace('skill:', '');
        const skill = hero.skills?.find((s) => s.id === skillId);
        if (skill && hero.stm >= skill.stmCost) {
          applySkill(hero, skill, allies, enemies, logs);
        }
      } else if (action.startsWith('item:')) {
        const itemId = action.replace('item:', '');
        const item = getConsumableById(itemId);
        if (item && (character.consumables[itemId] ?? 0) > 0) {
          usedConsumableId = itemId;
          if (item.restoreHp) {
            hero.hp = Math.min(hero.maxHp, hero.hp + item.restoreHp);
          }
          if (item.restoreStm) {
            hero.stm = Math.min(hero.maxStm, hero.stm + item.restoreStm);
          }
          logs.push(`${hero.name} · ${item.name} 사용!`);
        }
      }
    };

    const performAllyBotTurn = (bot: Combatant) => {
      if (bot.hp <= 0) return;
      const skills = bot.skills ?? [];
      const lowestAllyRatio = allies
        .filter((a) => a.hp > 0)
        .reduce((min, a) => Math.min(min, a.hp / a.maxHp), 1);

      // Priest heals when any ally < 72%
      if (bot.classId === 'priest' && lowestAllyRatio < 0.72) {
        const healSkill = skills.find(
          (s) => s.damageType === 'heal' && bot.stm >= s.stmCost && (bot.cooldowns[s.id] ?? 0) === 0,
        );
        if (healSkill) {
          applySkill(bot, healSkill, allies, enemies, logs);
          return;
        }
      }

      // Guardian taunts / shields
      if (bot.classId === 'guardian' && bot.tauntTurns === 0) {
        const tankSkill = skills.find(
          (s) => (s.tauntTurns || s.damageType === 'shield') && bot.stm >= s.stmCost && (bot.cooldowns[s.id] ?? 0) === 0,
        );
        if (tankSkill) {
          applySkill(bot, tankSkill, allies, enemies, logs);
          return;
        }
      }

      // Offensive skill if enough stamina
      const readyAttackSkill = skills.find(
        (s) =>
          (s.damageType === 'physical' || s.damageType === 'magical') &&
          bot.stm >= s.stmCost &&
          (bot.cooldowns[s.id] ?? 0) === 0,
      );
      if (readyAttackSkill && Math.random() < 0.65) {
        applySkill(bot, readyAttackSkill, allies, enemies, logs);
        return;
      }

      // Basic attack
      const target = enemies.find((e) => e.hp > 0);
      if (!target) return;
      bot.stm = Math.min(bot.maxStm, bot.stm + 6);
      const isMag = bot.magPower > bot.physPower;
      const dmgRes = computeDamage({
        rawPower: isMag ? bot.magPower : bot.physPower,
        targetDef: target.def,
        critChance: bot.critChance,
        critDamage: bot.critDamage,
      });
      applyDamageToTarget(target, dmgRes.damage);
      logs.push(
        `${bot.name} 기본 공격 → ${target.name} ${dmgRes.damage}${
          dmgRes.isCrit ? ' 치명타!' : ''
        }`,
      );
    };

    const performEnemyTurn = (enemy: Combatant) => {
      if (enemy.hp <= 0) return;
      const aliveAllies = allies.filter((a) => a.hp > 0);
      if (aliveAllies.length === 0) return;
      const mDef = enemy.monsterId ? getMonsterById(enemy.monsterId) : undefined;
      const chosenSkill = mDef?.skills.find((s) => Math.random() < s.chance);

      if (chosenSkill?.aoe) {
        for (const t of aliveAllies) {
          const dmgRes = computeDamage({
            rawPower: chosenSkill.damageType === 'magical' ? enemy.magPower : enemy.physPower,
            targetDef: t.def,
            targetDefBuffPct: t.defBuffTurns > 0 ? t.defBuffPct : 0,
            critChance: enemy.critChance,
            critDamage: enemy.critDamage,
            multiplier: chosenSkill.multiplier,
          });
          applyDamageToTarget(t, dmgRes.damage);
          logs.push(
            `${enemy.name} · [${chosenSkill.name}] → ${t.name} ${dmgRes.damage} (감소 ${dmgRes.reductionPct}%)`,
          );
        }
        return;
      }

      // Respect Guardian taunt
      const taunting = aliveAllies.find((a) => a.tauntTurns > 0);
      const target =
        taunting ?? aliveAllies[Math.floor(Math.random() * aliveAllies.length)];
      const dmgType = chosenSkill?.damageType ?? 'physical';
      const dmgRes = computeDamage({
        rawPower: dmgType === 'magical' ? enemy.magPower : enemy.physPower,
        targetDef: target.def,
        targetDefBuffPct: target.defBuffTurns > 0 ? target.defBuffPct : 0,
        critChance: enemy.critChance,
        critDamage: enemy.critDamage,
        multiplier: chosenSkill?.multiplier ?? 1,
      });
      applyDamageToTarget(target, dmgRes.damage);
      logs.push(
        `${enemy.name} ${chosenSkill ? `[${chosenSkill.name}]` : '공격'} → ${target.name} ${dmgRes.damage}${
          dmgRes.isCrit ? ' 치명타!' : ''
        } (감소 ${dmgRes.reductionPct}%)`,
      );
    };

    // Execute full round ordered by Agility (turnOrder)
    const order = resolveTurnOrder(allies, enemies);
    for (const unitId of order) {
      if (allies.every((a) => a.hp <= 0) || enemies.every((e) => e.hp <= 0)) break;
      const ally = allies.find((a) => a.id === unitId);
      if (ally) {
        if (ally.isHero) performHeroAction();
        else performAllyBotTurn(ally);
      } else {
        const enemy = enemies.find((e) => e.id === unitId);
        if (enemy) performEnemyTurn(enemy);
      }
    }

    if (usedConsumableId) {
      const cid = usedConsumableId;
      setCharacter((prev) => ({
        ...prev,
        consumables: {
          ...prev.consumables,
          [cid]: Math.max(0, (prev.consumables[cid] ?? 0) - 1),
        },
      }));
    }

    // Check defeat
    if (allies.every((a) => a.hp <= 0) || hero.hp <= 0) {
      setCharacter((prev) => ({
        ...prev,
        currentHp: Math.max(1, Math.round(derived.maxHp * 0.25)),
        currentStm: Math.max(10, Math.round(derived.maxStm * 0.5)),
        statsRecord: { ...prev.statsRecord, winStreak: 0 },
      }));
      setCombat(null);
      appendMessage({
        sender: 'bot',
        authorName: '에테르 연대기',
        channel,
        embed: {
          title: '전투 패배',
          description: `${logs.slice(-4).join('\n')}\n\n마을로 귀환하여 체력 일부가 회복되었습니다.`,
          color: '#da373c',
        },
        buttons: [
          { id: 'def_rest', label: '여관 휴식', style: 'success', action: 'cmd:/휴식' },
          { id: 'def_char', label: '장비 · 스탯 보강', style: 'primary', action: 'nav:character' },
        ],
      });
      return;
    }

    // Check wave clear
    if (enemies.every((e) => e.hp <= 0)) {
      if (combat.mode === 'dungeon' && combat.stageIndex + 1 < combat.totalStages) {
        const dungeon = getDungeonById(combat.dungeonId ?? '')!;
        const nextIdx = combat.stageIndex + 1;
        const nextEnemies = dungeon.stages[nextIdx].map((mId, i) => monsterToCombatant(mId, i));
        for (const a of allies) {
          if (a.hp > 0) a.stm = Math.min(a.maxStm, a.stm + 15);
        }
        logs.push(`--- ${nextIdx + 1}/${combat.totalStages} 구간 돌입 (아군 기력 +15) ---`);
        setCombat({
          ...combat,
          stageIndex: nextIdx,
          turn: combat.turn + 1,
          allies,
          enemies: nextEnemies,
          turnOrder: resolveTurnOrder(allies, nextEnemies),
          activeLog: logs,
        });
        return;
      }

      finishCombatVictory(
        { ...combat, allies, enemies, activeLog: logs, status: 'victory' },
        logs,
      );
      return;
    }

    // Persist hero HP/STM smoothly during combat
    setCombat({
      ...combat,
      turn: combat.turn + 1,
      allies,
      enemies,
      turnOrder: resolveTurnOrder(allies, enemies),
      activeLog: logs,
    });
  };

  const handleSendCommand = (commandText: string) => {
    const channel: 'play' | 'dungeon' = activeChannel === 'dungeon' ? 'dungeon' : 'play';
    appendMessage({
      sender: 'user',
      authorName: character.name,
      channel,
      text: commandText,
    });

    const trimmed = commandText.trim();
    const parts = trimmed.split(/\s+/);
    const cmd = parts[0];
    const arg = parts.slice(1).join(' ');

    if (cmd === '/도움말' || cmd === '/시작') {
      appendMessage({
        sender: 'bot',
        authorName: '에테르 연대기',
        channel,
        slashCommand: cmd,
        embed: {
          title: '에테르 연대기 명령어 안내',
          description:
            '아래 슬래시 명령어로 디스코드 RPG 봇의 모든 시스템을 바로 테스트할 수 있습니다.',
          color: '#5865f2',
          fields: [
            { name: '/상태', value: '캐릭터 스탯 · 장비 · 피해감소 확인', inline: true },
            { name: '/사냥 <몬스터>', value: '슬라임 · 고블린 · 박쥐 떼 · 늑대 · 코볼트 · 오크 · 오크 족장', inline: true },
            { name: '/던전', value: '파티 던전 목록 이동', inline: true },
            { name: '/전직', value: '5 / 20 / 40레벨 전직 슬롯 확인', inline: true },
            { name: '/휴식', value: '체력 · 기력 완전 회복', inline: true },
            { name: '/히든', value: '히든 직업 해금 조건 확인', inline: true },
          ],
        },
        buttons: [
          { id: 'h_stat', label: '상태 보기', style: 'secondary', action: 'cmd:/상태' },
          { id: 'h_cls', label: '직업 · 전직 트리', style: 'primary', action: 'nav:classes' },
        ],
      });
      return;
    }

    if (cmd === '/상태') {
      appendMessage({
        sender: 'bot',
        authorName: '에테르 연대기',
        channel,
        slashCommand: '/상태',
        embed: {
          title: `${character.name} · Lv.${character.level} ${advDisplayName}`,
          color: getAnyClassMeta(character.classId).accentColor,
          fields: [
            { name: '체력 / 기력', value: `${character.currentHp}/${derived.maxHp} · ${character.currentStm}/${derived.maxStm}`, inline: true },
            { name: '물리 / 마법 공격력', value: `${derived.physPower} / ${derived.magPower}`, inline: true },
            { name: '방어력 (피해감소)', value: `${derived.defense} (${derived.damageReductionPct}%)`, inline: true },
            { name: '선공 / 치명타', value: `${derived.initiative} / ${derived.critChance}% (${derived.critDamage}%)`, inline: true },
            { name: '골드 / EXP', value: `${character.gold} G · ${character.exp}/${character.expToNext}`, inline: true },
            { name: '잔여 스탯', value: `${character.statPoints} pt`, inline: true },
          ],
        },
        buttons: [
          { id: 'st_char', label: '스탯 분배하기', style: 'primary', action: 'nav:character' },
          { id: 'st_rest', label: '휴식', style: 'success', action: 'cmd:/휴식' },
        ],
      });
      return;
    }

    if (cmd === '/휴식') {
      executeHeroRest(false);
      return;
    }

    if (cmd === '/사냥') {
      const target = MONSTERS.find(
        (m) => m.name === arg || m.id === arg || m.name.replace(/\s+/g, '') === arg.replace(/\s+/g, ''),
      );
      if (!target) {
        appendMessage({
          sender: 'bot',
          authorName: '에테르 연대기',
          channel,
          slashCommand: '/사냥',
          embed: {
            title: '사냥 대상 몬스터 선택',
            description: '사용법: /사냥 슬라임\n가능 목록: 슬라임, 고블린, 박쥐 떼, 늑대, 코볼트, 오크, 오크 족장',
            color: '#f0b232',
          },
          buttons: MONSTERS.slice(0, 5).map((m) => ({
            id: `pick_${m.id}`,
            label: m.name,
            style: 'secondary',
            action: `hunt:${m.id}`,
          })),
        });
        return;
      }
      startHunt(target.id);
      return;
    }

    if (cmd === '/던전') {
      setActiveChannel('dungeon');
      return;
    }

    if (cmd === '/전직') {
      appendMessage({
        sender: 'bot',
        authorName: '에테르 연대기',
        channel,
        slashCommand: '/전직',
        embed: {
          title: '전직 시스템 안내',
          description: `현재 레벨: Lv.${character.level} · 직업: ${advDisplayName}\n1차 전직: Lv.${ADVANCEMENT_LEVELS.tier1} · 2차 전직: Lv.${ADVANCEMENT_LEVELS.tier2} · 3차 전직: Lv.${ADVANCEMENT_LEVELS.tier3}`,
          color: '#5865f2',
          footer: '전직 트리는 추후 자유롭게 확장/편집할 수 있습니다.',
        },
        buttons: [{ id: 'go_adv', label: '직업 · 전직 트리 열기', style: 'primary', action: 'nav:classes' }],
      });
      return;
    }

    if (cmd === '/히든') {
      appendMessage({
        sender: 'bot',
        authorName: '에테르 연대기',
        channel,
        slashCommand: '/히든',
        embed: {
          title: character.hiddenClassUnlocked
            ? `히든 직업 [${HIDDEN_CLASS.name}] 해금됨`
            : '히든 직업 · 잠금 상태',
          description: character.hiddenClassUnlocked
            ? HIDDEN_CLASS.description
            : `${HIDDEN_CLASS.unlockHint}\n조건: ${HIDDEN_CLASS.unlockConditionLabel}`,
          color: '#c084fc',
        },
        buttons: [{ id: 'go_hid', label: '직업 · 전직 탭 확인', style: 'primary', action: 'nav:classes' }],
      });
      return;
    }

    appendMessage({
      sender: 'bot',
      authorName: '에테르 연대기',
      channel,
      text: `알 수 없는 명령어입니다: ${trimmed}  —  /도움말 을 입력해 사용 가능한 명령어를 확인하세요.`,
    });
  };

  // Character management handlers
  const handleAllocateStat = (key: StatKey, amount = 1) => {
    setCharacter((prev) => {
      if (prev.statPoints < amount) return prev;
      const next: CharacterState = {
        ...prev,
        statPoints: prev.statPoints - amount,
        baseStats: { ...prev.baseStats, [key]: prev.baseStats[key] + amount },
      };
      const d = computeDerivedStats(next, customAdvancements);
      if (key === 'vit') next.currentHp = Math.min(d.maxHp, next.currentHp + amount * 14);
      if (key === 'stm') next.currentStm = Math.min(d.maxStm, next.currentStm + amount * 6);
      return next;
    });
  };

  const handleEquipItem = (itemId: string) => {
    const item = getEquipmentById(itemId);
    if (!item) return;
    setCharacter((prev) => {
      const idx = prev.inventory.indexOf(itemId);
      if (idx === -1) return prev;
      const nextInv = [...prev.inventory];
      nextInv.splice(idx, 1);
      const prevEquipped = prev.equipped[item.slot];
      if (prevEquipped) nextInv.push(prevEquipped);
      return {
        ...prev,
        equipped: { ...prev.equipped, [item.slot]: itemId },
        inventory: nextInv,
      };
    });
  };

  const handleUnequipSlot = (slot: EquipSlot) => {
    setCharacter((prev) => {
      const current = prev.equipped[slot];
      if (!current) return prev;
      const nextEquipped = { ...prev.equipped };
      delete nextEquipped[slot];
      return {
        ...prev,
        equipped: nextEquipped,
        inventory: [...prev.inventory, current],
      };
    });
  };

  const handleBuyEquipment = (itemId: string) => {
    const item = getEquipmentById(itemId);
    if (!item) return;
    setCharacter((prev) => {
      if (prev.gold < item.price) return prev;
      return {
        ...prev,
        gold: prev.gold - item.price,
        inventory: [...prev.inventory, itemId],
      };
    });
  };

  const handleBuyConsumable = (itemId: string) => {
    const item = getConsumableById(itemId);
    if (!item) return;
    setCharacter((prev) => {
      if (prev.gold < item.price) return prev;
      return {
        ...prev,
        gold: prev.gold - item.price,
        consumables: {
          ...prev.consumables,
          [itemId]: (prev.consumables[itemId] ?? 0) + 1,
        },
      };
    });
  };

  const handleUseConsumable = (itemId: string) => {
    const item = getConsumableById(itemId);
    if (!item) return;
    setCharacter((prev) => {
      if ((prev.consumables[itemId] ?? 0) <= 0) return prev;
      const d = computeDerivedStats(prev, customAdvancements);
      return {
        ...prev,
        currentHp: item.restoreHp ? Math.min(d.maxHp, prev.currentHp + item.restoreHp) : prev.currentHp,
        currentStm: item.restoreStm ? Math.min(d.maxStm, prev.currentStm + item.restoreStm) : prev.currentStm,
        consumables: {
          ...prev.consumables,
          [itemId]: prev.consumables[itemId] - 1,
        },
      };
    });
  };

  const handleSwitchClass = (classId: BaseClassId | 'astral_wanderer') => {
    setCharacter((prev) => {
      const meta = getAnyClassMeta(classId);
      const next: CharacterState = {
        ...prev,
        classId,
        baseStats: { ...meta.baseStats },
        statPoints: Math.max(prev.statPoints, (prev.level - 1) * 3 + 3),
        advancementTier1: undefined,
        advancementTier2: undefined,
        advancementTier3: undefined,
      };
      if (classId !== 'astral_wanderer') {
        const cls = BASE_CLASSES.find((c) => c.id === classId)!;
        next.equipped = {
          weapon: cls.starterEquipmentIds.weapon,
          armor: cls.starterEquipmentIds.armor,
          offhand: cls.starterEquipmentIds.offhand,
          accessory: prev.equipped.accessory,
        };
      }
      const d = computeDerivedStats(next, customAdvancements);
      next.currentHp = d.maxHp;
      next.currentStm = d.maxStm;
      return next;
    });
  };

  const handleSelectAdvancement = (tier: 1 | 2 | 3, nodeId: string) => {
    setCharacter((prev) => {
      const next = {
        ...prev,
        ...(tier === 1 ? { advancementTier1: nodeId } : {}),
        ...(tier === 2 ? { advancementTier2: nodeId } : {}),
        ...(tier === 3 ? { advancementTier3: nodeId } : {}),
      };
      const d = computeDerivedStats(next, customAdvancements);
      next.currentHp = d.maxHp;
      next.currentStm = d.maxStm;
      return next;
    });
  };

  const handleRenameAdvancement = (
    classId: BaseClassId,
    tier: 1 | 2 | 3,
    nodeId: string,
    newName: string,
    newSummary: string,
  ) => {
    const key = tier === 1 ? 'tier1' : tier === 2 ? 'tier2' : 'tier3';
    setCustomAdvancements((prev) => ({
      ...prev,
      [classId]: {
        ...prev[classId],
        [key]: prev[classId][key].map((node) =>
          node.id === nodeId
            ? { ...node, name: newName, summary: newSummary, isPlaceholder: false }
            : node,
        ),
      },
    }));
  };

  const handleGrantTestExp = (targetLevel = 5) => {
    setCharacter((prev) => {
      if (prev.level >= targetLevel) return prev;
      const gainedLevels = targetLevel - prev.level;
      const next: CharacterState = {
        ...prev,
        level: targetLevel,
        exp: 0,
        expToNext: getExpToNext(targetLevel),
        statPoints: prev.statPoints + gainedLevels * 3,
      };
      const d = computeDerivedStats(next, customAdvancements);
      next.currentHp = d.maxHp;
      next.currentStm = d.maxStm;
      return next;
    });
  };

  const handleResetCharacter = () => {
    setCombat(null);
    setCharacter(createInitialCharacter('warrior', '모험가', customAdvancements));
    setMessages(createWelcomeMessages());
  };

  const activeMeta = CHANNEL_META.find((c) => c.id === activeChannel) ?? CHANNEL_META[0];
  const ActiveIcon = activeMeta.icon;

  return (
    <div className="h-screen w-screen overflow-hidden flex bg-[#1e1f22] text-[#dbdee1]">
      {/* Mobile Sidebar Backdrop */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 bg-black/60 z-30 md:hidden"
          onClick={() => setMobileMenuOpen(false)}
        />
      )}

      {/* Discord Channel Sidebar */}
      <aside
        className={`fixed md:static inset-y-0 left-0 z-40 w-64 bg-[#2b2d31] border-r border-[#1e1f22] flex flex-col shrink-0 transition-transform md:translate-x-0 ${
          mobileMenuOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        {/* Guild Header */}
        <div className="h-12 px-4 border-b border-[#1e1f22] flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <img
              src={BOT_AVATAR_URL}
              alt="에테르 연대기"
              referrerPolicy="no-referrer"
              className="w-6 h-6 rounded object-cover shrink-0"
            />
            <span className="text-sm font-semibold text-[#f2f3f5] truncate">
              에테르 연대기
            </span>
          </div>
          <button
            type="button"
            onClick={() => setMobileMenuOpen(false)}
            className="md:hidden p-1 text-[#949ba4] hover:text-[#f2f3f5]"
            aria-label="메뉴 닫기"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Channel Groups */}
        <nav className="flex-1 overflow-y-auto px-2 py-3 space-y-4">
          <div>
            <div className="px-2 mb-1 text-[11px] font-semibold text-[#949ba4]">
              봇 시뮬레이터
            </div>
            <div className="space-y-0.5">
              {CHANNEL_META.filter((c) => c.group === 'bot').map((ch) => {
                const Icon = ch.icon;
                const active = activeChannel === ch.id;
                return (
                  <button
                    key={ch.id}
                    type="button"
                    onClick={() => {
                      setActiveChannel(ch.id);
                      setMobileMenuOpen(false);
                    }}
                    className={`w-full px-2.5 py-2 rounded flex items-center gap-2 text-sm transition-colors cursor-pointer ${
                      active
                        ? 'bg-[#404249] text-[#f2f3f5] font-medium'
                        : 'text-[#949ba4] hover:bg-[#35373c] hover:text-[#dbdee1]'
                    }`}
                  >
                    <Icon className="w-4 h-4 shrink-0" />
                    <span className="truncate">{ch.label}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div>
            <div className="px-2 mb-1 text-[11px] font-semibold text-[#949ba4]">
              시스템 · 설계 · 코드
            </div>
            <div className="space-y-0.5">
              {CHANNEL_META.filter((c) => c.group === 'manage').map((ch) => {
                const Icon = ch.icon;
                const active = activeChannel === ch.id;
                return (
                  <button
                    key={ch.id}
                    type="button"
                    onClick={() => {
                      setActiveChannel(ch.id);
                      setMobileMenuOpen(false);
                    }}
                    className={`w-full px-2.5 py-2 rounded flex items-center gap-2 text-sm transition-colors cursor-pointer ${
                      active
                        ? 'bg-[#404249] text-[#f2f3f5] font-medium'
                        : 'text-[#949ba4] hover:bg-[#35373c] hover:text-[#dbdee1]'
                    }`}
                  >
                    <Icon className="w-4 h-4 shrink-0" />
                    <span className="truncate">{ch.label}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Quick Stat Readout */}
          <div className="px-2.5 pt-3 border-t border-[#3f4147]/70 space-y-1.5 text-[11px] font-mono tabular-nums text-[#949ba4]">
            <div className="flex justify-between">
              <span>{STAT_META.def.short} 감소</span>
              <span className="text-[#dbdee1]">{derived.damageReductionPct}%</span>
            </div>
            <div className="flex justify-between">
              <span>{STAT_META.agi.short} 치명타</span>
              <span className="text-[#dbdee1]">
                {derived.critChance}% / {derived.critDamage}%
              </span>
            </div>
            <div className="flex justify-between">
              <span>선공 점수</span>
              <span className="text-[#dbdee1]">{derived.initiative}</span>
            </div>
          </div>
        </nav>

        {/* Bottom Active User Panel */}
        <div className="p-2.5 bg-[#232428] border-t border-[#1e1f22] shrink-0">
          <div className="flex items-center gap-2.5">
            <div
              className="w-8 h-8 rounded-full flex items-center justify-center text-xs font-semibold text-white shrink-0"
              style={{ backgroundColor: getAnyClassMeta(character.classId).accentColor }}
            >
              {character.name.slice(0, 1)}
            </div>
            <div className="min-w-0 flex-1">
              <div className="text-xs font-semibold text-[#f2f3f5] truncate">
                {character.name} · Lv.{character.level}
              </div>
              <div className="text-[11px] text-[#949ba4] truncate">
                {advDisplayName} · {character.gold}G
              </div>
            </div>
          </div>
          <div className="mt-2 grid grid-cols-2 gap-1.5 text-[10px] font-mono tabular-nums">
            <div className="bg-[#2b2d31] rounded px-2 py-1 text-[#23a559]">
              HP {character.currentHp}/{derived.maxHp}
            </div>
            <div className="bg-[#2b2d31] rounded px-2 py-1 text-[#38bdf8]">
              기력 {character.currentStm}/{derived.maxStm}
            </div>
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <main className="flex-1 min-w-0 flex flex-col h-full">
        {/* Clean Single-Row Top Bar */}
        <header className="h-12 px-4 md:px-5 bg-[#313338] border-b border-[#1e1f22] flex items-center justify-between gap-4 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              className="md:hidden p-1.5 -ml-1 text-[#949ba4] hover:text-[#f2f3f5] shrink-0"
              aria-label="채널 목록 열기"
            >
              <Menu className="w-5 h-5" />
            </button>
            <ActiveIcon className="w-4 h-4 text-[#949ba4] shrink-0" />
            <h1 className="text-sm font-semibold text-[#f2f3f5] whitespace-nowrap shrink-0">
              {activeMeta.label}
            </h1>
            <span className="hidden sm:inline text-[#3f4147]" aria-hidden="true">
              |
            </span>
            <span className="hidden sm:inline text-xs text-[#949ba4] truncate">
              {activeMeta.desc}
            </span>
          </div>

          <div className="shrink-0">
            {activeChannel !== 'code' ? (
              <button
                type="button"
                onClick={() => setActiveChannel('code')}
                className="px-3 py-1.5 rounded bg-[#5865f2] hover:bg-[#4752c4] text-white text-xs font-medium whitespace-nowrap shrink-0 cursor-pointer transition-colors"
              >
                봇 코드 보기
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setActiveChannel('play')}
                className="px-3 py-1.5 rounded bg-[#383a40] hover:bg-[#404249] text-[#f2f3f5] text-xs font-medium whitespace-nowrap shrink-0 cursor-pointer transition-colors"
              >
                봇 플레이로 이동
              </button>
            )}
          </div>
        </header>

        {/* Active View Body */}
        <div className="flex-1 min-h-0">
          {(activeChannel === 'play' || activeChannel === 'dungeon') && (
            <DiscordSimulator
              channel={activeChannel}
              character={character}
              derived={derived}
              customAdvancements={customAdvancements}
              messages={messages}
              combat={combat}
              partyMates={partyMates}
              onTogglePartyMate={handleTogglePartyMate}
              onStartHunt={startHunt}
              onStartDungeon={startDungeon}
              onCombatAction={handleCombatAction}
              onSendCommand={handleSendCommand}
              onClearMessages={() => setMessages([])}
              onNavigate={setActiveChannel}
            />
          )}

          {activeChannel === 'character' && (
            <CharacterPanel
              character={character}
              derived={derived}
              customAdvancements={customAdvancements}
              onAllocateStat={handleAllocateStat}
              onEquipItem={handleEquipItem}
              onUnequipSlot={handleUnequipSlot}
              onBuyEquipment={handleBuyEquipment}
              onBuyConsumable={handleBuyConsumable}
              onUseConsumable={handleUseConsumable}
              onRest={() => executeHeroRest(true)}
              onGrantTestExp={handleGrantTestExp}
              onResetCharacter={handleResetCharacter}
            />
          )}

          {activeChannel === 'classes' && (
            <ClassTreePanel
              character={character}
              customAdvancements={customAdvancements}
              onSwitchClass={handleSwitchClass}
              onSelectAdvancement={handleSelectAdvancement}
              onRenameAdvancement={handleRenameAdvancement}
              onToggleUnlockHidden={() =>
                setCharacter((prev) => ({
                  ...prev,
                  hiddenClassUnlocked: !prev.hiddenClassUnlocked,
                }))
              }
            />
          )}

          {activeChannel === 'monsters' && (
            <MonsterBestiary onFightMonster={startHunt} />
          )}

          {activeChannel === 'code' && (
            <BotCodeExporter customAdvancements={customAdvancements} />
          )}
        </div>
      </main>
    </div>
  );
}
