import { useMemo, useState } from 'react';
import { Copy, Check, Download, FileCode } from 'lucide-react';
import { generateDiscordBotFiles } from '../engine/botCodeGenerator';
import type { CustomAdvancements } from '../types/rpg';

interface BotCodeExporterProps {
  customAdvancements: CustomAdvancements;
}

export function BotCodeExporter({ customAdvancements }: BotCodeExporterProps) {
  const files = useMemo(
    () => generateDiscordBotFiles(customAdvancements),
    [customAdvancements],
  );
  const [selectedPath, setSelectedPath] = useState(files[0].path);
  const [copiedPath, setCopiedPath] = useState<string | null>(null);

  const activeFile = files.find((f) => f.path === selectedPath) ?? files[0];

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(activeFile.content);
      setCopiedPath(activeFile.path);
      setTimeout(() => setCopiedPath(null), 1800);
    } catch {
      // Fallback ignored in restricted frames
    }
  };

  const handleDownload = () => {
    const blob = new Blob([activeFile.content], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = activeFile.path.split('/').pop() ?? 'file.js';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  return (
    <div className="h-full flex flex-col bg-[#313338] min-h-0">
      {/* Header */}
      <div className="px-6 py-4 border-b border-[#3f4147] shrink-0">
        <h2 className="text-xl font-semibold text-[#f2f3f5]">
          실행 가능한 discord.js v14 봇 소스 코드
        </h2>
        <p className="text-xs text-[#949ba4] mt-1">
          현재 시뮬레이터의 6직업, 전직 트리 수정 내용, 6종 스탯 공식, 7종 몬스터, 파티 던전이 모두 동기화된 Node.js 봇 프로젝트 파일입니다.
        </p>
        <div className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1 text-[11px] font-mono text-[#dbdee1]">
          <span>1. npm install</span>
          <span>2. .env.example → .env 복사 후 토큰 입력</span>
          <span>3. npm run register</span>
          <span>4. npm start</span>
        </div>
      </div>

      {/* File browser + code viewer */}
      <div className="flex-1 min-h-0 flex flex-col lg:flex-row">
        <div className="lg:w-72 shrink-0 bg-[#2b2d31] border-b lg:border-b-0 lg:border-r border-[#3f4147] p-3 overflow-y-auto space-y-1">
          <div className="px-2 py-1 text-[11px] font-semibold text-[#949ba4]">
            프로젝트 파일 ({files.length})
          </div>
          {files.map((f) => {
            const active = f.path === activeFile.path;
            return (
              <button
                key={f.path}
                type="button"
                onClick={() => setSelectedPath(f.path)}
                className={`w-full px-2.5 py-2 rounded text-left transition-colors cursor-pointer ${
                  active
                    ? 'bg-[#383a40] text-[#f2f3f5]'
                    : 'text-[#dbdee1] hover:bg-[#35373c]'
                }`}
              >
                <div className="flex items-center gap-2">
                  <FileCode className="w-3.5 h-3.5 text-[#949ba4] shrink-0" />
                  <span className="text-xs font-mono truncate">{f.path}</span>
                </div>
                <div className="text-[11px] text-[#949ba4] mt-0.5 pl-5 line-clamp-1">
                  {f.description}
                </div>
              </button>
            );
          })}
        </div>

        <div className="flex-1 min-w-0 min-h-0 flex flex-col bg-[#1e1f22]">
          <div className="px-4 py-2.5 bg-[#232428] border-b border-[#3f4147] flex items-center justify-between gap-3 shrink-0">
            <div className="min-w-0">
              <div className="text-xs font-mono text-[#f2f3f5] truncate">{activeFile.path}</div>
              <div className="text-[11px] text-[#949ba4] truncate">{activeFile.description}</div>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={handleCopy}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#383a40] hover:bg-[#404249] text-[#f2f3f5] text-xs font-medium whitespace-nowrap shrink-0 cursor-pointer transition-colors"
              >
                {copiedPath === activeFile.path ? (
                  <>
                    <Check className="w-3.5 h-3.5 text-[#23a559]" />
                    <span>복사됨</span>
                  </>
                ) : (
                  <>
                    <Copy className="w-3.5 h-3.5" />
                    <span>코드 복사</span>
                  </>
                )}
              </button>
              <button
                type="button"
                onClick={handleDownload}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#5865f2] hover:bg-[#4752c4] text-white text-xs font-medium whitespace-nowrap shrink-0 cursor-pointer transition-colors"
              >
                <Download className="w-3.5 h-3.5" />
                <span>다운로드</span>
              </button>
            </div>
          </div>
          <pre className="flex-1 overflow-auto p-4 text-xs font-mono text-[#dbdee1] leading-relaxed select-text">
            <code>{activeFile.content}</code>
          </pre>
        </div>
      </div>
    </div>
  );
}
