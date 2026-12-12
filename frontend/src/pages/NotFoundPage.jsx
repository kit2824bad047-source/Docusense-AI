import { Link } from 'react-router-dom';
import { ArrowRight, FileQuestion, FileSearch, Home, Search } from 'lucide-react';
import Button from '../components/common/Button';

export default function NotFoundPage() {
  return (
    <section className="mx-auto flex min-h-[65vh] w-full max-w-3xl flex-col items-center justify-center px-4 py-16 text-center">
      <div className="relative mb-8 flex h-48 w-56 items-center justify-center" aria-hidden="true">
        <div className="absolute inset-8 rounded-full bg-gradient-to-br from-indigo-200/70 to-violet-200/50 blur-2xl dark:from-indigo-900/50 dark:to-violet-900/40" />
        <div className="float-slow relative flex h-28 w-24 items-center justify-center rounded-3xl border border-indigo-200/80 bg-white/90 text-indigo-600 shadow-xl shadow-indigo-950/10 dark:border-indigo-800/70 dark:bg-slate-900/90 dark:text-indigo-300">
          <FileQuestion className="h-12 w-12" strokeWidth={1.5} />
        </div>
        <span className="absolute right-8 top-8 flex h-11 w-11 items-center justify-center rounded-2xl border border-white bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-lg shadow-indigo-500/25 dark:border-slate-900">
          <Search className="h-5 w-5" />
        </span>
        <span className="absolute bottom-7 left-7 flex h-10 w-10 items-center justify-center rounded-xl border border-slate-200 bg-white text-violet-600 shadow-md dark:border-slate-700 dark:bg-slate-900 dark:text-violet-300">
          <FileSearch className="h-5 w-5" />
        </span>
      </div>
      <p className="font-mono text-sm font-semibold tracking-widest text-indigo-700 dark:text-indigo-300">404 · NOT FOUND</p>
      <h1 className="mt-3 text-3xl font-bold tracking-tight text-slate-900 sm:text-4xl dark:text-white">
        This page wandered off.
      </h1>
      <p className="mt-3 max-w-md text-sm leading-relaxed text-slate-600 dark:text-slate-300">
        The link may be out of date, but your documents are still right where you left them.
      </p>
      <div className="mt-7 flex w-full flex-col justify-center gap-3 sm:w-auto sm:flex-row">
        <Link to="/" className="w-full sm:w-auto">
          <Button className="w-full sm:w-auto">
            <Home className="h-4 w-4" aria-hidden="true" />
            Back to home
          </Button>
        </Link>
        <Link to="/workspace" className="w-full sm:w-auto">
          <Button variant="outline" className="w-full sm:w-auto">
            Go to workspace
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Button>
        </Link>
      </div>
    </section>
  );
}
