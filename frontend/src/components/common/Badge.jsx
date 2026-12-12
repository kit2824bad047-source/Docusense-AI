const TONE_CLASSES = {
  neutral:
    'bg-slate-100 text-slate-700 border-slate-200/80 dark:bg-slate-800/80 dark:text-slate-300 dark:border-slate-700/70',
  brand:
    'bg-indigo-50 text-indigo-700 border-indigo-200/70 dark:bg-indigo-950/60 dark:text-indigo-300 dark:border-indigo-800/60',
  success:
    'bg-emerald-50 text-emerald-700 border-emerald-200/70 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800/50',
  warning:
    'bg-amber-50 text-amber-700 border-amber-200/70 dark:bg-amber-950/50 dark:text-amber-300 dark:border-amber-800/50',
  error:
    'bg-rose-50 text-rose-700 border-rose-200/70 dark:bg-rose-950/50 dark:text-rose-300 dark:border-rose-800/50',
};

const DOT_CLASSES = {
  neutral: 'bg-slate-500',
  brand:   'bg-indigo-500',
  success: 'bg-emerald-500',
  warning: 'bg-amber-500',
  error:   'bg-rose-500',
};

export default function Badge({ children, tone = 'neutral', dot = false, className = '', ...props }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium leading-none select-none ${TONE_CLASSES[tone] ?? TONE_CLASSES.neutral} ${className}`}
      {...props}
    >
      {dot && (
        <span className="relative flex h-1.5 w-1.5 shrink-0">
          <span
            className={`absolute inline-flex h-full w-full animate-ping rounded-full opacity-55 ${DOT_CLASSES[tone] ?? DOT_CLASSES.neutral}`}
          />
          <span
            className={`relative inline-flex h-1.5 w-1.5 rounded-full ${DOT_CLASSES[tone] ?? DOT_CLASSES.neutral}`}
          />
        </span>
      )}
      {children}
    </span>
  );
}
