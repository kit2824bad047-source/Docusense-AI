const LEVELS = [
  { label: 'Weak', color: 'bg-rose-500' },
  { label: 'Fair', color: 'bg-amber-500' },
  { label: 'Good', color: 'bg-indigo-500' },
  { label: 'Strong', color: 'bg-emerald-500' },
];

function getStrength(password) {
  if (!password) return 0;
  const variety = [
    /[a-z]/.test(password),
    /[A-Z]/.test(password),
    /\d/.test(password),
    /[^a-zA-Z0-9]/.test(password),
  ].filter(Boolean).length;
  const lengthScore = password.length >= 10 ? 1 : 0;
  const longerScore = password.length >= 14 ? 1 : 0;
  return Math.min(4, lengthScore + longerScore + Math.min(2, Math.max(0, variety - 1)));
}

export default function PasswordStrength({ password, describedBy = 'password-strength-hint' }) {
  const strength = getStrength(password);
  const level = LEVELS[Math.max(0, strength - 1)];
  const label = password ? level.label : 'Not entered';

  return (
    <div id={describedBy} className="mt-2.5" aria-live="polite">
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-slate-500 dark:text-slate-400">Use 10–128 characters. No other character rules.</p>
        <span className={`shrink-0 text-[11px] font-semibold ${password ? (strength <= 1 ? 'text-rose-600 dark:text-rose-400' : strength === 2 ? 'text-amber-600 dark:text-amber-400' : strength === 3 ? 'text-indigo-600 dark:text-indigo-400' : 'text-emerald-600 dark:text-emerald-400') : 'text-slate-600 dark:text-slate-300'}`}>
          {label}
        </span>
      </div>
      <div role="meter" aria-valuenow={strength} aria-valuemin={0} aria-valuemax={4} aria-valuetext={label} aria-label={`Password strength: ${label}`} className="mt-2 grid grid-cols-4 gap-1.5">
        {LEVELS.map((item, index) => (
          <span key={item.label} className={`h-1.5 rounded-full transition-colors duration-300 ${index < strength ? item.color : 'bg-slate-200 dark:bg-slate-700'}`} />
        ))}
      </div>
    </div>
  );
}
