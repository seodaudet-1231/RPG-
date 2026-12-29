import { useState } from 'react';
import { Plus, Heart, ShoppingBag, ShieldCheck, RotateCcw } from 'lucide-react';
import {
  CONSUMABLE_CATALOG,
  EQUIPMENT_CATALOG,
  STAT_KEYS,
  STAT_META,
  getConsumableById,
  getEquipmentById,
} from '../data/gameData';
import { getAdvancementDisplayName, getTotalStats } from '../engine/formulas';
import { DefenseCurveChart } from './DefenseCurveChart';
import type {
  CharacterState,
  CustomAdvancements,
  DerivedStats,
  EquipSlot,
  EquipmentItem,
  StatKey,
} from '../types/rpg';

interface CharacterPanelProps {
  character: CharacterState;
  derived: DerivedStats;
  customAdvancements: CustomAdvancements;
  onAllocateStat: (key: StatKey, amount?: number) => void;
  onEquipItem: (itemId: string) => void;
  onUnequipSlot: (slot: EquipSlot) => void;
  onBuyEquipment: (itemId: string) => void;
  onBuyConsumable: (itemId: string) => void;
  onUseConsumable: (itemId: string) => void;
  onRest: () => void;
  onGrantTestExp: (targetLevel?: number) => void;
  onResetCharacter: () => void;
}

const SLOT_LABELS: Record<EquipSlot, string> = {
  weapon: '무기',
  armor: '갑옷',
  offhand: '방패 / 보조',
  accessory: '장신구',
};

function formatBonuses(item: EquipmentItem): string {
  const parts: string[] = [];
  if (item.bonuses.physAtk) parts.push(`물공 +${item.bonuses.physAtk}`);
  if (item.bonuses.magAtk) parts.push(`마공 +${item.bonuses.magAtk}`);
  if (item.bonuses.vit) parts.push(`체력 +${item.bonuses.vit}`);
  if (item.bonuses.def) parts.push(`방어 +${item.bonuses.def}`);
  if (item.bonuses.agi) parts.push(`민첩 +${item.bonuses.agi}`);
  if (item.bonuses.stm) parts.push(`기력 +${item.bonuses.stm}`);
  if (item.bonuses.flatPhysPower) parts.push(`물리피해 +${item.bonuses.flatPhysPower}`);
  if (item.bonuses.flatMagPower) parts.push(`마법피해 +${item.bonuses.flatMagPower}`);
  return parts.join(' · ');
}

export function CharacterPanel({
  character,
  derived,
  customAdvancements,
  onAllocateStat,
  onEquipItem,
  onUnequipSlot,
  onBuyEquipment,
  onBuyConsumable,
  onUseConsumable,
  onRest,
  onGrantTestExp,
  onResetCharacter,
}: CharacterPanelProps) {
  const [subTab, setSubTab] = useState<'stats' | 'equip' | 'shop'>('stats');
  const [slotFilter, setSlotFilter] = useState<'all' | EquipSlot>('all');
  const totalStats = getTotalStats(character, customAdvancements);
  const advName = getAdvancementDisplayName(character, customAdvancements);
  const expPct = Math.min(100, Math.round((character.exp / character.expToNext) * 100));

  const filteredShopItems = EQUIPMENT_CATALOG.filter((item) =>
    slotFilter === 'all' ? true : item.slot === slotFilter,
  );

  return (
    <div className="h-full overflow-y-auto bg-[#313338] px-6 py-5 space-y-5">
      {/* Top Character Summary Strip */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 pb-4 border-b border-[#3f4147]">
        <div>
          <h2 className="text-xl font-semibold text-[#f2f3f5]">
            {character.name} · Lv.{character.level} {advName}
          </h2>
          <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs font-mono tabular-nums text-[#949ba4]">
            <span>
              EXP {character.exp}/{character.expToNext} ({expPct}%)
            </span>
            <span aria-hidden="true">·</span>
            <span>보유 골드 {character.gold} G</span>
            <span aria-hidden="true">·</span>
            <span>잔여 스탯 {character.statPoints} pt</span>
            <span aria-hidden="true">·</span>
            <span>몬스터 처치 {character.statsRecord.monstersDefeated}</span>
            <span aria-hidden="true">·</span>
            <span>던전 클리어 {character.statsRecord.dungeonsCleared}</span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={onRest}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#248046] hover:bg-[#1a6334] text-white text-xs font-medium whitespace-nowrap shrink-0 cursor-pointer transition-colors"
          >
            <Heart className="w-3.5 h-3.5" />
            <span>휴식 (완전 회복)</span>
          </button>
          <button
            type="button"
            onClick={() => onGrantTestExp(character.level < 5 ? 5 : character.level < 20 ? 20 : 40)}
            className="px-3 py-1.5 rounded bg-[#383a40] hover:bg-[#404249] border border-[#3f4147] text-[#dbdee1] text-xs font-medium whitespace-nowrap shrink-0 cursor-pointer transition-colors"
          >
            {character.level < 5
              ? 'Lv.5 전직 테스트'
              : character.level < 20
                ? 'Lv.20 전직 테스트'
                : 'Lv.40 전직 테스트'}
          </button>
          <button
            type="button"
            onClick={onResetCharacter}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded bg-[#2b2d31] hover:bg-[#da373c]/20 border border-[#3f4147] text-[#949ba4] hover:text-[#f2f3f5] text-xs font-medium whitespace-nowrap shrink-0 cursor-pointer transition-colors"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>초기화</span>
          </button>
        </div>
      </div>

      {/* Sub-tab Segmented Bar */}
      <div className="flex items-center gap-1 p-1 bg-[#232428] rounded-lg w-fit border border-[#3f4147]">
        {[
          { id: 'stats', label: '스탯 · 공식' },
          { id: 'equip', label: `장비 · 인벤토리 (${character.inventory.length})` },
          { id: 'shop', label: '장비 · 물약 상점' },
        ].map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setSubTab(tab.id as typeof subTab)}
            className={`px-3.5 py-1.5 text-xs font-medium rounded-md transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
              subTab === tab.id
                ? 'bg-[#383a40] text-[#f2f3f5]'
                : 'text-[#949ba4] hover:text-[#dbdee1]'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* STATS & FORMULAS TAB */}
      {subTab === 'stats' && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
          {/* Left: 6 Core Stats Allocation */}
          <div className="xl:col-span-7 bg-[#2b2d31] border border-[#3f4147] rounded-lg p-5">
            <div className="flex items-baseline justify-between mb-4">
              <h3 className="text-sm font-semibold text-[#f2f3f5]">기본 6종 스탯 분배</h3>
              <span className="text-xs font-mono tabular-nums text-[#f0b232]">
                투자 가능: {character.statPoints} pt
              </span>
            </div>

            <div className="divide-y divide-[#3f4147]">
              {STAT_KEYS.map((key) => {
                const meta = STAT_META[key];
                const baseVal = character.baseStats[key];
                const totalVal = totalStats[key];
                const bonusVal = totalVal - baseVal;
                return (
                  <div
                    key={key}
                    className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <div className="flex items-baseline gap-2">
                        <span className="text-sm font-semibold text-[#f2f3f5]">{meta.label}</span>
                        <span className="text-xs font-mono tabular-nums text-[#949ba4]">
                          기본 {baseVal}
                          {bonusVal > 0 ? ` + 보너스 ${bonusVal}` : ''}
                        </span>
                      </div>
                      <p className="text-xs text-[#949ba4] mt-0.5">{meta.effect}</p>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      <span className="text-base font-mono tabular-nums font-semibold text-[#f2f3f5] w-10 text-right">
                        {totalVal}
                      </span>
                      <button
                        type="button"
                        disabled={character.statPoints < 1}
                        onClick={() => onAllocateStat(key, 1)}
                        className="flex items-center gap-1 px-2.5 py-1 rounded bg-[#5865f2] hover:bg-[#4752c4] disabled:opacity-35 disabled:cursor-not-allowed text-white text-xs font-medium cursor-pointer transition-colors"
                      >
                        <Plus className="w-3 h-3" />
                        <span>1</span>
                      </button>
                      <button
                        type="button"
                        disabled={character.statPoints < 3}
                        onClick={() => onAllocateStat(key, 3)}
                        className="px-2 py-1 rounded bg-[#383a40] hover:bg-[#404249] disabled:opacity-35 disabled:cursor-not-allowed text-[#dbdee1] text-xs font-medium cursor-pointer transition-colors"
                      >
                        +3
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Right: Derived Combat Metrics + Diminishing Defense Curve */}
          <div className="xl:col-span-5 space-y-5">
            <div className="bg-[#2b2d31] border border-[#3f4147] rounded-lg p-5">
              <h3 className="text-sm font-semibold text-[#f2f3f5] mb-3.5">실시간 파생 능력치</h3>
              <div className="grid grid-cols-2 gap-x-6 gap-y-3.5">
                {[
                  { label: '최대 체력', value: `${derived.maxHp}`, sub: `현재 ${character.currentHp}` },
                  { label: '최대 기력', value: `${derived.maxStm}`, sub: `현재 ${character.currentStm}` },
                  { label: '물리 공격력', value: `${derived.physPower}`, sub: '물공×2 + Lv×2 + 장비' },
                  { label: '마법 공격력', value: `${derived.magPower}`, sub: '마공×2 + Lv×2 + 장비' },
                  {
                    label: '피해 감소율',
                    value: `${derived.damageReductionPct}%`,
                    sub: `방어력 ${derived.defense}`,
                  },
                  {
                    label: '선공 점수',
                    value: `${derived.initiative}`,
                    sub: '민첩 + Lv×0.5',
                  },
                  {
                    label: '치명타 확률',
                    value: `${derived.critChance}%`,
                    sub: '최대 75% 상한',
                  },
                  {
                    label: '치명타 피해',
                    value: `${derived.critDamage}%`,
                    sub: '기본 150% + 민첩×1.1%',
                  },
                ].map((metric) => (
                  <div key={metric.label} className="pb-2.5 border-b border-[#3f4147]/70">
                    <div className="text-[11px] text-[#949ba4]">{metric.label}</div>
                    <div className="text-lg font-mono tabular-nums font-semibold text-[#f2f3f5] mt-0.5">
                      {metric.value}
                    </div>
                    <div className="text-[10px] font-mono tabular-nums text-[#949ba4]">
                      {metric.sub}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="bg-[#2b2d31] border border-[#3f4147] rounded-lg p-5">
              <DefenseCurveChart currentDefense={derived.defense} />
            </div>
          </div>
        </div>
      )}

      {/* EQUIPMENT & INVENTORY TAB */}
      {subTab === 'equip' && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
          <div className="xl:col-span-5 bg-[#2b2d31] border border-[#3f4147] rounded-lg p-5 space-y-4">
            <h3 className="text-sm font-semibold text-[#f2f3f5] flex items-center gap-1.5">
              <ShieldCheck className="w-4 h-4 text-[#949ba4]" />
              <span>착용 중인 장비</span>
            </h3>
            <div className="divide-y divide-[#3f4147]">
              {(['weapon', 'armor', 'offhand', 'accessory'] as EquipSlot[]).map((slot) => {
                const item = getEquipmentById(character.equipped[slot]);
                return (
                  <div key={slot} className="py-3 flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="text-[11px] text-[#949ba4]">{SLOT_LABELS[slot]}</div>
                      {item ? (
                        <>
                          <div className="text-sm font-semibold text-[#f2f3f5] mt-0.5">
                            {item.name} · <span className="text-xs font-normal text-[#949ba4]">{item.rarity}</span>
                          </div>
                          <div className="text-xs font-mono tabular-nums text-[#dbdee1] mt-0.5">
                            {formatBonuses(item)}
                          </div>
                        </>
                      ) : (
                        <div className="text-xs text-[#949ba4] mt-0.5">비어 있음</div>
                      )}
                    </div>
                    {item && (
                      <button
                        type="button"
                        onClick={() => onUnequipSlot(slot)}
                        className="px-2.5 py-1 rounded bg-[#383a40] hover:bg-[#404249] text-xs text-[#dbdee1] whitespace-nowrap shrink-0 cursor-pointer transition-colors"
                      >
                        해제
                      </button>
                    )}
                  </div>
                );
              })}
            </div>

            <div className="pt-3 border-t border-[#3f4147]">
              <h4 className="text-xs font-semibold text-[#f2f3f5] mb-2.5">보유 소비 아이템</h4>
              <div className="space-y-2">
                {CONSUMABLE_CATALOG.map((c) => {
                  const qty = character.consumables[c.id] ?? 0;
                  return (
                    <div
                      key={c.id}
                      className="flex items-center justify-between gap-2 text-xs py-1.5"
                    >
                      <div>
                        <span className="text-[#f2f3f5] font-medium">{c.name}</span>
                        <span className="text-[#949ba4] ml-2 font-mono tabular-nums">
                          {qty}개
                        </span>
                      </div>
                      <button
                        type="button"
                        disabled={qty <= 0}
                        onClick={() => onUseConsumable(c.id)}
                        className="px-2.5 py-1 rounded bg-[#248046] hover:bg-[#1a6334] disabled:opacity-35 disabled:cursor-not-allowed text-white whitespace-nowrap shrink-0 cursor-pointer transition-colors"
                      >
                        사용
                      </button>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          <div className="xl:col-span-7 bg-[#2b2d31] border border-[#3f4147] rounded-lg p-5">
            <h3 className="text-sm font-semibold text-[#f2f3f5] mb-3.5">가방 (보유 장비)</h3>
            {character.inventory.length === 0 ? (
              <div className="py-8 text-center text-xs text-[#949ba4]">
                보유 중인 여분 장비가 없습니다. 몬스터를 사냥하거나 상점에서 장비를 구입하세요.
              </div>
            ) : (
              <div className="divide-y divide-[#3f4147]">
                {character.inventory.map((id, idx) => {
                  const item = getEquipmentById(id);
                  if (!item) return null;
                  const levelOk = character.level >= item.levelReq;
                  const classOk =
                    !item.allowedClasses || item.allowedClasses.includes(character.classId);
                  const canEquip = levelOk && classOk;
                  return (
                    <div
                      key={`${id}-${idx}`}
                      className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-baseline gap-2">
                          <span className="text-sm font-semibold text-[#f2f3f5]">{item.name}</span>
                          <span className="text-[11px] text-[#949ba4]">
                            {SLOT_LABELS[item.slot]} · {item.rarity} · Lv.{item.levelReq}
                          </span>
                        </div>
                        <div className="text-xs font-mono tabular-nums text-[#dbdee1] mt-0.5">
                          {formatBonuses(item)}
                        </div>
                        {!classOk && (
                          <div className="text-[11px] text-[#da373c] mt-0.5">
                            현재 직업은 착용할 수 없는 장비입니다.
                          </div>
                        )}
                      </div>
                      <button
                        type="button"
                        disabled={!canEquip}
                        onClick={() => onEquipItem(id)}
                        className="px-3 py-1.5 rounded bg-[#5865f2] hover:bg-[#4752c4] disabled:opacity-40 disabled:cursor-not-allowed text-white text-xs font-medium whitespace-nowrap shrink-0 cursor-pointer transition-colors"
                      >
                        착용
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* SHOP TAB */}
      {subTab === 'shop' && (
        <div className="space-y-5">
          {/* Consumables */}
          <div className="bg-[#2b2d31] border border-[#3f4147] rounded-lg p-5">
            <h3 className="text-sm font-semibold text-[#f2f3f5] mb-3 flex items-center gap-1.5">
              <ShoppingBag className="w-4 h-4 text-[#949ba4]" />
              <span>소모품 상점</span>
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {CONSUMABLE_CATALOG.map((item) => {
                const canAfford = character.gold >= item.price;
                return (
                  <div
                    key={item.id}
                    className="p-3.5 rounded bg-[#232428] border border-[#3f4147] flex flex-col justify-between gap-3"
                  >
                    <div>
                      <div className="flex items-baseline justify-between gap-2">
                        <span className="text-sm font-semibold text-[#f2f3f5]">{item.name}</span>
                        <span className="text-xs font-mono tabular-nums text-[#f0b232]">
                          {item.price} G
                        </span>
                      </div>
                      <p className="text-xs text-[#949ba4] mt-1">{item.description}</p>
                      <p className="text-[11px] font-mono tabular-nums text-[#dbdee1] mt-1.5">
                        현재 보유: {character.consumables[item.id] ?? 0}개
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={!canAfford}
                      onClick={() => onBuyConsumable(item.id)}
                      className="w-full py-1.5 rounded bg-[#5865f2] hover:bg-[#4752c4] disabled:opacity-40 disabled:cursor-not-allowed text-white text-xs font-medium cursor-pointer transition-colors"
                    >
                      구입 ({getConsumableById(item.id)?.price} G)
                    </button>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Equipment Catalog */}
          <div className="bg-[#2b2d31] border border-[#3f4147] rounded-lg p-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
              <h3 className="text-sm font-semibold text-[#f2f3f5]">기본 · 초반 장비 상점</h3>
              <div className="flex flex-wrap gap-1 p-1 bg-[#232428] rounded-md border border-[#3f4147]">
                {(['all', 'weapon', 'armor', 'offhand', 'accessory'] as const).map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => setSlotFilter(s)}
                    className={`px-2.5 py-1 text-[11px] font-medium rounded cursor-pointer transition-colors whitespace-nowrap shrink-0 ${
                      slotFilter === s
                        ? 'bg-[#383a40] text-[#f2f3f5]'
                        : 'text-[#949ba4] hover:text-[#dbdee1]'
                    }`}
                  >
                    {s === 'all' ? '전체' : SLOT_LABELS[s]}
                  </button>
                ))}
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-[#3f4147] text-[11px] text-[#949ba4]">
                    <th className="py-2 pr-3 font-medium">장비명</th>
                    <th className="py-2 px-3 font-medium">부위 · 등급</th>
                    <th className="py-2 px-3 font-medium">요구 Lv</th>
                    <th className="py-2 px-3 font-medium">능력치 보너스</th>
                    <th className="py-2 px-3 font-medium text-right">가격</th>
                    <th className="py-2 pl-3 font-medium text-right">구매</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#3f4147]/70 text-xs">
                  {filteredShopItems.map((item) => {
                    const canAfford = character.gold >= item.price;
                    return (
                      <tr key={item.id} className="hover:bg-[#35373c]/40 transition-colors">
                        <td className="py-2.5 pr-3">
                          <div className="font-semibold text-[#f2f3f5]">{item.name}</div>
                          <div className="text-[11px] text-[#949ba4]">{item.description}</div>
                        </td>
                        <td className="py-2.5 px-3 text-[#dbdee1] whitespace-nowrap">
                          {SLOT_LABELS[item.slot]} · {item.rarity}
                        </td>
                        <td className="py-2.5 px-3 font-mono tabular-nums text-[#dbdee1] whitespace-nowrap">
                          Lv.{item.levelReq}
                        </td>
                        <td className="py-2.5 px-3 font-mono tabular-nums text-[#dbdee1]">
                          {formatBonuses(item)}
                        </td>
                        <td className="py-2.5 px-3 font-mono tabular-nums text-[#f0b232] text-right whitespace-nowrap">
                          {item.price} G
                        </td>
                        <td className="py-2.5 pl-3 text-right whitespace-nowrap">
                          <button
                            type="button"
                            disabled={!canAfford}
                            onClick={() => onBuyEquipment(item.id)}
                            className="px-2.5 py-1 rounded bg-[#5865f2] hover:bg-[#4752c4] disabled:opacity-40 disabled:cursor-not-allowed text-white text-[11px] font-medium cursor-pointer transition-colors"
                          >
                            구매
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
