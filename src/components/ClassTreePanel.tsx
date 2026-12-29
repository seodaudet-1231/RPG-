import { useState } from 'react';
import { Lock, Unlock, Edit3, Check, X } from 'lucide-react';
import {
  ADVANCEMENT_LEVELS,
  BASE_CLASSES,
  HIDDEN_CLASS,
  STAT_META,
} from '../data/gameData';
import type {
  AdvancementNode,
  BaseClassId,
  CharacterState,
  CustomAdvancements,
  StatKey,
} from '../types/rpg';

interface ClassTreePanelProps {
  character: CharacterState;
  customAdvancements: CustomAdvancements;
  onSwitchClass: (classId: BaseClassId | 'astral_wanderer') => void;
  onSelectAdvancement: (tier: 1 | 2 | 3, nodeId: string) => void;
  onRenameAdvancement: (
    classId: BaseClassId,
    tier: 1 | 2 | 3,
    nodeId: string,
    newName: string,
    newSummary: string,
  ) => void;
  onToggleUnlockHidden: () => void;
}

function formatBonusInline(bonus: Partial<Record<StatKey, number>>) {
  return Object.entries(bonus)
    .filter(([, v]) => (v ?? 0) !== 0)
    .map(([k, v]) => `${STAT_META[k as StatKey].short} +${v}`)
    .join(' · ');
}

export function ClassTreePanel({
  character,
  customAdvancements,
  onSwitchClass,
  onSelectAdvancement,
  onRenameAdvancement,
  onToggleUnlockHidden,
}: ClassTreePanelProps) {
  const initialSelected: BaseClassId =
    character.classId === 'astral_wanderer' ? 'warrior' : character.classId;
  const [selectedClassId, setSelectedClassId] = useState<BaseClassId>(initialSelected);
  const [editingNodeId, setEditingNodeId] = useState<string | null>(null);
  const [draftName, setDraftName] = useState('');
  const [draftSummary, setDraftSummary] = useState('');

  const cls = BASE_CLASSES.find((c) => c.id === selectedClassId) ?? BASE_CLASSES[0];
  const tree = customAdvancements[selectedClassId];
  const isCurrentClass = character.classId === selectedClassId;

  const startEdit = (node: AdvancementNode) => {
    setEditingNodeId(node.id);
    setDraftName(node.name);
    setDraftSummary(node.summary);
  };

  const commitEdit = (tier: 1 | 2 | 3, nodeId: string) => {
    if (draftName.trim()) {
      onRenameAdvancement(selectedClassId, tier, nodeId, draftName.trim(), draftSummary.trim());
    }
    setEditingNodeId(null);
  };

  const tiers: Array<{
    tier: 1 | 2 | 3;
    title: string;
    reqLevel: number;
    nodes: AdvancementNode[];
    activeId?: string;
  }> = [
    {
      tier: 1,
      title: '1차 전직',
      reqLevel: ADVANCEMENT_LEVELS.tier1,
      nodes: tree.tier1,
      activeId: isCurrentClass ? character.advancementTier1 : undefined,
    },
    {
      tier: 2,
      title: '2차 전직',
      reqLevel: ADVANCEMENT_LEVELS.tier2,
      nodes: tree.tier2,
      activeId: isCurrentClass ? character.advancementTier2 : undefined,
    },
    {
      tier: 3,
      title: '3차 전직',
      reqLevel: ADVANCEMENT_LEVELS.tier3,
      nodes: tree.tier3,
      activeId: isCurrentClass ? character.advancementTier3 : undefined,
    },
  ];

  return (
    <div className="h-full overflow-y-auto bg-[#313338] px-6 py-5 space-y-6">
      {/* Header */}
      <div className="pb-4 border-b border-[#3f4147]">
        <h2 className="text-xl font-semibold text-[#f2f3f5]">6직업 · 전직 트리 · 히든 직업</h2>
        <p className="text-xs text-[#949ba4] mt-1">
          전직 트리는 5 / 20 / 40레벨 단계별 확장 슬롯으로 구성되어 있으며, 이름과 설명을 수정하면 내보내는 디스코드 봇 코드에도 즉시 반영됩니다.
        </p>
      </div>

      {/* 6 Base Classes Selector */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
        {BASE_CLASSES.map((c) => {
          const active = c.id === selectedClassId;
          const equipped = character.classId === c.id;
          return (
            <button
              key={c.id}
              type="button"
              onClick={() => setSelectedClassId(c.id)}
              className={`p-3 rounded-lg border text-left transition-colors cursor-pointer ${
                active
                  ? 'bg-[#383a40] border-[#5865f2] text-[#f2f3f5]'
                  : 'bg-[#2b2d31] border-[#3f4147] text-[#dbdee1] hover:bg-[#35373c]'
              }`}
            >
              <div className="flex items-baseline justify-between gap-1">
                <span className="text-sm font-semibold">{c.name}</span>
                {equipped && (
                  <span className="text-[10px] font-medium text-[#23a559] shrink-0">현재</span>
                )}
              </div>
              <div className="text-[11px] text-[#949ba4] mt-0.5 truncate">{c.role}</div>
              <div className="mt-2 h-[2px] w-full rounded-full" style={{ backgroundColor: c.accentColor }} />
            </button>
          );
        })}
      </div>

      {/* Selected Class Detail & Skills */}
      <div className="bg-[#2b2d31] border border-[#3f4147] rounded-lg p-5 space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
          <div className="max-w-2xl">
            <div className="flex flex-wrap items-baseline gap-2.5">
              <h3 className="text-lg font-semibold text-[#f2f3f5]">{cls.name}</h3>
              <span className="text-xs text-[#949ba4]">{cls.role}</span>
              <span className="text-xs text-[#949ba4]">·</span>
              <span className="text-xs text-[#dbdee1]">
                핵심 스탯: {cls.primaryStats.map((s) => STAT_META[s].label).join(', ')}
              </span>
            </div>
            <p className="text-xs text-[#dbdee1] mt-1.5 leading-relaxed">{cls.description}</p>
          </div>
          <button
            type="button"
            disabled={isCurrentClass}
            onClick={() => onSwitchClass(cls.id)}
            className="px-4 py-2 rounded bg-[#5865f2] hover:bg-[#4752c4] disabled:bg-[#383a40] disabled:text-[#949ba4] disabled:cursor-not-allowed text-white text-xs font-medium whitespace-nowrap shrink-0 cursor-pointer transition-colors"
          >
            {isCurrentClass ? '현재 선택된 직업' : `${cls.name} 직업으로 변경`}
          </button>
        </div>

        {/* Base Stats row */}
        <div className="grid grid-cols-3 sm:grid-cols-6 gap-3 pt-3 border-t border-[#3f4147]">
          {(['physAtk', 'magAtk', 'vit', 'def', 'agi', 'stm'] as StatKey[]).map((key) => (
            <div key={key}>
              <div className="text-[11px] text-[#949ba4]">{STAT_META[key].label}</div>
              <div className="text-base font-mono tabular-nums font-semibold text-[#f2f3f5] mt-0.5">
                {cls.baseStats[key]}
              </div>
            </div>
          ))}
        </div>

        {/* Unique Class Skills */}
        <div className="pt-4 border-t border-[#3f4147]">
          <h4 className="text-sm font-semibold text-[#f2f3f5] mb-3">고유 스킬</h4>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {cls.skills.map((sk) => (
              <div
                key={sk.id}
                className="p-3.5 rounded bg-[#232428] border border-[#3f4147] flex flex-col justify-between gap-2"
              >
                <div>
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="text-sm font-semibold text-[#f2f3f5]">{sk.name}</span>
                    <span className="text-[11px] font-mono tabular-nums text-[#949ba4] shrink-0">
                      Lv.{sk.unlockLevel}
                    </span>
                  </div>
                  <p className="text-xs text-[#949ba4] mt-1 leading-relaxed">{sk.description}</p>
                </div>
                <div className="text-[11px] font-mono tabular-nums text-[#dbdee1] pt-2 border-t border-[#3f4147]/70 flex flex-wrap gap-x-2">
                  <span>기력 {sk.stmCost}</span>
                  <span>·</span>
                  <span>계수 {Math.round(sk.multiplier * 100)}%</span>
                  <span>·</span>
                  <span>쿨타임 {sk.cooldown}턴</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Advancement Tree: Lv.5 / Lv.20 / Lv.40 */}
      <div className="space-y-4">
        <div className="flex items-baseline justify-between">
          <h3 className="text-base font-semibold text-[#f2f3f5]">
            {cls.name} 전직 트리 (Lv.5 / Lv.20 / Lv.40)
          </h3>
          <span className="text-xs text-[#949ba4]">
            각 슬롯의 연필 버튼으로 추후 확정할 전직명을 미리 입력할 수 있습니다
          </span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          {tiers.map((t) => {
            const levelReached = character.level >= t.reqLevel;
            return (
              <div
                key={t.tier}
                className="bg-[#2b2d31] border border-[#3f4147] rounded-lg p-4 space-y-3"
              >
                <div className="flex items-baseline justify-between pb-2 border-b border-[#3f4147]">
                  <span className="text-sm font-semibold text-[#f2f3f5]">{t.title}</span>
                  <span
                    className={`text-xs font-mono tabular-nums ${
                      levelReached ? 'text-[#23a559]' : 'text-[#949ba4]'
                    }`}
                  >
                    요구 Lv.{t.reqLevel} {levelReached ? '· 가능' : '· 미달'}
                  </span>
                </div>

                <div className="space-y-2.5">
                  {t.nodes.map((node) => {
                    const isEditing = editingNodeId === node.id;
                    const isSelected = t.activeId === node.id;
                    return (
                      <div
                        key={node.id}
                        className={`p-3 rounded border transition-colors ${
                          isSelected
                            ? 'bg-[#5865f2]/15 border-[#5865f2]'
                            : 'bg-[#232428] border-[#3f4147]'
                        }`}
                      >
                        {isEditing ? (
                          <div className="space-y-2">
                            <input
                              type="text"
                              value={draftName}
                              onChange={(e) => setDraftName(e.target.value)}
                              className="w-full px-2.5 py-1.5 rounded bg-[#383a40] border border-[#3f4147] text-xs text-[#f2f3f5] focus:outline-none focus:border-[#5865f2]"
                              placeholder="전직 이름"
                            />
                            <textarea
                              value={draftSummary}
                              onChange={(e) => setDraftSummary(e.target.value)}
                              rows={2}
                              className="w-full px-2.5 py-1.5 rounded bg-[#383a40] border border-[#3f4147] text-xs text-[#dbdee1] focus:outline-none focus:border-[#5865f2] resize-none"
                              placeholder="전직 특징 설명"
                            />
                            <div className="flex items-center justify-end gap-1.5">
                              <button
                                type="button"
                                onClick={() => setEditingNodeId(null)}
                                className="flex items-center gap-1 px-2 py-1 rounded bg-[#383a40] text-[#dbdee1] text-[11px] cursor-pointer"
                              >
                                <X className="w-3 h-3" />
                                <span>취소</span>
                              </button>
                              <button
                                type="button"
                                onClick={() => commitEdit(t.tier, node.id)}
                                className="flex items-center gap-1 px-2 py-1 rounded bg-[#248046] text-white text-[11px] cursor-pointer"
                              >
                                <Check className="w-3 h-3" />
                                <span>저장</span>
                              </button>
                            </div>
                          </div>
                        ) : (
                          <>
                            <div className="flex items-start justify-between gap-2">
                              <span className="text-xs font-semibold text-[#f2f3f5]">
                                {node.name}
                              </span>
                              <button
                                type="button"
                                onClick={() => startEdit(node)}
                                className="p-1 text-[#949ba4] hover:text-[#f2f3f5] cursor-pointer shrink-0"
                                aria-label="전직명 편집"
                              >
                                <Edit3 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                            <p className="text-[11px] text-[#949ba4] mt-1 leading-relaxed">
                              {node.summary}
                            </p>
                            <div className="text-[11px] font-mono tabular-nums text-[#dbdee1] mt-2">
                              보너스: {formatBonusInline(node.statBonus)}
                            </div>
                            <div className="mt-2.5">
                              <button
                                type="button"
                                disabled={!isCurrentClass || !levelReached || isSelected}
                                onClick={() => onSelectAdvancement(t.tier, node.id)}
                                className={`w-full py-1.5 rounded text-[11px] font-medium transition-colors cursor-pointer disabled:cursor-not-allowed ${
                                  isSelected
                                    ? 'bg-[#248046] text-white'
                                    : isCurrentClass && levelReached
                                      ? 'bg-[#5865f2] hover:bg-[#4752c4] text-white'
                                      : 'bg-[#383a40] text-[#949ba4] opacity-60'
                                }`}
                              >
                                {isSelected
                                  ? '전직 적용됨'
                                  : !isCurrentClass
                                    ? `${cls.name} 선택 시 가능`
                                    : !levelReached
                                      ? `Lv.${t.reqLevel} 달성 필요`
                                      : `${t.title} 적용`}
                              </button>
                            </div>
                          </>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Hidden Class Vault */}
      <div className="bg-[#2b2d31] border border-[#3f4147] rounded-lg p-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-3">
            <div className="p-2 rounded bg-[#232428] border border-[#3f4147] text-[#c084fc] shrink-0">
              {character.hiddenClassUnlocked ? (
                <Unlock className="w-5 h-5" />
              ) : (
                <Lock className="w-5 h-5" />
              )}
            </div>
            <div>
              <div className="flex flex-wrap items-baseline gap-2">
                <h3 className="text-base font-semibold text-[#f2f3f5]">
                  히든 직업 · {character.hiddenClassUnlocked ? HIDDEN_CLASS.name : '잠겨 있음'}
                </h3>
                <span className="text-xs text-[#949ba4]">
                  {character.hiddenClassUnlocked ? HIDDEN_CLASS.role : '조건 달성 시 해금'}
                </span>
              </div>
              <p className="text-xs text-[#dbdee1] mt-1 leading-relaxed">
                {character.hiddenClassUnlocked
                  ? HIDDEN_CLASS.description
                  : HIDDEN_CLASS.unlockHint}
              </p>
              <p className="text-[11px] font-mono text-[#949ba4] mt-1">
                해금 조건: {HIDDEN_CLASS.unlockConditionLabel}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {character.hiddenClassUnlocked && (
              <button
                type="button"
                disabled={character.classId === 'astral_wanderer'}
                onClick={() => onSwitchClass('astral_wanderer')}
                className="px-3.5 py-1.5 rounded bg-[#5865f2] hover:bg-[#4752c4] disabled:opacity-50 text-white text-xs font-medium whitespace-nowrap shrink-0 cursor-pointer transition-colors"
              >
                {character.classId === 'astral_wanderer' ? '전직 중' : '히든 직업 전환'}
              </button>
            )}
            <button
              type="button"
              onClick={onToggleUnlockHidden}
              className="px-3 py-1.5 rounded bg-[#383a40] hover:bg-[#404249] border border-[#3f4147] text-[#dbdee1] text-xs font-medium whitespace-nowrap shrink-0 cursor-pointer transition-colors"
            >
              {character.hiddenClassUnlocked ? '테스트 잠금' : '테스트 해금'}
            </button>
          </div>
        </div>

        {character.hiddenClassUnlocked && (
          <div className="mt-4 pt-4 border-t border-[#3f4147] grid grid-cols-1 md:grid-cols-3 gap-3">
            {HIDDEN_CLASS.skills.map((sk) => (
              <div key={sk.id} className="p-3 rounded bg-[#232428] border border-[#3f4147]">
                <div className="text-xs font-semibold text-[#f2f3f5]">{sk.name}</div>
                <p className="text-[11px] text-[#949ba4] mt-1">{sk.description}</p>
                <div className="text-[11px] font-mono tabular-nums text-[#dbdee1] mt-1.5">
                  기력 {sk.stmCost} · 계수 {Math.round(sk.multiplier * 100)}%
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
