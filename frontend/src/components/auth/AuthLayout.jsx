import { Link } from 'react-router-dom';
import { FileSearch } from 'lucide-react';
import BrandPanel from './BrandPanel';

export default function AuthLayout({ children, brandHeadline }) {
  return (
    <div className="mx-auto min-h-[calc(100vh-4rem)] w-full max-w-[1600px] px-4 py-4 sm:px-6 lg:py-6">
      <div className="grid min-h-[calc(100vh-6rem)] lg:grid-cols-[minmax(0,0.92fr)_minmax(0,1.08fr)]">
        <section className="flex flex-col items-center justify-center py-4 lg:px-8 lg:py-10">
          <Link to="/" className="mb-7 inline-flex items-center gap-2.5 lg:hidden">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-sm shadow-indigo-600/25">
              <FileSearch className="h-4.5 w-4.5" aria-hidden="true" />
            </span>
            <span className="text-sm font-bold tracking-tight text-slate-900 dark:text-white">
              DocuSense<span className="text-indigo-600 dark:text-indigo-400"> AI</span>
            </span>
          </Link>
          <div className="w-full max-w-md animate-fade-up">{children}</div>
        </section>
        <BrandPanel headline={brandHeadline} />
      </div>
    </div>
  );
}
