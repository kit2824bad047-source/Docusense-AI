import { AlertCircle } from 'lucide-react';

export default function AuthField({
  id,
  label,
  icon: Icon,
  type = 'text',
  value,
  onChange,
  onBlur,
  error,
  describedBy,
  trailing,
  autoFocus = false,
  ...inputProps
}) {
  const errorId = `${id}-error`;
  const descriptionIds = [error ? errorId : '', describedBy || ''].filter(Boolean).join(' ') || undefined;

  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1.5 block text-sm font-semibold text-slate-800 dark:text-slate-200">{label}</label>
      <div className="group relative">
        <Icon aria-hidden="true" className="pointer-events-none absolute left-3.5 top-1/2 h-4.5 w-4.5 -translate-y-1/2 text-slate-400 transition-colors group-focus-within:text-indigo-500" />
        <input
          {...inputProps}
          id={id}
          name={id}
          type={type}
          value={value}
          onChange={onChange}
          onBlur={onBlur}
          autoFocus={autoFocus}
          aria-invalid={Boolean(error)}
          aria-describedby={descriptionIds}
          className={`peer h-12 w-full rounded-xl border bg-white pl-11 pr-12 text-sm text-slate-900 outline-none transition placeholder:text-slate-500 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 disabled:cursor-not-allowed disabled:opacity-60 dark:bg-slate-950 dark:text-white ${
            error
              ? 'border-rose-400 focus:border-rose-500 focus:ring-rose-500/10 dark:border-rose-800'
              : 'border-slate-300 dark:border-slate-700'
          }`}
        />
        {trailing}
      </div>
      {error && (
        <p id={errorId} role="alert" className="animate-fade-up mt-1.5 flex items-start gap-1.5 text-xs leading-5 text-rose-600 dark:text-rose-400">
          <AlertCircle aria-hidden="true" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          {error}
        </p>
      )}
    </div>
  );
}
