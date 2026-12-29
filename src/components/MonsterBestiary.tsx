import { Swords } from 'lucide-react';
import {
  BOSS_ORC_CHIEFTAIN_URL,
  MONSTERS,
  getEquipmentById,
} from '../data/gameData';
import { calcDamageReduction } from '../engine/formulas';

interface MonsterBestiaryProps {
  onFightMonster: (monsterId: string) => void;
}

export function MonsterBestiary({ onFightMonster }: MonsterBestiaryProps) {
  const boss = MONSTERS.find((m) => m.isBoss);

  return (
    <div className="h-full overflow-y-auto bg-[#313338] px-6 py-5 space-y-5">
      <div className="pb-4 border-b border-[#3f4147]">
        <h2 className="text-xl font-semibold text-[#f2f3f5]">초반 몬스터 도감 (Lv.1 ~ 15)</h2>
        <p className="text-xs text-[#949ba4] mt-1">
          슬라임, 고블린, 박쥐 떼, 늑대, 코볼트, 오크, 오크 족장까지 총 7종의 스탯, 피해감소율, 드롭 장비, 고유 패턴을 확인하고 즉시 전투할 수 있습니다.
        </p>
      </div>

      {/* Boss Spotlight */}
      {boss && (
        <div className="bg-[#2b2d31] border border-[#3f4147] rounded-lg overflow-hidden flex flex-col sm:flex-row items-stretch">
          <div className="sm:w-48 h-48 sm:h-auto shrink-0 bg-[#1e1f22]">
            <img
              src={boss.imagePath ?? BOSS_ORC_CHIEFTAIN_URL}
              alt={boss.name}
              referrerPolicy="no-referrer"
              className="w-full h-full object-cover"
            />
          </div>
          <div className="p-5 flex-1 flex flex-col justify-between gap-3">
            <div>
              <div className="flex flex-wrap items-baseline gap-2.5">
                <h3 className="text-lg font-semibold text-[#f2f3f5]">{boss.name}</h3>
                <span className="text-xs font-mono tabular-nums text-[#da373c]">
                  {boss.levelRange}
                </span>
                <span className="text-xs text-[#949ba4]">·</span>
                <span className="text-xs text-[#949ba4]">{boss.region}</span>
              </div>
              <p className="text-xs text-[#dbdee1] mt-1.5 leading-relaxed max-w-2xl">
                {boss.description}
              </p>
              <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1.5 text-xs font-mono tabular-nums text-[#dbdee1]">
                <span>HP {boss.hp}</span>
                <span>물공 {boss.physPower}</span>
                <span>마공 {boss.magPower}</span>
                <span>
                  방어 {boss.def} ({(calcDamageReduction(boss.def) * 100).toFixed(1)}% 감소)
                </span>
                <span>민첩 {boss.agi}</span>
                <span>보상 EXP +{boss.expReward} · {boss.goldReward} G</span>
              </div>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-[#3f4147]">
              <div className="text-[11px] text-[#949ba4]">
                주요 드롭:{' '}
                {boss.drops
                  .map((d) => `${getEquipmentById(d.itemId)?.name ?? d.itemId} (${Math.round(d.chance * 100)}%)`)
                  .join(' · ')}
              </div>
              <button
                type="button"
                onClick={() => onFightMonster(boss.id)}
                className="flex items-center gap-1.5 px-3.5 py-1.5 rounded bg-[#da373c] hover:bg-[#a12828] text-white text-xs font-medium whitespace-nowrap shrink-0 cursor-pointer transition-colors"
              >
                <Swords className="w-3.5 h-3.5" />
                <span>보스 전투 테스트</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Full Table of all 7 Monsters */}
      <div className="bg-[#2b2d31] border border-[#3f4147] rounded-lg p-5">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#3f4147] text-[11px] text-[#949ba4]">
                <th className="py-2 pr-3 font-medium">몬스터</th>
                <th className="py-2 px-3 font-medium">구간</th>
                <th className="py-2 px-3 font-medium text-right">HP</th>
                <th className="py-2 px-3 font-medium text-right">물공</th>
                <th className="py-2 px-3 font-medium text-right">마공</th>
                <th className="py-2 px-3 font-medium text-right">방어 (감소율)</th>
                <th className="py-2 px-3 font-medium text-right">민첩</th>
                <th className="py-2 px-3 font-medium text-right">EXP / 골드</th>
                <th className="py-2 px-3 font-medium">주요 드롭</th>
                <th className="py-2 pl-3 font-medium text-right">테스트</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#3f4147]/70 text-xs">
              {MONSTERS.map((m) => (
                <tr key={m.id} className="hover:bg-[#35373c]/40 transition-colors">
                  <td className="py-3 pr-3">
                    <div className="font-semibold text-[#f2f3f5] whitespace-nowrap">
                      {m.name}
                    </div>
                    <div className="text-[11px] text-[#949ba4] whitespace-nowrap">
                      {m.region} · {m.skills[0]?.name}
                    </div>
                  </td>
                  <td className="py-3 px-3 font-mono tabular-nums text-[#dbdee1] whitespace-nowrap">
                    {m.levelRange}
                  </td>
                  <td className="py-3 px-3 font-mono tabular-nums text-[#dbdee1] text-right whitespace-nowrap">
                    {m.hp}
                  </td>
                  <td className="py-3 px-3 font-mono tabular-nums text-[#dbdee1] text-right whitespace-nowrap">
                    {m.physPower}
                  </td>
                  <td className="py-3 px-3 font-mono tabular-nums text-[#dbdee1] text-right whitespace-nowrap">
                    {m.magPower}
                  </td>
                  <td className="py-3 px-3 font-mono tabular-nums text-[#dbdee1] text-right whitespace-nowrap">
                    {m.def} ({(calcDamageReduction(m.def) * 100).toFixed(1)}%)
                  </td>
                  <td className="py-3 px-3 font-mono tabular-nums text-[#dbdee1] text-right whitespace-nowrap">
                    {m.agi}
                  </td>
                  <td className="py-3 px-3 font-mono tabular-nums text-[#dbdee1] text-right whitespace-nowrap">
                    {m.expReward} / {m.goldReward}G
                  </td>
                  <td className="py-3 px-3 text-[11px] text-[#949ba4]">
                    {m.drops
                      .map((d) => getEquipmentById(d.itemId)?.name ?? d.itemId)
                      .join(', ')}
                  </td>
                  <td className="py-3 pl-3 text-right whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => onFightMonster(m.id)}
                      className="px-2.5 py-1 rounded bg-[#5865f2] hover:bg-[#4752c4] text-white text-[11px] font-medium cursor-pointer transition-colors"
                    >
                      전투 테스트
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
