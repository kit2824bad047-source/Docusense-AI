import { useEffect, useState } from 'react';
import { FileText, MoreHorizontal, Send, Sparkles } from 'lucide-react';

const QUESTION = 'What is the notice period for resignation?';
const ANSWER_PARTS = [
  { text: 'The notice period is ', bold: false },
  { text: '60 calendar days', bold: true },
  { text: ' before resignation.', bold: false },
];
const ANSWER_LENGTH = ANSWER_PARTS.reduce((length, part) => length + part.text.length, 0);

function renderAnswer(length) {
  let remaining = length;
  return ANSWER_PARTS.map((part) => {
    const visible = part.text.slice(0, Math.max(0, Math.min(part.text.length, remaining)));
    remaining -= visible.length;
    if (!visible) return null;
    return part.bold
      ? <strong key={part.text} className="font-bold text-slate-900 dark:text-white">{visible}</strong>
      : <span key={part.text}>{visible}</span>;
  });
}

export default function HeroDemo() {
  const [reducedMotion, setReducedMotion] = useState(
    () => typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  );
  const [phase, setPhase] = useState(reducedMotion ? 'source' : 'typing');
  const [typedQuestion, setTypedQuestion] = useState(reducedMotion ? QUESTION : '');
  const [answerLength, setAnswerLength] = useState(reducedMotion ? ANSWER_LENGTH : 0);

  useEffect(() => {
    const preference = window.matchMedia('(prefers-reduced-motion: reduce)');
    const updatePreference = (event) => {
      setReducedMotion(event.matches);
      if (event.matches) {
        setPhase('source');
        setTypedQuestion(QUESTION);
        setAnswerLength(ANSWER_LENGTH);
      }
    };

    preference.addEventListener('change', updatePreference);
    return () => preference.removeEventListener('change', updatePreference);
  }, []);

  useEffect(() => {
    if (reducedMotion) {
      setPhase('source');
      setTypedQuestion(QUESTION);
      setAnswerLength(ANSWER_LENGTH);
      return undefined;
    }

    const timers = [];
    const later = (callback, delay) => {
      timers.push(window.setTimeout(callback, delay));
    };
    const reset = () => {
      setPhase('typing');
      setTypedQuestion('');
      setAnswerLength(0);
      later(typeNext, 250);
    };
    let questionIndex = 0;
    let answerIndex = 0;

    const typeNext = () => {
      questionIndex += 1;
      setTypedQuestion(QUESTION.slice(0, questionIndex));
      if (questionIndex < QUESTION.length) {
        later(typeNext, 34);
      } else {
        later(() => {
          setPhase('searching');
          later(() => {
            setPhase('answering');
            streamNext();
          }, 1300);
        }, 260);
      }
    };
    const streamNext = () => {
      answerIndex = Math.min(ANSWER_LENGTH, answerIndex + 6);
      setAnswerLength(answerIndex);
      if (answerIndex < ANSWER_LENGTH) {
        later(streamNext, 95);
      } else {
        later(() => {
          setPhase('citation');
          later(() => {
            setPhase('source');
            later(reset, 5000);
          }, 380);
        }, 180);
      }
    };

    later(typeNext, 450);
    return () => timers.forEach(window.clearTimeout);
  }, [reducedMotion]);

  return (
    <div aria-hidden="true" className="hero-demo-float relative mx-auto w-full max-w-4xl">
      <div className="demo-glow pointer-events-none absolute -inset-5 rounded-[2.5rem] bg-gradient-to-r from-indigo-500/20 via-violet-500/20 to-sky-400/20 blur-2xl dark:from-indigo-500/10 dark:via-violet-500/10 dark:to-sky-400/10" />
      <div className="relative overflow-hidden rounded-3xl border border-slate-200/80 bg-white/95 shadow-2xl shadow-indigo-950/10 ring-1 ring-white/80 dark:border-slate-700/80 dark:bg-slate-900/95 dark:ring-slate-700/50">
        <div className="flex items-center justify-between border-b border-slate-200/80 px-4 py-3.5 dark:border-slate-800 sm:px-6">
          <div className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full bg-rose-400" />
            <span className="h-2.5 w-2.5 rounded-full bg-amber-400" />
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
          </div>
          <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-[11px] font-medium text-slate-600 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300 sm:text-xs">
            <FileText className="h-3.5 w-3.5 text-indigo-500" />
            <span>HR Policy 2026.pdf</span>
          </div>
          <MoreHorizontal className="h-5 w-5 text-slate-400" />
        </div>

        <div className="min-h-[320px] space-y-5 px-4 py-5 sm:min-h-[350px] sm:px-8 sm:py-7">
          {typedQuestion && (
            <div className="ml-auto flex max-w-[90%] justify-end sm:max-w-[76%]">
              <div className="rounded-2xl rounded-br-md bg-gradient-to-br from-indigo-600 to-violet-600 px-4 py-3 text-left text-sm leading-6 text-white shadow-md shadow-indigo-600/15">
                {typedQuestion}
                {phase === 'typing' && <span className="demo-cursor ml-0.5">|</span>}
              </div>
            </div>
          )}

          {phase !== 'typing' && typedQuestion && (
            <div className="flex items-start gap-3">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-500 text-white">
                <Sparkles className="h-4 w-4" />
              </div>
              <div className="min-w-0 flex-1 pt-0.5">
                {phase === 'searching' ? (
                  <div className="flex items-center gap-2 text-sm text-slate-500 dark:text-slate-400">
                    <span className="flex gap-1">
                      <i className="demo-typing-dot" />
                      <i className="demo-typing-dot" />
                      <i className="demo-typing-dot" />
                    </span>
                    <span>Searching your documents…</span>
                  </div>
                ) : (
                  <>
                    <p className="text-sm leading-7 text-slate-700 dark:text-slate-300">
                      {renderAnswer(answerLength)}
                      {phase === 'answering' && <span className="demo-cursor ml-0.5">|</span>}
                      {(phase === 'citation' || phase === 'source') && (
                        <span className="citation-pop ml-2 inline-flex translate-y-[-1px] items-center rounded-md border border-indigo-200 bg-indigo-50 px-1.5 py-0.5 align-middle text-[10px] font-bold text-indigo-700 dark:border-indigo-800 dark:bg-indigo-950/70 dark:text-indigo-300">
                          S1
                        </span>
                      )}
                    </p>
                    {phase === 'source' && (
                      <div className="source-slide-in mt-4 max-w-xl rounded-2xl border border-indigo-100 bg-indigo-50/70 p-3.5 dark:border-indigo-900/60 dark:bg-indigo-950/30 sm:p-4">
                        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] font-semibold text-indigo-700 dark:text-indigo-300 sm:text-xs">
                          <span>S1</span>
                          <span className="text-indigo-300 dark:text-indigo-700">·</span>
                          <span>HR Policy 2026.pdf</span>
                          <span className="text-indigo-300 dark:text-indigo-700">·</span>
                          <span>p.4</span>
                        </div>
                        <p className="mt-2 text-xs leading-5 text-slate-600 dark:text-slate-300 sm:text-sm">
                          “Employees must give <mark className="rounded bg-amber-200/80 px-0.5 text-slate-900 dark:bg-amber-300/30 dark:text-amber-100">60 calendar days’ written notice</mark> before resigning.”
                        </p>
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          )}
        </div>

        <div className="border-t border-slate-200/80 px-4 py-3 dark:border-slate-800 sm:px-6">
          <div className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-2.5 dark:border-slate-700 dark:bg-slate-800/80">
            <span className="flex-1 text-xs text-slate-600 sm:text-sm dark:text-slate-300">Ask a question about your files…</span>
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm shadow-indigo-600/20">
              <Send className="h-3.5 w-3.5" />
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
