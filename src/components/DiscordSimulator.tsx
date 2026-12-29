import { useEffect, useRef, useState } from 'react';
import { Send, Users, RotateCcw, Swords, Shield, Sparkles } from 'lucide-react';
import {
  BASE_CLASSES,
  BOT_AVATAR_URL,
  DUNGEONS,
  HIDDEN_CLASS,
  MONSTERS,
  PARTY_BOT_NAMES,
  getAnyClassMeta,
  getConsumableById,
  getDungeonById,
  getEquipmentById,
  getMonsterById,
} from '../data/gameData';
import {
  formatHpBar,
  getAdvancementDisplayName,
  getUnlockedSkills,
} from '../engine/formulas';
import type {
  BaseClassId,
  CharacterState,
  ChatMessage,
  CombatState,
  CustomAdvancements,
  DerivedStats,
  DungeonDef,
  MessageButton,
  WorkspaceChannel,
} from '../types/rpg';

interface DiscordSimulatorProps {
  channel: 'play' | 'dungeon';
  character: CharacterState;
  derived: DerivedStats;
  customAdvancements: CustomAdvancements;
  messages: ChatMessage[];
  combat: CombatState | null;
  partyMates: BaseClassId[];
  onTogglePartyMate: (classId: BaseClassId) => void;
  onStartHunt: (monsterId: string) => void;
  onStartDungeon: (dungeonId: string) => void;
  onCombatAction: (action: string) => void;
  onSendCommand: (commandText: string) => void;
  onClearMessages: () => void;
  onNavigate: (ch: WorkspaceChannel) => void;
}

const SLASH_COMMANDS = [
  { cmd: '/시작', desc: '캐릭터 상태 및 직업 선택 안내' },
  { cmd: '/상태', desc: '현재 능력치·장비·피해감소율 확인' },
  { cmd: '/사냥 슬라임', desc: 'Lv.1~2 슬라임과 즉시 전투' },
  { cmd: '/사냥 고블린', desc: 'Lv.3~5 고블린과 즉시 전투' },
  { cmd: '/사냥 박쥐 떼', desc: 'Lv.5~7 박쥐 떼와 즉시 전투' },
  { cmd: '/사냥 늑대', desc: 'Lv.7~9 늑대와 즉시 전투' },
  { cmd: '/사냥 코볼트', desc: 'Lv.9~11 코볼트와 즉시 전투' },
  { cmd: '/사냥 오크', desc: 'Lv.11~13 오크와 즉시 전투' },
  { cmd: '/사냥 오크 족장', desc: 'Lv.14~15 보스 오크 족장 도전' },
  { cmd: '/던전', desc: '파티 던전 목록 확인' },
  { cmd: '/전직', desc: '5/20/40레벨 전직 조건 확인' },
  { cmd: '/휴식', desc: '체력과 기력 모두 회복' },
  { cmd: '/히든', desc: '히든 직업 해금 조건 확인' },
  { cmd: '/도움말', desc: '모든 봇 명령어 안내' },
];

function getButtonStyleClasses(style: MessageButton['style']) {
  switch (style) {
    case 'primary':
      return 'bg-[#5865f2] hover:bg-[#4752c4] text-white';
    case 'success':
      return 'bg-[#248046] hover:bg-[#1a6334] text-white';
    case 'danger':
      return 'bg-[#da373c] hover:bg-[#a12828] text-white';
    default:
      return 'bg-[#4e5058] hover:bg-[#6d6f78] text-[#f2f3f5]';
  }
}

export function DiscordSimulator({
  channel,
  character,
  derived,
  customAdvancements,
  messages,
  combat,
  partyMates,
  onTogglePartyMate,
  onStartHunt,
  onStartDungeon,
  onCombatAction,
  onSendCommand,
  onClearMessages,
  onNavigate,
}: DiscordSimulatorProps) {
  const [input, setInput] = useState('');
  const [showSuggest, setShowSuggest] = useState(false);
  const [selectedDungeonId, setSelectedDungeonId] = useState<string>(DUNGEONS[0].id);
  const scrollEndRef = useRef<HTMLDivElement>(null);

  const channelMessages = messages.filter((m) => m.channel === channel);
  const activeDungeon: DungeonDef = getDungeonById(selectedDungeonId) ?? DUNGEONS[0];
  const heroSkills = getUnlockedSkills(character.classId, character.level);
  const advName = getAdvancementDisplayName(character, customAdvancements);
  const heroClassMeta = getAnyClassMeta(character.classId);

  useEffect(() => {
    scrollEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [channelMessages.length, combat?.activeLog.length, combat?.turn, channel]);

  const filteredSuggestions = input.startsWith('/')
    ? SLASH_COMMANDS.filter((s) =>
        s.cmd.toLowerCase().includes(input.trim().toLowerCase()),
      )
    : [];

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed) return;
    onSendCommand(trimmed);
    setInput('');
    setShowSuggest(false);
  };

  const handleEmbedButton = (action: string) => {
    if (action.startsWith('hunt:')) {
      onStartHunt(action.replace('hunt:', ''));
    } else if (action.startsWith('dungeon:')) {
      onStartDungeon(action.replace('dungeon:', ''));
    } else if (action.startsWith('nav:')) {
      onNavigate(action.replace('nav:', '') as WorkspaceChannel);
    } else if (action.startsWith('cmd:')) {
      onSendCommand(action.replace('cmd:', ''));
    } else {
      onCombatAction(action);
    }
  };

  const hpPotCount = character.consumables['pot_hp_small'] ?? 0;
  const stmPotCount = character.consumables['pot_stm_small'] ?? 0;
  const hpMidCount = character.consumables['pot_hp_mid'] ?? 0;

  return (
    <div className="flex flex-col h-full min-h-0 bg-[#313338]">
      {/* Channel utility strip for Dungeon mode */}
      {channel === 'dungeon' && (
        <div className="border-b border-[#3f4147] bg-[#2b2d31] px-5 py-4 shrink-0">
          <div className="flex flex-col xl:flex-row xl:items-stretch gap-4">
            {/* Dungeon selector + banner */}
            <div className="flex-1 min-w-0">
              <div className="flex flex-wrap items-center gap-2 mb-3">
                {DUNGEONS.map((d) => {
                  const isActive = d.id === selectedDungeonId;
                  return (
                    <button
                      key={d.id}
                      type="button"
                      onClick={() => setSelectedDungeonId(d.id)}
                      className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                        isActive
                          ? 'bg-[#5865f2] text-white'
                          : 'bg-[#383a40] text-[#dbdee1] hover:bg-[#404249]'
                      }`}
                    >
                      {d.name} · {d.levelRange}
                    </button>
                  );
                })}
              </div>

              <div className="flex flex-col sm:flex-row gap-4 bg-[#232428] border border-[#3f4147] rounded-lg overflow-hidden">
                <div className="sm:w-52 h-28 sm:h-auto shrink-0 relative bg-[#1e1f22]">
                  {activeDungeon.bannerImage && (
                    <img
                      src={activeDungeon.bannerImage}
                      alt={activeDungeon.name}
                      referrerPolicy="no-referrer"
                      className="w-full h-full object-cover"
                    />
                  )}
                  <div className="absolute inset-0 bg-gradient-to-t from-black/75 via-black/20 to-transparent flex items-end p-2.5">
                    <span className="text-xs font-mono tabular-nums text-[#f2f3f5]">
                      {activeDungeon.stages.length}개 구간 · {activeDungeon.levelRange}
                    </span>
                  </div>
                </div>
                <div className="p-3.5 flex-1 min-w-0 flex flex-col justify-between">
                  <div>
                    <div className="flex items-baseline justify-between gap-2">
                      <h3 className="text-sm font-semibold text-[#f2f3f5]">
                        {activeDungeon.name}
                      </h3>
                      <span className="text-[11px] font-mono tabular-nums text-[#949ba4] shrink-0">
                        권장 Lv.{activeDungeon.minLevel}+
                      </span>
                    </div>
                    <p className="text-xs text-[#949ba4] mt-1 leading-relaxed">
                      {activeDungeon.description}
                    </p>
                  </div>
                  <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#dbdee1] font-mono tabular-nums">
                    <span>
                      보상 EXP +{activeDungeon.clearExpBonus} · {activeDungeon.clearGoldBonus} G
                    </span>
                    <button
                      type="button"
                      disabled={combat?.status === 'active'}
                      onClick={() => onStartDungeon(activeDungeon.id)}
                      className="px-3.5 py-1.5 rounded bg-[#248046] hover:bg-[#1a6334] disabled:opacity-50 disabled:cursor-not-allowed text-white font-sans text-xs font-medium whitespace-nowrap shrink-0 transition-colors cursor-pointer"
                    >
                      파티 던전 입장 ({1 + partyMates.length}/4)
                    </button>
                  </div>
                </div>
              </div>
            </div>

            {/* Party setup */}
            <div className="xl:w-80 shrink-0 bg-[#232428] border border-[#3f4147] rounded-lg p-3.5 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-2">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-[#f2f3f5]">
                    <Users className="w-3.5 h-3.5 text-[#949ba4]" />
                    <span>AI 파티원 편성</span>
                  </div>
                  <span className="text-[11px] font-mono tabular-nums text-[#949ba4]">
                    {1 + partyMates.length} / 4명
                  </span>
                </div>
                <p className="text-[11px] text-[#949ba4] mb-2.5">
                  최대 3명의 동료를 함께 편성해 호위 도발 · 사제 치유 · 광역 마법 연계를 테스트하세요.
                </p>
                <div className="grid grid-cols-2 gap-1.5">
                  {BASE_CLASSES.map((cls) => {
                    const selected = partyMates.includes(cls.id);
                    const disabled = !selected && partyMates.length >= 3;
                    return (
                      <button
                        key={cls.id}
                        type="button"
                        disabled={disabled}
                        onClick={() => onTogglePartyMate(cls.id)}
                        className={`px-2.5 py-1.5 rounded text-left text-xs transition-colors truncate cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed border ${
                          selected
                            ? 'bg-[#5865f2]/20 border-[#5865f2] text-[#f2f3f5]'
                            : 'bg-[#2b2d31] border-[#3f4147] text-[#dbdee1] hover:bg-[#35373c]'
                        }`}
                      >
                        {PARTY_BOT_NAMES[cls.id]}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Quick Hunt bar in #봇-플레이 */}
      {channel === 'play' && (
        <div className="border-b border-[#3f4147] bg-[#2b2d31] px-5 py-2.5 flex items-center gap-2 overflow-x-auto shrink-0">
          <span className="text-[11px] font-medium text-[#949ba4] whitespace-nowrap shrink-0 mr-1">
            빠른 사냥
          </span>
          {MONSTERS.map((m) => (
            <button
              key={m.id}
              type="button"
              disabled={combat?.status === 'active'}
              onClick={() => onStartHunt(m.id)}
              className={`px-2.5 py-1 rounded text-xs font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed border ${
                m.isBoss
                  ? 'bg-[#da373c]/15 border-[#da373c]/50 text-[#f2f3f5] hover:bg-[#da373c]/25'
                  : 'bg-[#383a40] border-[#3f4147] text-[#dbdee1] hover:bg-[#404249]'
              }`}
            >
              {m.name} · Lv.{m.level}
            </button>
          ))}
          <button
            type="button"
            onClick={onClearMessages}
            className="ml-auto flex items-center gap-1 px-2.5 py-1 rounded text-[11px] text-[#949ba4] hover:text-[#f2f3f5] hover:bg-[#383a40] whitespace-nowrap shrink-0 cursor-pointer transition-colors"
            title="채팅 내역 지우기"
          >
            <RotateCcw className="w-3 h-3" />
            <span>대화 비우기</span>
          </button>
        </div>
      )}

      {/* Discord Message Stream */}
      <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4">
        {channelMessages.length === 0 && (
          <div className="py-10 text-center max-w-md mx-auto">
            <img
              src={BOT_AVATAR_URL}
              alt="에테르 연대기 봇"
              referrerPolicy="no-referrer"
              className="w-16 h-16 rounded-full mx-auto mb-3 object-cover border border-[#3f4147]"
            />
            <h3 className="text-base font-semibold text-[#f2f3f5]">
              {channel === 'dungeon' ? '파티 던전 채널에 오신 것을 환영합니다' : '에테르 연대기 RPG 봇'}
            </h3>
            <p className="text-xs text-[#949ba4] mt-1.5 leading-relaxed">
              {channel === 'dungeon'
                ? '위에서 던전과 AI 파티원을 선택한 뒤 입장 버튼을 눌러 턴제 파티 전투를 시작하세요.'
                : '상단 빠른 사냥 버튼을 누르거나 아래 입력창에 /상태, /사냥 슬라임, /도움말 등을 입력해 보세요.'}
            </p>
          </div>
        )}

        {channelMessages.map((msg) => (
          <div key={msg.id} className="flex items-start gap-3.5 group">
            {msg.sender === 'bot' ? (
              <img
                src={BOT_AVATAR_URL}
                alt={msg.authorName}
                referrerPolicy="no-referrer"
                className="w-10 h-10 rounded-full shrink-0 object-cover border border-[#3f4147]"
              />
            ) : (
              <div
                className="w-10 h-10 rounded-full shrink-0 flex items-center justify-center text-sm font-semibold text-white"
                style={{ backgroundColor: heroClassMeta.accentColor }}
              >
                {character.name.slice(0, 1)}
              </div>
            )}

            <div className="flex-1 min-w-0">
              <div className="flex items-baseline gap-2">
                <span className="text-sm font-semibold text-[#f2f3f5]">{msg.authorName}</span>
                {msg.sender === 'bot' && (
                  <span className="text-[10px] font-medium px-1.5 py-0.5 rounded bg-[#5865f2] text-white leading-none">
                    APP
                  </span>
                )}
                <span className="text-[11px] font-mono tabular-nums text-[#949ba4]">
                  {msg.timestamp}
                </span>
                {msg.slashCommand && (
                  <span className="text-[11px] font-mono text-[#949ba4]">
                    · {msg.slashCommand}
                  </span>
                )}
              </div>

              {msg.text && (
                <p className="text-sm text-[#dbdee1] mt-1 leading-relaxed whitespace-pre-line">
                  {msg.text}
                </p>
              )}

              {msg.embed && (
                <div className="mt-2 max-w-xl bg-[#2b2d31] border border-[#3f4147] rounded-md overflow-hidden">
                  {/* Subtle top hairline accent instead of heavy left border */}
                  <div className="h-[2px] w-full" style={{ backgroundColor: msg.embed.color }} />
                  <div className="p-3.5">
                    <div className="flex items-start gap-3">
                      <div className="flex-1 min-w-0">
                        <h4 className="text-sm font-semibold text-[#f2f3f5] leading-snug">
                          {msg.embed.title}
                        </h4>
                        {msg.embed.description && (
                          <p className="text-xs text-[#dbdee1] mt-1.5 leading-relaxed whitespace-pre-line font-mono">
                            {msg.embed.description}
                          </p>
                        )}
                      </div>
                      {msg.embed.thumbnailUrl && (
                        <img
                          src={msg.embed.thumbnailUrl}
                          alt={msg.embed.title}
                          referrerPolicy="no-referrer"
                          className="w-16 h-16 rounded object-cover shrink-0 border border-[#3f4147]"
                        />
                      )}
                    </div>

                    {msg.embed.fields && msg.embed.fields.length > 0 && (
                      <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-4 gap-y-2.5">
                        {msg.embed.fields.map((field, idx) => (
                          <div
                            key={`${msg.id}-f-${idx}`}
                            className={field.inline === false ? 'sm:col-span-2 lg:col-span-3' : ''}
                          >
                            <div className="text-[11px] font-semibold text-[#b5bac1]">
                              {field.name}
                            </div>
                            <div className="text-xs text-[#dbdee1] mt-0.5 font-mono tabular-nums whitespace-pre-line leading-relaxed">
                              {field.value}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}

                    {msg.embed.bannerUrl && (
                      <img
                        src={msg.embed.bannerUrl}
                        alt={msg.embed.title}
                        referrerPolicy="no-referrer"
                        className="mt-3 w-full h-36 object-cover rounded border border-[#3f4147]"
                      />
                    )}

                    {msg.embed.footer && (
                      <div className="mt-3 pt-2 border-t border-[#3f4147] text-[11px] text-[#949ba4]">
                        {msg.embed.footer}
                      </div>
                    )}
                  </div>
                </div>
              )}

              {msg.buttons && msg.buttons.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-2">
                  {msg.buttons.map((btn) => (
                    <button
                      key={btn.id}
                      type="button"
                      disabled={btn.disabled}
                      onClick={() => handleEmbedButton(btn.action)}
                      className={`px-3 py-1.5 rounded text-xs font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${getButtonStyleClasses(
                        btn.style,
                      )}`}
                    >
                      {btn.label}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        ))}

        {/* Active Live Combat Embed */}
        {combat &&
          combat.status === 'active' &&
          ((channel === 'dungeon' && combat.mode === 'dungeon') ||
            (channel === 'play' && combat.mode === 'solo')) && (
            <div className="flex items-start gap-3.5">
              <img
                src={BOT_AVATAR_URL}
                alt="에테르 연대기"
                referrerPolicy="no-referrer"
                className="w-10 h-10 rounded-full shrink-0 object-cover border border-[#3f4147]"
              />
              <div className="flex-1 min-w-0">
                <div className="flex items-baseline gap-2">
                  <span className="text-sm font-semibold text-[#f2f3f5]">에테르 연대기</span>
                  <span className="text-[10px] font-medium px-1.5 py-0.5 rounded bg-[#5865f2] text-white leading-none">
                    APP
                  </span>
                  <span className="text-[11px] font-mono tabular-nums text-[#949ba4]">
                    전투 진행 중 · 턴 {combat.turn}
                  </span>
                </div>

                <div className="mt-2 max-w-2xl bg-[#2b2d31] border border-[#3f4147] rounded-md overflow-hidden">
                  <div className="h-[2px] w-full bg-[#f0b232]" />
                  <div className="p-4 space-y-3.5">
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <h4 className="text-sm font-semibold text-[#f2f3f5] flex items-center gap-1.5">
                        <Swords className="w-4 h-4 text-[#f0b232]" />
                        <span>
                          {combat.mode === 'dungeon'
                            ? `${getDungeonById(combat.dungeonId ?? '')?.name ?? '파티 던전'} (${combat.stageIndex + 1}/${combat.totalStages} 구간)`
                            : `${combat.enemies[0]?.name ?? '몬스터'} 전투`}
                        </span>
                      </h4>
                      <span className="text-[11px] font-mono tabular-nums text-[#949ba4]">
                        선공 순:{' '}
                        {combat.turnOrder
                          .slice(0, 4)
                          .map((id) => {
                            const unit = [...combat.allies, ...combat.enemies].find((u) => u.id === id);
                            return unit ? unit.name.split(' ')[0] : '';
                          })
                          .filter(Boolean)
                          .join(' → ')}
                      </span>
                    </div>

                    {/* Combatants grid */}
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
                      <div className="space-y-2">
                        <div className="text-[11px] font-semibold text-[#949ba4]">아군</div>
                        {combat.allies.map((ally) => (
                          <div
                            key={ally.id}
                            className={`p-2.5 rounded bg-[#232428] border border-[#3f4147] ${
                              ally.hp <= 0 ? 'opacity-45' : ''
                            }`}
                          >
                            <div className="flex items-baseline justify-between gap-2">
                              <span className="text-xs font-semibold text-[#f2f3f5] truncate">
                                {ally.name}
                              </span>
                              <span className="text-[11px] font-mono tabular-nums text-[#949ba4] shrink-0">
                                민첩 {ally.agi}
                              </span>
                            </div>
                            <div className="mt-1 text-[11px] font-mono tabular-nums text-[#23a559]">
                              HP {formatHpBar(ally.hp, ally.maxHp, 10)} {ally.hp}/{ally.maxHp}
                              {ally.shield > 0 && ` (+${ally.shield} 보호막)`}
                            </div>
                            <div className="text-[11px] font-mono tabular-nums text-[#38bdf8]">
                              기력 {formatHpBar(ally.stm, ally.maxStm, 10)} {ally.stm}/{ally.maxStm}
                            </div>
                            {ally.tauntTurns > 0 && (
                              <div className="mt-1 text-[10px] text-[#f0b232] flex items-center gap-1">
                                <Shield className="w-3 h-3" />
                                <span>도발 유지 {ally.tauntTurns}턴</span>
                              </div>
                            )}
                          </div>
                        ))}
                      </div>

                      <div className="space-y-2">
                        <div className="text-[11px] font-semibold text-[#949ba4]">적</div>
                        {combat.enemies.map((enemy) => {
                          const mMeta = enemy.monsterId ? getMonsterById(enemy.monsterId) : undefined;
                          return (
                            <div
                              key={enemy.id}
                              className={`p-2.5 rounded bg-[#232428] border border-[#3f4147] flex gap-2.5 ${
                                enemy.hp <= 0 ? 'opacity-40' : ''
                              }`}
                            >
                              {mMeta?.imagePath && (
                                <img
                                  src={mMeta.imagePath}
                                  alt={mMeta.name}
                                  referrerPolicy="no-referrer"
                                  className="w-12 h-12 rounded object-cover shrink-0 border border-[#3f4147]"
                                />
                              )}
                              <div className="flex-1 min-w-0">
                                <div className="flex items-baseline justify-between gap-2">
                                  <span className="text-xs font-semibold text-[#f2f3f5] truncate">
                                    {enemy.name}
                                  </span>
                                  <span className="text-[11px] font-mono tabular-nums text-[#949ba4] shrink-0">
                                    방어 {enemy.def} · 민첩 {enemy.agi}
                                  </span>
                                </div>
                                <div className="mt-1 text-[11px] font-mono tabular-nums text-[#da373c]">
                                  HP {formatHpBar(enemy.hp, enemy.maxHp, 10)} {enemy.hp}/{enemy.maxHp}
                                </div>
                                <div className="text-[10px] font-mono tabular-nums text-[#949ba4] mt-0.5">
                                  물공 {enemy.physPower} · 마공 {enemy.magPower}
                                </div>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>

                    {/* Recent Combat Logs */}
                    <div className="bg-[#232428] border border-[#3f4147] rounded p-2.5 text-xs font-mono text-[#dbdee1] space-y-1 max-h-36 overflow-y-auto">
                      {combat.activeLog.slice(-6).map((line, i) => (
                        <div key={i} className="leading-relaxed">
                          {line}
                        </div>
                      ))}
                    </div>

                    {/* Action Buttons */}
                    <div className="space-y-2">
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => onCombatAction('attack')}
                          className="px-3 py-1.5 rounded text-xs font-medium bg-[#5865f2] hover:bg-[#4752c4] text-white whitespace-nowrap shrink-0 cursor-pointer transition-colors"
                        >
                          기본 공격 (기력 +6)
                        </button>
                        {heroSkills.map((skill) => {
                          const hero = combat.allies.find((a) => a.isHero);
                          const cd = hero?.cooldowns[skill.id] ?? 0;
                          const noStm = (hero?.stm ?? 0) < skill.stmCost;
                          const isDisabled = cd > 0 || noStm;
                          return (
                            <button
                              key={skill.id}
                              type="button"
                              disabled={isDisabled}
                              onClick={() => onCombatAction(`skill:${skill.id}`)}
                              title={skill.description}
                              className="px-3 py-1.5 rounded text-xs font-medium bg-[#4e5058] hover:bg-[#6d6f78] disabled:opacity-40 disabled:cursor-not-allowed text-[#f2f3f5] whitespace-nowrap shrink-0 cursor-pointer transition-colors"
                            >
                              {skill.name} (기력 {skill.stmCost}
                              {cd > 0 ? ` · ${cd}턴` : ''})
                            </button>
                          );
                        })}
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {hpPotCount > 0 && (
                          <button
                            type="button"
                            onClick={() => onCombatAction('item:pot_hp_small')}
                            className="px-2.5 py-1 rounded text-[11px] font-medium bg-[#248046] hover:bg-[#1a6334] text-white whitespace-nowrap shrink-0 cursor-pointer transition-colors"
                          >
                            {getConsumableById('pot_hp_small')?.name} ({hpPotCount})
                          </button>
                        )}
                        {hpMidCount > 0 && (
                          <button
                            type="button"
                            onClick={() => onCombatAction('item:pot_hp_mid')}
                            className="px-2.5 py-1 rounded text-[11px] font-medium bg-[#248046] hover:bg-[#1a6334] text-white whitespace-nowrap shrink-0 cursor-pointer transition-colors"
                          >
                            {getConsumableById('pot_hp_mid')?.name} ({hpMidCount})
                          </button>
                        )}
                        {stmPotCount > 0 && (
                          <button
                            type="button"
                            onClick={() => onCombatAction('item:pot_stm_small')}
                            className="px-2.5 py-1 rounded text-[11px] font-medium bg-[#2b2d31] border border-[#3f4147] hover:bg-[#383a40] text-[#38bdf8] whitespace-nowrap shrink-0 cursor-pointer transition-colors"
                          >
                            {getConsumableById('pot_stm_small')?.name} ({stmPotCount})
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => onCombatAction('flee')}
                          className="px-2.5 py-1 rounded text-[11px] font-medium bg-[#da373c] hover:bg-[#a12828] text-white whitespace-nowrap shrink-0 cursor-pointer transition-colors ml-auto"
                        >
                          도망치기
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}

        <div ref={scrollEndRef} />
      </div>

      {/* Bottom Discord Slash Command Bar */}
      <div className="px-5 pb-4 pt-1 shrink-0 relative">
        {showSuggest && filteredSuggestions.length > 0 && (
          <div className="absolute bottom-full left-5 right-5 mb-1.5 bg-[#232428] border border-[#3f4147] rounded-lg overflow-hidden shadow-lg z-20 max-h-60 overflow-y-auto">
            {filteredSuggestions.map((s) => (
              <button
                key={s.cmd}
                type="button"
                onClick={() => {
                  onSendCommand(s.cmd);
                  setInput('');
                  setShowSuggest(false);
                }}
                className="w-full px-3.5 py-2 flex items-center justify-between text-left hover:bg-[#35373c] transition-colors cursor-pointer"
              >
                <span className="text-xs font-mono text-[#f2f3f5]">{s.cmd}</span>
                <span className="text-[11px] text-[#949ba4]">{s.desc}</span>
              </button>
            ))}
          </div>
        )}

        <form onSubmit={handleSubmit} className="flex items-center gap-2 bg-[#383a40] rounded-lg px-3.5 py-2.5 border border-[#3f4147]">
          <Sparkles className="w-4 h-4 text-[#949ba4] shrink-0" />
          <input
            type="text"
            value={input}
            onChange={(e) => {
              setInput(e.target.value);
              setShowSuggest(e.target.value.startsWith('/'));
            }}
            onFocus={() => setShowSuggest(input.startsWith('/'))}
            onBlur={() => setTimeout(() => setShowSuggest(false), 150)}
            placeholder={`#${channel === 'dungeon' ? '파티-던전' : '봇-플레이'}에 슬래시 명령어 입력 (예: /상태, /사냥 슬라임, /도움말)`}
            className="flex-1 bg-transparent text-sm text-[#f2f3f5] placeholder-[#949ba4] focus:outline-none min-w-0"
          />
          <button
            type="submit"
            disabled={!input.trim()}
            className="p-1.5 rounded bg-[#5865f2] hover:bg-[#4752c4] disabled:opacity-40 text-white transition-colors shrink-0 cursor-pointer"
            aria-label="명령어 전송"
          >
            <Send className="w-4 h-4" />
          </button>
        </form>
        <div className="mt-1.5 flex items-center justify-between text-[11px] text-[#949ba4]">
          <span className="truncate">
            {character.name} · Lv.{character.level} {advName} · 체력 {character.currentHp}/{derived.maxHp} · 기력 {character.currentStm}/{derived.maxStm}
          </span>
          {character.hiddenClassUnlocked && (
            <span className="text-[#c084fc] whitespace-nowrap shrink-0">
              히든 직업 [{HIDDEN_CLASS.name}] 해금됨
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
