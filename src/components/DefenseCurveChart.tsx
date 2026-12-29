import { DEFENSE_CURVE_CONSTANT } from '../data/gameData';
import { calcDamageReduction } from '../engine/formulas';

interface DefenseCurveChartProps {
  currentDefense: number;
}

export function DefenseCurveChart({ currentDefense }: DefenseCurveChartProps) {
  const width = 460;
  const height = 160;
  const padL = 40;
  const padR = 16;
  const padT = 16;
  const padB = 28;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const maxDef = 400;

  const toX = (def: number) => padL + (Math.min(maxDef, Math.max(0, def)) / maxDef) * plotW;
  const toY = (pct: number) => padT + (1 - pct / 100) * plotH;

  const points: string[] = [];
  for (let d = 0; d <= maxDef; d += 10) {
    const pct = calcDamageReduction(d) * 100;
    points.push(`${toX(d).toFixed(1)},${toY(pct).toFixed(1)}`);
  }

  const areaPoints = `${toX(0)},${toY(0)} ${points.join(' ')} ${toX(maxDef)},${toY(0)}`;
  const clampedDef = Math.min(maxDef, Math.max(0, currentDefense));
  const curPct = calcDamageReduction(currentDefense) * 100;
  const curX = toX(clampedDef);
  const curY = toY(curPct);

  const yTicks = [0, 25, 50, 75, 100];
  const xTicks = [0, 100, 200, 300, 400];

  return (
    <div className="w-full">
      <div className="flex items-baseline justify-between mb-2">
        <span className="text-xs font-medium text-[#dbdee1]">
          방어력 피해감소 곡선 (DEF / (DEF + {DEFENSE_CURVE_CONSTANT}))
        </span>
        <span className="text-xs font-mono tabular-nums text-[#f2f3f5]">
          현재 {currentDefense} → {curPct.toFixed(1)}%
        </span>
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full h-auto block"
        role="img"
        aria-label="방어력에 따른 점진적 피해감소 그래프"
      >
        {/* Grid lines */}
        {yTicks.map((y) => (
          <g key={y}>
            <line
              x1={padL}
              y1={toY(y)}
              x2={width - padR}
              y2={toY(y)}
              stroke="#3f4147"
              strokeWidth="1"
              strokeDasharray={y === 0 ? undefined : '2 3'}
            />
            <text
              x={padL - 8}
              y={toY(y) + 3.5}
              textAnchor="end"
              fill="#949ba4"
              fontSize="10"
              fontFamily="JetBrains Mono, monospace"
            >
              {y}%
            </text>
          </g>
        ))}

        {xTicks.map((x) => (
          <text
            key={x}
            x={toX(x)}
            y={height - 8}
            textAnchor="middle"
            fill="#949ba4"
            fontSize="10"
            fontFamily="JetBrains Mono, monospace"
          >
            {x}
          </text>
        ))}

        {/* Area fill */}
        <polygon points={areaPoints} fill="rgba(88, 101, 242, 0.14)" />

        {/* Curve stroke */}
        <polyline
          points={points.join(' ')}
          fill="none"
          stroke="#5865f2"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />

        {/* Reference markers */}
        {[50, 100, 200].map((refDef) => {
          const rPct = calcDamageReduction(refDef) * 100;
          return (
            <circle
              key={refDef}
              cx={toX(refDef)}
              cy={toY(rPct)}
              r="2.5"
              fill="#949ba4"
            />
          );
        })}

        {/* Current defense marker */}
        <line
          x1={curX}
          y1={curY}
          x2={curX}
          y2={toY(0)}
          stroke="#f0b232"
          strokeWidth="1"
          strokeDasharray="3 2"
        />
        <circle cx={curX} cy={curY} r="4.5" fill="#f0b232" stroke="#232428" strokeWidth="1.5" />
      </svg>
      <div className="mt-1.5 flex items-center justify-between text-[11px] font-mono tabular-nums text-[#949ba4]">
        <span>50 → 33.3%</span>
        <span>100 → 50.0%</span>
        <span>200 → 66.7%</span>
        <span>400 → 80.0%</span>
      </div>
    </div>
  );
}
