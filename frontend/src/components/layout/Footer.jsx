import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { FileSearch } from 'lucide-react';
import { checkApiHealth } from '../../services/api';

export default function Footer() {
  const [health, setHealth] = useState('checking');

  useEffect(() => {
    let active = true;
    checkApiHealth()
      .then(() => {
        if (active) setHealth('healthy');
      })
      .catch(() => {
        if (active) setHealth('offline');
      });

    return () => {
      active = false;
    };
  }, []);

  const healthLabel = {
    checking: 'Checking status…',
    healthy: 'Service reachable',
    offline: 'Service not reachable',
  }[health];

  const healthTone = {
    checking: 'bg-amber-400',
    healthy: 'bg-emerald-500',
    offline: 'bg-rose-500',
  }[health];

  return (
    <footer className="relative z-10 border-t border-slate-200/70 bg-white/60 py-5 backdrop-blur-sm dark:border-slate-800/70 dark:bg-slate-950/60">
      <div className="mx-auto flex max-w-[1600px] flex-col items-center justify-between gap-3 px-4 text-center sm:flex-row sm:px-6 sm:text-left lg:px-8">
        <Link to="/" className="flex items-center gap-2 group">
          <div className="flex h-6 w-6 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-600 to-violet-600 text-white transition-transform group-hover:scale-105">
            <FileSearch className="h-3.5 w-3.5" />
          </div>
          <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">
            DocuSense AI
          </span>
        </Link>
        <p className="text-[11px] text-slate-600 dark:text-slate-300">
          Private document workspace · Sources when relevant text is found
        </p>
        <Link to="/privacy" className="text-xs font-medium text-indigo-700 underline-offset-4 hover:underline dark:text-indigo-300">
          Privacy &amp; data controls
        </Link>
        <p role="status" aria-live="polite" className="flex items-center gap-2 text-[11px] text-slate-500 dark:text-slate-400">
          <span className={`h-2 w-2 shrink-0 rounded-full ${healthTone} ${health === 'checking' ? 'animate-pulse' : ''}`} />
          <span>{healthLabel}</span>
        </p>
      </div>
    </footer>
  );
}
