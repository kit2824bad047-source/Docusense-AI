import { Check, FileSearch, Quote } from 'lucide-react';
import { Link } from 'react-router-dom';

const BENEFITS = [
  'Private to your account',
  'Sources shown when available',
  'Works with PDF, DOCX & TXT',
];

export default function BrandPanel({ headline }) {
  return (
    <aside aria-label="About DocuSense AI" className="relative m-2 hidden min-h-[calc(100vh-7rem)] flex-col justify-between overflow-hidden rounded-[2rem] bg-gradient-to-br from-slate-950 via-indigo-950 to-violet-950 p-8 text-white shadow-2xl shadow-indigo-950/20 lg:flex xl:p-12">
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden rounded-[inherit]">
        <div className="bg-grid-pattern absolute inset-0 opacity-25" />
        <span className="aurora-blob absolute -left-20 top-8 h-64 w-64 rounded-full bg-indigo-400/35 blur-3xl" />
        <span className="aurora-blob aurora-violet absolute right-0 top-24 h-80 w-80 rounded-full bg-violet-400/30 blur-3xl" />
        <span className="aurora-blob aurora-sky absolute -bottom-16 left-1/3 h-64 w-64 rounded-full bg-sky-400/25 blur-3xl" />
      </div>

      <Link to="/" className="relative z-10 inline-flex w-fit animate-fade-up items-center gap-2.5 rounded-xl focus-visible:outline-white">
        <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-white/10 ring-1 ring-white/15">
          <FileSearch className="h-5 w-5" aria-hidden="true" />
        </span>
        <span className="text-sm font-bold tracking-tight">DocuSense AI</span>
      </Link>

      <div className="relative z-10 mx-auto w-full max-w-xl animate-fade-up py-8 stagger-2">
        <div aria-hidden="true" className="hero-demo-float mx-auto mb-9 max-w-md">
          <div className="rounded-2xl border border-white/15 bg-slate-950/45 p-4 shadow-2xl shadow-black/20 backdrop-blur-md">
            <div className="flex items-center gap-2 text-[11px] font-medium text-indigo-100/75">
              <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-indigo-400/20"><Quote className="h-3 w-3" /></span>
              DOCUMENT CHAT
            </div>
            <div className="ml-auto mt-4 max-w-[85%] rounded-2xl rounded-br-md bg-white/10 px-4 py-3 text-sm leading-6 text-white">
              What are the main takeaways?
            </div>
            <div className="mt-3 rounded-2xl rounded-tl-md border border-white/10 bg-white/[0.07] px-4 py-3.5">
              <p className="text-sm leading-6 text-indigo-50/95">
                The report highlights three priorities: reduce processing time, improve reliability, and make results easier to verify.
              </p>
              <span className="mt-3 inline-flex items-center gap-1.5 rounded-full border border-sky-300/25 bg-sky-300/10 px-2.5 py-1 text-[10px] font-semibold text-sky-100">
                <span className="flex h-4 w-4 items-center justify-center rounded-full bg-sky-200/20">S1</span>
                Source · Project report
              </span>
            </div>
          </div>
        </div>

        <p className="text-xs font-semibold uppercase tracking-[0.2em] text-sky-200/80">Answers grounded in your files</p>
        <h2 className="mt-3 max-w-lg text-3xl font-bold leading-tight tracking-tight text-white xl:text-4xl">{headline}</h2>
        <p className="mt-4 max-w-lg text-base leading-7 text-indigo-100/85">
          Ask in plain language. See source passages when relevant text is found.
        </p>
        <ul className="mt-7 space-y-3">
          {BENEFITS.map((benefit) => (
            <li key={benefit} className="flex items-center gap-3 text-sm font-medium text-white/95">
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-emerald-300/15 text-emerald-200 ring-1 ring-emerald-200/20">
                <Check className="h-3.5 w-3.5" aria-hidden="true" />
              </span>
              {benefit}
            </li>
          ))}
        </ul>
      </div>

      <p className="relative z-10 text-xs text-indigo-100/65">Private to your account · Source details when available</p>
    </aside>
  );
}
