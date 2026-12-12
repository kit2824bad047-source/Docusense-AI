import { useEffect, useRef, useState } from 'react';
import { Check, Copy } from 'lucide-react';

/* ─── Code block ─────────────────────────────────────────────────────────── */
function CodeBlock({ language, code }) {
  const [copied, setCopied] = useState(false);
  const [copyFailed, setCopyFailed] = useState(false);
  const copyTimer = useRef(null);

  useEffect(() => () => clearTimeout(copyTimer.current), []);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopyFailed(false);
      setCopied(true);
      clearTimeout(copyTimer.current);
      copyTimer.current = setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopyFailed(true);
    }
  }

  return (
    <div className="my-3.5 w-full max-w-full overflow-hidden rounded-xl border border-slate-700/80 bg-slate-950 shadow-sm">
      {/* Header bar */}
      <div className="flex items-center justify-between border-b border-slate-800 bg-slate-900/90 px-4 py-2">
        <span className="font-mono text-[11px] font-semibold uppercase tracking-widest text-slate-300">
          {language || 'text'}
        </span>
        <button
          type="button"
          onClick={handleCopy}
          aria-label={copyFailed ? 'Copy failed for code block' : 'Copy code block'}
          className="inline-flex min-h-8 items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium text-slate-300 transition-colors hover:bg-slate-800 hover:text-white focus-visible:outline-indigo-400 cursor-pointer"
        >
          {copyFailed
            ? <span className="text-rose-300">Copy failed</span>
            : copied
            ? <><Check className="h-3 w-3 text-emerald-400" /><span className="text-emerald-400">Copied</span></>
            : <><Copy className="h-3 w-3" />Copy</>
          }
        </button>
      </div>
      <pre className="custom-scrollbar max-w-full overflow-x-auto whitespace-pre px-4 py-3.5 font-mono text-[13px] leading-relaxed text-slate-100">
        <code>{code}</code>
      </pre>
    </div>
  );
}

/* ─── Inline formatting ──────────────────────────────────────────────────── */
function renderInline(text, sourceMap, onSourceClick, keyPrefix) {
  const parts = text.split(/(\[S\d+\]|`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)/g);
  return parts.map((token, idx) => {
    if (!token) return null;
    const k = `${keyPrefix}-${idx}`;

    if (/^\[S\d+\]$/.test(token)) {
      const source = sourceMap.get(token.slice(1, -1));
      if (source) {
        const pageLabel = source.page_references?.length
          ? ` · Pages ${source.page_references.join(', ')}`
          : '';
        return (
          <button
            key={k}
            type="button"
            onClick={() => onSourceClick(source)}
            aria-describedby={`citation-preview-${keyPrefix}-${idx}`}
            aria-label={`Open source ${source.source_id}: ${source.filename}${pageLabel}`}
            className="group/citation relative mx-0.5 inline-flex -translate-y-0.5 items-center rounded-md border border-indigo-200/80 bg-indigo-50 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-indigo-700 transition-all hover:border-indigo-400 hover:bg-indigo-100 hover:shadow-sm focus-visible:outline-indigo-500 dark:border-indigo-800/60 dark:bg-indigo-950/70 dark:text-indigo-300 dark:hover:border-indigo-600 dark:hover:bg-indigo-900/60 cursor-pointer"
          >
            {token}
            <span
              id={`citation-preview-${keyPrefix}-${idx}`}
              role="tooltip"
              className="pointer-events-none absolute bottom-full left-auto right-0 z-50 mb-2 w-max max-w-56 translate-y-1 truncate rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-sans text-[11px] font-medium text-slate-700 opacity-0 shadow-lg transition-all group-hover/citation:translate-y-0 group-hover/citation:opacity-100 group-focus-visible/citation:translate-y-0 group-focus-visible/citation:opacity-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
            >
              {source.filename}{pageLabel}
            </span>
          </button>
        );
      }
      return <span key={k}>{token}</span>;
    }

    if (token.startsWith('`') && token.endsWith('`') && token.length >= 3) {
      return (
        <code key={k} className="rounded-md bg-slate-100/80 px-1.5 py-0.5 font-mono text-[0.84em] font-medium text-indigo-700 dark:bg-slate-800 dark:text-indigo-300">
          {token.slice(1, -1)}
        </code>
      );
    }

    if (token.startsWith('**') && token.endsWith('**') && token.length > 4) {
      return (
        <strong key={k} className="font-semibold text-slate-900 dark:text-white">
          {renderInline(token.slice(2, -2), sourceMap, onSourceClick, `${k}-b`)}
        </strong>
      );
    }

    if (token.startsWith('*') && token.endsWith('*') && token.length > 2) {
      return (
        <em key={k} className="italic">
          {renderInline(token.slice(1, -1), sourceMap, onSourceClick, `${k}-i`)}
        </em>
      );
    }

    return <span key={k}>{token}</span>;
  });
}

/* ─── Block rendering ────────────────────────────────────────────────────── */
function renderBlocks(text, sourceMap, onSourceClick, streaming, blockKey) {
  const lines   = text.split('\n');
  const output  = [];
  let i = 0;

  while (i < lines.length) {
    const line    = lines[i];
    const trimmed = line.trim();

    if (!trimmed) { i++; continue; }

    if (line.includes('|') && i + 1 < lines.length && isTableDivider(lines[i + 1])) {
      const headers = splitTableRow(line);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].trim() && lines[i].includes('|')) {
        rows.push(splitTableRow(lines[i]));
        i++;
      }
      output.push(
        <div
          key={`${blockKey}-table${i}`}
          role="region"
          aria-label="Scrollable answer table"
          tabIndex={0}
          className="custom-scrollbar my-3 max-w-full overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-700"
        >
          <table className="w-max min-w-full border-collapse text-left text-xs">
            <thead className="bg-slate-100 dark:bg-slate-800">
              <tr>
                {headers.map((cell, index) => (
                  <th key={index} scope="col" className="whitespace-nowrap px-3 py-2 font-semibold text-slate-800 dark:text-slate-100">
                    {renderInline(cell, sourceMap, onSourceClick, `${blockKey}-th${index}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-700">
              {rows.map((row, rowIndex) => (
                <tr key={rowIndex} className="bg-white dark:bg-slate-900">
                  {headers.map((_, cellIndex) => (
                    <td key={cellIndex} className="px-3 py-2 text-slate-700 dark:text-slate-300">
                      {renderInline(row[cellIndex] || '', sourceMap, onSourceClick, `${blockKey}-td${rowIndex}-${cellIndex}`)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    /* Headings */
    const hMatch = trimmed.match(/^(#{1,3})\s+(.+)$/);
    if (hMatch) {
      const level = hMatch[1].length;
      const cls   = level === 1
        ? 'mt-4 mb-1.5 text-base font-bold text-slate-900 dark:text-white'
        : level === 2
          ? 'mt-3.5 mb-1 text-sm font-bold text-slate-900 dark:text-white'
          : 'mt-3 mb-1 text-sm font-semibold text-slate-800 dark:text-slate-100';
      output.push(
        <h4 key={`${blockKey}-h${i}`} className={cls}>
          {renderInline(hMatch[2], sourceMap, onSourceClick, `${blockKey}-h${i}`)}
        </h4>
      );
      i++; continue;
    }

    /* Unordered list */
    if (/^[-*]\s+/.test(trimmed)) {
      const items = [];
      while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^[-*]\s+/, ''));
        i++;
      }
      output.push(
        <ul key={`${blockKey}-ul${i}`} className="my-2 space-y-1 pl-5 list-disc marker:text-indigo-400">
          {items.map((item, j) => (
            <li key={j} className="leading-relaxed">
              {renderInline(item, sourceMap, onSourceClick, `${blockKey}-ul${i}-${j}`)}
            </li>
          ))}
        </ul>
      );
      continue;
    }

    /* Ordered list */
    if (/^\d+\.\s+/.test(trimmed)) {
      const items = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^\d+\.\s+/, ''));
        i++;
      }
      output.push(
        <ol key={`${blockKey}-ol${i}`} className="my-2 space-y-1 pl-5 list-decimal marker:text-indigo-400">
          {items.map((item, j) => (
            <li key={j} className="leading-relaxed">
              {renderInline(item, sourceMap, onSourceClick, `${blockKey}-ol${i}-${j}`)}
            </li>
          ))}
        </ol>
      );
      continue;
    }

    /* Blockquote */
    if (trimmed.startsWith('> ')) {
      const qLines = [];
      while (i < lines.length && lines[i].trim().startsWith('> ')) {
        qLines.push(lines[i].trim().slice(2));
        i++;
      }
      output.push(
        <blockquote key={`${blockKey}-q${i}`} className="my-2.5 border-l-2 border-indigo-400/70 pl-3.5 italic text-slate-500 dark:border-indigo-500/60 dark:text-slate-400">
          {renderInline(qLines.join(' '), sourceMap, onSourceClick, `${blockKey}-q${i}`)}
        </blockquote>
      );
      continue;
    }

    /* Paragraph */
    const pLines = [];
    while (
      i < lines.length &&
      lines[i].trim() !== '' &&
      !/^#{1,3}\s+/.test(lines[i].trim()) &&
      !/^[-*]\s+/.test(lines[i].trim()) &&
      !/^\d+\.\s+/.test(lines[i].trim()) &&
      !lines[i].trim().startsWith('> ')
    ) {
      pLines.push(lines[i]);
      i++;
    }

    const isLast = i >= lines.length;
    output.push(
      <p key={`${blockKey}-p${i}`} className="my-1.5 whitespace-pre-wrap leading-relaxed first:mt-0 last:mb-0">
        {renderInline(pLines.join('\n'), sourceMap, onSourceClick, `${blockKey}-p${i}`)}
        {streaming && isLast && <span className="stream-cursor" aria-hidden="true" />}
      </p>
    );
  }

  return output;
}

function splitTableRow(row) {
  return row.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((cell) => cell.trim());
}

function isTableDivider(line) {
  const cells = splitTableRow(line);
  return cells.length > 1 && cells.every((cell) => /^:?-{3,}:?$/.test(cell));
}

/* ─── Main export ─────────────────────────────────────────────────────────── */
export default function MessageContent({ content, sources = [], onSourceClick, streaming = false }) {
  const sourceMap = new Map((sources || []).map((s) => [s.source_id, s]));

  /* Split on fenced code blocks */
  const segments = (content || '').split(/(```[\s\S]*?(?:```|$))/g).filter(Boolean);

  return (
    <div className="message-prose min-w-0 max-w-full [overflow-wrap:anywhere]">
      {segments.map((seg, idx) => {
        if (seg.startsWith('```')) {
          const lines    = seg.slice(3).replace(/```$/, '').split('\n');
          const language = (lines[0] || '').trim();
          const code     = lines.slice(1).join('\n');
          return <CodeBlock key={`code-${idx}`} language={language} code={code} />;
        }

        const isFinalText = idx === segments.length - 1;
        return (
          <div key={`text-${idx}`}>
            {renderBlocks(seg, sourceMap, onSourceClick, streaming && isFinalText, `seg-${idx}`)}
          </div>
        );
      })}
    </div>
  );
}
