import { useEffect, useState } from 'react';
import { Check, PartyPopper, X } from 'lucide-react';
import Card from '../common/Card';
import { readOnboardingState, setOnboardingFlag } from '../../utils/onboarding';

export default function OnboardingChecklist({ documents, indexedCount, loading, accountId }) {
  const [flags, setFlags] = useState(() => readOnboardingState(accountId));
  const started = flags.started;
  const steps = [
    documents.length > 0,
    indexedCount > 0,
    flags.firstChatMessageSent,
  ];
  const complete = flags.completed || steps.every(Boolean);
  const completedSteps = complete ? steps.length : steps.filter(Boolean).length;

  useEffect(() => {
    setFlags(readOnboardingState(accountId));
  }, [accountId]);

  useEffect(() => {
    if (!loading && documents.length === 0 && !flags.started) {
      setOnboardingFlag('started', accountId);
      setFlags(readOnboardingState(accountId));
    }
  }, [accountId, documents.length, flags.started, loading]);

  useEffect(() => {
    if (steps.every(Boolean) && !flags.completed) {
      setOnboardingFlag('completed', accountId);
      setFlags(readOnboardingState(accountId));
    }
  }, [accountId, flags.completed, steps[0], steps[1], steps[2]]);

  if (loading || !started || flags.dismissed) return null;

  const checklist = [
    'Upload a document',
    'Wait until it’s ready',
    'Ask your first question',
  ];

  return (
    <Card className="mb-6 overflow-hidden border-indigo-200/80 bg-gradient-to-br from-white to-indigo-50/70 p-4 dark:border-indigo-900/60 dark:from-slate-900 dark:to-indigo-950/30 sm:p-5">
      <div className="flex items-start gap-4">
        <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-indigo-100 text-sm font-bold text-indigo-800 dark:bg-indigo-900/70 dark:text-indigo-200" aria-label={`${completedSteps} of 3 steps complete`}>
          {complete ? <PartyPopper className="h-5 w-5" aria-hidden="true" /> : `${completedSteps}/3`}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900 dark:text-white">
                {complete ? 'You’re all set!' : 'Your first document, step by step'}
              </h2>
              <p className="mt-1 text-xs leading-relaxed text-slate-600 dark:text-slate-300">
                {complete ? 'Your first document is ready, and you’ve asked a question.' : 'A quick checklist to get your first answer.'}
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                setOnboardingFlag('dismissed', accountId);
                setFlags(readOnboardingState(accountId));
              }}
              aria-label="Dismiss onboarding checklist"
              className="rounded-lg p-1.5 text-slate-500 transition-colors hover:bg-white/80 hover:text-slate-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-indigo-500 dark:hover:bg-slate-800 dark:hover:text-white"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
          <div
            className="mt-3 h-2 overflow-hidden rounded-full bg-indigo-100 dark:bg-slate-800"
            role="progressbar"
            aria-label="Onboarding progress"
            aria-valuemin={0}
            aria-valuemax={3}
            aria-valuenow={completedSteps}
          >
            <div
              className="h-full rounded-full bg-gradient-to-r from-indigo-600 to-violet-500 transition-[width] duration-500 ease-out"
              style={{ width: `${(completedSteps / 3) * 100}%` }}
            />
          </div>
          <ol className="mt-3 grid gap-2 sm:grid-cols-3">
            {checklist.map((label, index) => {
              const isComplete = complete || steps[index];
              return (
                <li key={label} className={`flex items-center gap-2 text-xs ${isComplete ? 'font-medium text-indigo-800 dark:text-indigo-200' : 'text-slate-600 dark:text-slate-300'}`}>
                  <span className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border ${isComplete ? 'border-indigo-600 bg-indigo-600 text-white' : 'border-slate-300 text-transparent dark:border-slate-600'}`}>
                    <Check className="h-3 w-3" aria-hidden="true" />
                  </span>
                  {label}
                </li>
              );
            })}
          </ol>
        </div>
      </div>
    </Card>
  );
}
