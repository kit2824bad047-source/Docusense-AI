import { useEffect, useRef, useState } from 'react';
import {
  Bot,
  Check,
  Copy,
  Info,
  LoaderCircle,
  ThumbsDown,
  ThumbsUp,
  User,
} from 'lucide-react';
import MessageContent from './MessageContent';
import SourceCitations from './SourceCitations';

function formatTime(value) {
  if (!value) return '';
  try {
    return new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' }).format(new Date(value));
  } catch {
    return '';
  }
}

function getStreamingStatus(message) {
  if (message.streaming_phase === 'writing') return 'Writing answer…';
  if (message.streaming_phase === 'sources') {
    const count = message.sources?.length || 0;
    return `Found ${count} source${count === 1 ? '' : 's'}`;
  }
  return 'Searching your documents…';
}

function TypingIndicator() {
  return (
    <div className="flex items-center gap-3 py-1" aria-hidden="true">
      <span className="inline-flex items-center gap-1">
        <span className="typing-dot h-2 w-2 rounded-full bg-indigo-500/80" />
        <span className="typing-dot h-2 w-2 rounded-full bg-indigo-500/80" />
        <span className="typing-dot h-2 w-2 rounded-full bg-indigo-500/80" />
      </span>
      <LoaderCircle className="h-3.5 w-3.5 animate-spin text-indigo-500" />
    </div>
  );
}

function UserMessage({ message }) {
  const time = formatTime(message.created_at);
  return (
    <article className="animate-slide-right flex justify-end gap-2.5" aria-label="Your message">
      <div className="flex max-w-[min(80%,640px)] min-w-0 flex-col items-end gap-1">
        <div className="bubble-user max-w-full bg-gradient-to-br from-indigo-600 to-violet-600 px-4 py-3 text-sm leading-relaxed text-white shadow-sm shadow-indigo-500/20">
          <p className="whitespace-pre-wrap break-words [overflow-wrap:anywhere]">{message.content}</p>
        </div>
        {time && (
          <span className="px-1 text-[11px] text-slate-600 dark:text-slate-300">{time}</span>
        )}
      </div>
      <div
        aria-hidden="true"
        className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-slate-200/80 text-slate-700 ring-2 ring-white dark:bg-slate-700 dark:text-slate-200 dark:ring-slate-900"
      >
        <User className="h-3.5 w-3.5" />
      </div>
    </article>
  );
}

function AssistantMessage({
  message,
  onCitationClick,
  expandedSources,
  onToggleSource,
  onToggleAllSources,
  highlightedSourceKey,
  onFeedback,
}) {
  const [copied, setCopied] = useState(false);
  const [feedback, setFeedback] = useState('');
  const copyTimer = useRef(null);
  const time = formatTime(message.created_at);
  const isWaiting = Boolean(message.streaming && !message.content);
  const status = getStreamingStatus(message);

  useEffect(() => () => clearTimeout(copyTimer.current), []);

  async function handleCopy() {
    if (!message.content) return;
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      onFeedback('success', 'Copied response to clipboard.');
      clearTimeout(copyTimer.current);
      copyTimer.current = setTimeout(() => setCopied(false), 1800);
    } catch {
      onFeedback('error', 'Could not copy the response. Check clipboard permissions and try again.');
    }
  }

  function handleFeedback(value) {
    setFeedback((current) => current === value ? '' : value);
    onFeedback('success', 'Thanks for the feedback');
  }

  return (
    <article className="group animate-slide-left flex min-w-0 items-start gap-2.5" aria-label="Assistant message">
      <div
        aria-hidden="true"
        className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-indigo-500/15 to-violet-500/20 text-indigo-600 ring-2 ring-indigo-500/15 dark:from-indigo-500/25 dark:to-violet-500/20 dark:text-indigo-300 dark:ring-indigo-400/20"
      >
        <Bot className="h-3.5 w-3.5" />
      </div>

      <div className="min-w-0 max-w-[min(90%,760px)] flex-1">
        <div className="bubble-assistant min-w-0 max-w-full border border-slate-200/80 bg-white px-4 py-3.5 shadow-xs dark:border-slate-800/80 dark:bg-slate-900/90">
          <div className="mb-3 flex min-w-0 items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2">
              <span className="shrink-0 text-xs font-semibold text-slate-900 dark:text-white">DocuSense AI</span>
              {time && !message.streaming && (
                <span className="text-[11px] text-slate-600 dark:text-slate-300">{time}</span>
              )}
              {message.streaming && (
                <span
                  role="status"
                  aria-live="polite"
                  className="inline-flex min-w-0 items-center gap-1.5 rounded-full bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300"
                >
                  <span className="typing-dot h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-500" />
                  <span className="truncate">{status}</span>
                </span>
              )}
            </div>
            {message.streaming && message.content && (
              <span
                title="Citations are validated when generation completes."
                aria-label="Citations are validated when generation completes"
                className="inline-flex shrink-0 text-slate-500 dark:text-slate-300"
              >
                <Info className="h-4 w-4" />
              </span>
            )}
          </div>

          {isWaiting
            ? <TypingIndicator />
            : <MessageContent
                content={message.content}
                sources={message.sources}
                onSourceClick={(source) => onCitationClick(source, message.message_id)}
                streaming={Boolean(message.streaming)}
              />
          }

          <SourceCitations
            messageId={message.message_id}
            sources={message.sources}
            expandedMap={expandedSources}
            onToggleSource={onToggleSource}
            onToggleAll={onToggleAllSources}
            highlightedKey={highlightedSourceKey}
          />

          {!message.streaming && message.content && (
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2.5 opacity-100 transition-opacity md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 dark:border-slate-800/80">
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={handleCopy}
                  aria-label={copied ? 'Response copied' : 'Copy response'}
                  className="inline-flex min-h-8 items-center gap-1.5 rounded-lg px-2 py-1 text-[11px] font-medium text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-indigo-500 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-white cursor-pointer"
                >
                  {copied
                    ? <><Check className="h-3.5 w-3.5 text-emerald-500" /><span className="text-emerald-700 dark:text-emerald-300">Copied</span></>
                    : <><Copy className="h-3.5 w-3.5" /><span>Copy</span></>
                  }
                </button>
                <span className="hidden text-[11px] text-slate-600 dark:text-slate-300 sm:inline">
                  Feedback stays on this device
                </span>
              </div>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => handleFeedback('up')}
                  aria-label="Helpful response (local only)"
                  aria-pressed={feedback === 'up'}
                  title="Helpful · local only"
                  className={`inline-flex h-8 w-8 items-center justify-center rounded-lg transition-colors hover:bg-emerald-50 focus-visible:outline-indigo-500 dark:hover:bg-emerald-950/50 cursor-pointer ${
                    feedback === 'up' ? 'text-emerald-600 dark:text-emerald-400' : 'text-slate-500 dark:text-slate-300'
                  }`}
                >
                  <ThumbsUp className="h-4 w-4" />
                </button>
                <button
                  type="button"
                  onClick={() => handleFeedback('down')}
                  aria-label="Not helpful response (local only)"
                  aria-pressed={feedback === 'down'}
                  title="Not helpful · local only"
                  className={`inline-flex h-8 w-8 items-center justify-center rounded-lg transition-colors hover:bg-rose-50 focus-visible:outline-indigo-500 dark:hover:bg-rose-950/50 cursor-pointer ${
                    feedback === 'down' ? 'text-rose-600 dark:text-rose-400' : 'text-slate-500 dark:text-slate-300'
                  }`}
                >
                  <ThumbsDown className="h-4 w-4" />
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </article>
  );
}

export default function ChatMessage({
  message,
  onCitationClick,
  expandedSources,
  onToggleSource,
  onToggleAllSources,
  highlightedSourceKey,
  onFeedback,
}) {
  if (message.role === 'user') return <UserMessage message={message} />;

  return (
    <AssistantMessage
      message={message}
      onCitationClick={onCitationClick}
      expandedSources={expandedSources}
      onToggleSource={onToggleSource}
      onToggleAllSources={onToggleAllSources}
      highlightedSourceKey={highlightedSourceKey}
      onFeedback={onFeedback}
    />
  );
}
