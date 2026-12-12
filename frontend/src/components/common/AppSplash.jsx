import { FileSearch } from 'lucide-react';

export default function AppSplash({ fullScreen = false, label = 'Preparing your workspace…' }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={`flex w-full flex-col items-center justify-center px-5 text-center ${
        fullScreen
          ? 'min-h-screen bg-slate-50 dark:bg-slate-950'
          : 'min-h-[55vh] py-12'
      }`}
    >
      <div className="flex h-14 w-14 animate-pulse items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-lg shadow-indigo-500/25">
        <FileSearch className="h-7 w-7" aria-hidden="true" />
      </div>
      <p className="mt-4 text-sm font-semibold text-slate-800 dark:text-slate-100">{label}</p>
      {!fullScreen && (
        <div className="mt-7 w-full max-w-2xl space-y-3" aria-hidden="true">
          <div className="skeleton h-5 w-1/3 rounded-lg" />
          <div className="skeleton h-28 rounded-2xl" />
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="skeleton h-20 rounded-2xl" />
            <div className="skeleton h-20 rounded-2xl" />
          </div>
        </div>
      )}
    </div>
  );
}
