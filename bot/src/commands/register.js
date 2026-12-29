import 'dotenv/config';
import { REST, Routes, SlashCommandBuilder } from 'discord.js';
import { DUNGEONS, MONSTERS, STAT_KEYS, STAT_META } from '../data/gameData.js';

const commands = [
  new SlashCommandBuilder()
    .setName('시작')
    .setDescription('빈 슬롯에 기본 0차 직업 [모험가] (Lv.1 · 3스탯) 캐릭터를 생성합니다.')
    .addIntegerOption((opt) =>
      opt
        .setName('슬롯')
        .setDescription('생성할 캐릭터 슬롯 (1 또는 2)')
        .setRequired(false)
        .addChoices(
          { name: '슬롯 1', value: 1 },
          { name: '슬롯 2', value: 2 },
        ),
    ),
  new SlashCommandBuilder()
    .setName('슬롯')
    .setDescription('계정 내 2개의 캐릭터 슬롯을 확인하거나 전환합니다.')
    .addIntegerOption((opt) =>
      opt
        .setName('번호')
        .setDescription('전환할 슬롯 번호 (1 또는 2)')
        .setRequired(false)
        .addChoices(
          { name: '슬롯 1', value: 1 },
          { name: '슬롯 2', value: 2 },
        ),
    ),
  new SlashCommandBuilder()
    .setName('상태')
    .setDescription('현재 활성 캐릭터의 레벨, 체력/기력, 능력치, 장비를 확인합니다.'),
  new SlashCommandBuilder()
    .setName('스탯')
    .setDescription('6종 스탯 분배 UI를 열거나 바로 포인트를 투자합니다.')
    .addStringOption((opt) =>
      opt
        .setName('항목')
        .setDescription('바로 투자할 스탯')
        .setRequired(false)
        .addChoices(...STAT_KEYS.map((k) => ({ name: STAT_META[k].label, value: k }))),
    )
    .addIntegerOption((opt) =>
      opt.setName('수치').setDescription('투자할 포인트 수').setRequired(false).setMinValue(1),
    ),
  new SlashCommandBuilder()
    .setName('장비')
    .setDescription('착용 장비, 인벤토리 장착/판매, 물약 사용.'),
  new SlashCommandBuilder()
    .setName('상점')
    .setDescription('무기, 갑옷, 방패/장신구, 물약 구매.'),
  new SlashCommandBuilder()
    .setName('직업')
    .setDescription('모험가 및 6대 기본 직업의 스탯과 스킬을 확인·선택합니다.'),
  new SlashCommandBuilder()
    .setName('스킬')
    .setDescription('현재 직업의 패시브와 스킬 구성을 확인합니다.'),
  new SlashCommandBuilder()
    .setName('전직')
    .setDescription('5 / 20 / 40레벨 전직 트리와 히든 직업 현황을 확인합니다.'),
  new SlashCommandBuilder()
    .setName('히든')
    .setDescription('전 서버 유일 히든 직업 [골렘] 해금 현황을 확인합니다.'),
  new SlashCommandBuilder()
    .setName('사냥')
    .setDescription('Lv.1~20 몬스터(잊혀진 골렘 포함)와 턴제 전투를 시작합니다.')
    .addStringOption((opt) =>
      opt
        .setName('몬스터')
        .setDescription('비워두면 선택 메뉴가 열립니다.')
        .setRequired(false)
        .addChoices(...MONSTERS.map((m) => ({ name: `${m.name} (${m.levelRange})`, value: m.id }))),
    ),
  new SlashCommandBuilder()
    .setName('던전')
    .setDescription('파티 던전 모집방 UI를 생성하거나 선택합니다.')
    .addStringOption((opt) =>
      opt
        .setName('이름')
        .setDescription('비워두면 던전 목록 메뉴가 열립니다.')
        .setRequired(false)
        .addChoices(...DUNGEONS.map((d) => ({ name: `${d.name} (${d.levelRange})`, value: d.id }))),
    ),
  new SlashCommandBuilder()
    .setName('휴식')
    .setDescription('체력과 기력을 모두 회복합니다.'),
  new SlashCommandBuilder()
    .setName('출석')
    .setDescription('일일 골드와 물약 보상을 받습니다.'),
  new SlashCommandBuilder()
    .setName('랭킹')
    .setDescription('서버 내 모험가 레벨·전투력 상위 10명을 확인합니다.'),
  new SlashCommandBuilder()
    .setName('도움말')
    .setDescription('모든 슬래시 명령어를 안내합니다.'),
].map((cmd) => cmd.toJSON());

if (!process.env.DISCORD_TOKEN || !process.env.DISCORD_CLIENT_ID) {
  console.error('DISCORD_TOKEN 및 DISCORD_CLIENT_ID 환경 변수가 필요합니다.');
  process.exit(1);
}

const rest = new REST({ version: '10' }).setToken(process.env.DISCORD_TOKEN);
const route = process.env.DISCORD_GUILD_ID
  ? Routes.applicationGuildCommands(process.env.DISCORD_CLIENT_ID, process.env.DISCORD_GUILD_ID)
  : Routes.applicationCommands(process.env.DISCORD_CLIENT_ID);

await rest.put(route, { body: commands });
console.log(
  `슬래시 명령어 ${commands.length}개 등록 완료 (${process.env.DISCORD_GUILD_ID ? '길드 즉시 반영' : '글로벌 등록'})`,
);
