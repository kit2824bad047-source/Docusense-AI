import { useState } from 'react';
import { Check, ChevronDown, ChevronRight, Copy, FileText } from 'lucide-react';
import Badge from '../common/Badge';

export default function SourceCitations({
  messageId,
  sources = [],
  expandedMap = {},
  onToggleSource,
  onToggleAll,
  highlightedKey = '',
}) {
  const [copiedId, setCopiedId] = useState(null);
  const [copyErrorId, setCopyErrorId] = useState(null);

  if (!sources.length) return null;

  const allExpanded = sources.every((s) => Boolean(expandedMap[`${messageId}:${s.source_id}`]));

  async function handleCopyExcerpt(e, source) {
    e.stopPropagation();
    try {
      await navigator.clipboard.writeText(source.relevant_text || '');
      setCopyErrorId(null);
      setCopiedId(source.source_id);
      setTimeout(() => setCopiedId(null), 1600);
    } catch {
      setCopyErrorId(source.source_id);
    }
  }

  return (
    <div className="mt-4 border-t border-slate-200/70 pt-4 dark:border-slate-800/70">
      {/* Header row */}
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-widest text-slate-600 dark:text-slate-300">
            Sources · {sources.length}
          </span>
        </div>
        <button
          type="button"
          onClick={() => onToggleAll(messageId, sources, !allExpanded)}
          className="text-[11px] font-medium text-indigo-500 transition-colors hover:text-indigo-400 dark:text-indigo-400 dark:hover:text-indigo-300 cursor-pointer"
        >
          {allExpanded ? 'Collapse all' : 'Expand all'}
        </button>
      </div>

      <div className="space-y-2">
        {sources.map((source) => {
          const key         = `${messageId}:${source.source_id}`;
          const isExpanded  = Boolean(expandedMap[key]);
          const isHighlight = highlightedKey === key;

          return (
            <div
              key={source.source_id}
              id={`source-${messageId}-${source.source_id}`}
              className={`scroll-mt-24 overflow-hidden rounded-xl border transition-all duration-200 ${
                isHighlight
                  ? 'source-highlighted border-indigo-400/80 bg-indigo-50/60 ring-2 ring-indigo-500/15 dark:border-indigo-600/70 dark:bg-indigo-950/30'
                  : isExpanded
                    ? 'border-indigo-200/80 bg-slate-50/80 dark:border-indigo-900/60 dark:bg-slate-900/70'
                    : 'border-slate-200/80 bg-slate-50/40 hover:border-slate-300/80 hover:bg-slate-50/70 dark:border-slate-800 dark:bg-slate-950/40 dark:hover:border-slate-700/80'
              }`}
            >
              {/* Collapsed header */}
              <button
                type="button"
                onClick={() => onToggleSource(key)}
                aria-expanded={isExpanded}
                aria-label={`${isExpanded ? 'Collapse' : 'Expand'} source ${source.source_id}: ${source.filename}`}
                title={`${source.filename}${source.page_references?.length ? ` · Pages ${source.page_references.join(', ')}` : ''}`}
                className="flex w-full items-center gap-3 px-3 py-2.5 text-left cursor-pointer"
              >
                {/* Source badge + file info */}
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded-md border border-indigo-200/70 bg-indigo-50 px-1.5 py-0.5 font-mono text-[11px] font-bold text-indigo-700 dark:border-indigo-800/60 dark:bg-indigo-950/60 dark:text-indigo-300">
                      {source.source_id}
                    </span>
                    <span className="inline-flex min-w-0 items-center gap-1 text-xs font-semibold text-slate-700 dark:text-slate-200">
                      <FileText className="h-3.5 w-3.5 shrink-0 text-indigo-400" />
                      <span className="truncate">{source.filename}</span>
                    </span>
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-x-2.5 gap-y-1">
                    <span className="text-[11px] text-slate-600 dark:text-slate-300">
                      Section {source.chunk_index + 1}
                    </span>
                    {source.section_title && (
                      <>
                        <span className="text-[11px] text-slate-500 dark:text-slate-400">·</span>
                        <span className="max-w-40 truncate text-[11px] text-slate-600 dark:text-slate-300">
                          {source.section_title}
                        </span>
                      </>
                    )}
                    <span className="text-[11px] text-slate-500 dark:text-slate-400">·</span>
                    <span className="text-[11px] text-slate-600 dark:text-slate-300">
                      {source.page_references?.length
                        ? `Pages ${source.page_references.join(', ')}`
                        : 'Page details unavailable'}
                    </span>
                  </div>
                </div>

                <span className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-lg transition-colors hover:bg-slate-200/60 dark:hover:bg-slate-700 ${isExpanded ? 'text-indigo-500' : 'text-slate-400'}`}>
                  {isExpanded
                    ? <ChevronDown className="h-3.5 w-3.5" />
                    : <ChevronRight className="h-3.5 w-3.5" />
                  }
                </span>
              </button>

              {/* Expanded excerpt */}
              <div
                aria-hidden={!isExpanded}
                inert={!isExpanded}
                className={`grid transition-[grid-template-rows,opacity] duration-300 ease-in-out ${
                  isExpanded ? 'grid-rows-[1fr] opacity-100' : 'grid-rows-[0fr] opacity-0'
                }`}
              >
                <div className="min-h-0 overflow-hidden">
                  <div className="border-t border-slate-200/70 bg-white/80 px-3.5 py-3 dark:border-slate-800/70 dark:bg-slate-950/60">
                  <div className="mb-2 flex flex-wrap items-center justify-end gap-2">
                    <button
                      type="button"
                      onClick={(e) => handleCopyExcerpt(e, source)}
                      aria-label={`Copy excerpt from ${source.filename}`}
                      className="inline-flex min-h-8 items-center gap-1 rounded-lg border border-slate-200/80 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700 cursor-pointer"
                    >
                      {copyErrorId === source.source_id
                        ? <span className="text-rose-600 dark:text-rose-400">Copy failed</span>
                        : copiedId === source.source_id
                        ? <><Check className="h-3 w-3 text-emerald-500" /><span className="text-emerald-600 dark:text-emerald-400">Copied</span></>
                        : <><Copy className="h-3 w-3" />Copy excerpt</>
                      }
                    </button>
                  </div>
                  <div className="custom-scrollbar max-h-48 overflow-y-auto rounded-xl border border-slate-200/60 bg-slate-50/60 p-3 text-xs leading-relaxed text-slate-700 dark:border-slate-800/60 dark:bg-slate-900/60 dark:text-slate-300">
                    <p className="whitespace-pre-wrap">{source.relevant_text}</p>
                  </div>
                  </div>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
