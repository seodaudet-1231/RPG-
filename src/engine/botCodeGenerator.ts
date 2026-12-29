import pkgJsonRaw from '../../bot/package.json?raw';
import envExampleRaw from '../../bot/.env.example?raw';
import gameDataRaw from '../../bot/src/data/gameData.js?raw';
import formulasRaw from '../../bot/src/engine/formulas.js?raw';
import storageRaw from '../../bot/src/engine/storage.js?raw';
import uiRaw from '../../bot/src/engine/ui.js?raw';
import combatRaw from '../../bot/src/engine/combat.js?raw';
import registerRaw from '../../bot/src/commands/register.js?raw';
import indexRaw from '../../bot/src/index.js?raw';
import type { CustomAdvancements } from '../types/rpg';

export interface GeneratedBotFile {
  path: string;
  language: string;
  description: string;
  content: string;
}

export function generateDiscordBotFiles(_customAdvancements: CustomAdvancements): GeneratedBotFile[] {
  return [
    {
      path: 'bot/package.json',
      language: 'json',
      description: 'discord.js v14 프로젝트 의존성 및 실행 스크립트',
      content: pkgJsonRaw,
    },
    {
      path: 'bot/.env.example',
      language: 'env',
      description: 'DISCORD_TOKEN · DISCORD_CLIENT_ID · DISCORD_GUILD_ID 템플릿',
      content: envExampleRaw,
    },
    {
      path: 'bot/src/data/gameData.js',
      language: 'javascript',
      description: '6직업, 6스탯, Lv.5/20/40 전직 슬롯, 히든 직업, 장비·상점, 몬스터 7종, 파티 던전 3종',
      content: gameDataRaw,
    },
    {
      path: 'bot/src/engine/formulas.js',
      language: 'javascript',
      description: 'Lv.1 3스탯 시작 · 레벨업당 +3스탯 · 점진 감소형 방어력 · 민첩 선공/치명타 공식',
      content: formulasRaw,
    },
    {
      path: 'bot/src/engine/storage.js',
      language: 'javascript',
      description: '안전한 원자적 JSON 저장소 및 플레이어 스키마 정규화',
      content: storageRaw,
    },
    {
      path: 'bot/src/engine/ui.js',
      language: 'javascript',
      description: '임베드 · 버튼 · 선택 메뉴 UI 빌더 (상태/스탯/장비/상점/스킬/직업/전직/사냥/던전/랭킹)',
      content: uiRaw,
    },
    {
      path: 'bot/src/engine/combat.js',
      language: 'javascript',
      description: '턴제 사냥 전투 및 다단계 파티 던전(호위 도발 · 사제 치유 · AI 동료) 엔진',
      content: combatRaw,
    },
    {
      path: 'bot/src/commands/register.js',
      language: 'javascript',
      description: '전체 슬래시 명령어 16종 등록 스크립트',
      content: registerRaw,
    },
    {
      path: 'bot/src/index.js',
      language: 'javascript',
      description: '디스코드 봇 메인 라우터 (슬래시 명령어 · 버튼 · 드롭다운 · 예외 처리)',
      content: indexRaw,
    },
  ];
}
