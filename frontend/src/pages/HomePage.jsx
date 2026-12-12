import {
  ArrowRight,
  BookOpen,
  Check,
  ChevronDown,
  Clock,
  Compass,
  FileCheck2,
  FileUp,
  Files,
  GraduationCap,
  MessageCircle,
  Microscope,
  Scale,
  Search,
  ShieldCheck,
  Trash2,
  UsersRound,
} from 'lucide-react';
import { Link } from 'react-router-dom';
import Badge from '../components/common/Badge';
import Button from '../components/common/Button';
import HeroDemo from '../components/home/HeroDemo';
import Reveal from '../components/common/Reveal';
import { useAuth } from '../context/AuthContext';

const STEPS = [
  {
    icon: FileUp,
    title: 'Upload',
    description: 'Bring your PDFs, Word documents, and notes into one private place.',
  },
  {
    icon: BookOpen,
    title: 'Understand',
    description: 'Your files become ready to search, so the important details are easy to find.',
  },
  {
    icon: MessageCircle,
    title: 'Ask',
    description: 'Use everyday language to ask a question about one file or several.',
  },
  {
    icon: Compass,
    title: 'Discover',
    description: 'Explore clear answers and follow them back to the exact passage.',
  },
];

const FEATURES = [
  {
    icon: FileCheck2,
    title: 'Follow the sources',
    description: 'When relevant passages are found, see the source details and check them in the original document.',
    className: 'md:col-span-2',
    accent: 'from-indigo-500 to-sky-400',
  },
  {
    icon: ShieldCheck,
    title: 'Private by design',
    description: 'Your documents are tied to your account, and the app checks ownership when you access them.',
    accent: 'from-violet-500 to-fuchsia-400',
  },
  {
    icon: Files,
    title: 'Compare documents',
    description: 'Bring details together across files and see where they agree or differ.',
    accent: 'from-sky-500 to-indigo-400',
  },
  {
    icon: Clock,
    title: 'Ask in plain language',
    description: 'Find relevant details without searching through every page yourself.',
    className: 'md:col-span-2',
    accent: 'from-indigo-500 to-violet-400',
  },
];

const USE_CASES = [
  {
    icon: GraduationCap,
    title: 'Students',
    description: 'Find key ideas across readings and get back to the passages that explain them.',
  },
  {
    icon: Scale,
    title: 'Legal & compliance',
    description: 'Check policy language, compare documents, and keep source details close at hand.',
  },
  {
    icon: UsersRound,
    title: 'HR & operations',
    description: 'Look up internal guidance and share answers grounded in your own documents.',
  },
  {
    icon: Microscope,
    title: 'Researchers',
    description: 'Explore reports and papers without losing track of where a finding came from.',
  },
];

const FAQS = [
  {
    question: 'Which file types can I use?',
    answer: 'Upload PDF, DOCX, and TXT files up to 25 MB each. Scanned or image-only PDFs may not work because OCR is not implemented.',
  },
  {
    question: 'Are my documents private?',
    answer: 'Your documents are kept within your account and are not visible to other users.',
  },
  {
    question: 'How can I verify an answer?',
    answer: 'When relevant passages are found, open a citation to see the passage and document it came from. Answers can be wrong, so check the cited text.',
  },
  {
    question: 'Can I ask about more than one document?',
    answer: 'Yes. Ask a question across your indexed documents to compare details and find shared information.',
  },
  {
    question: 'What are the known limits?',
    answer: 'PDF, DOCX, and TXT files up to 25 MB each are supported. OCR is not available for scanned PDFs, and AI answers can be incomplete or wrong—always check the citations.',
  },
];

const TRUST_POINTS = [
  {
    icon: ShieldCheck,
    title: 'Private to your account',
    description: 'The application checks account ownership when you access your documents and conversations.',
  },
  {
    icon: Trash2,
    title: 'Delete documents',
    description: 'Remove a document and its prepared search data from the active workspace. Saved chats are separate.',
  },
  {
    icon: FileCheck2,
    title: 'Check the source',
    description: 'When relevant passages are found, answers include source details so you can verify the text.',
  },
  {
    icon: FileUp,
    title: 'Know the file limits',
    description: 'PDF, DOCX, or TXT up to 25 MB each. Scanned PDFs may not work because OCR is not available.',
  },
];

function ActionButtons({ isAuthenticated, inverted = false }) {
  const destination = isAuthenticated ? '/workspace' : '/register';
  const label = isAuthenticated ? 'Open Workspace' : 'Create account';

  return (
    <Link to={destination} className="inline-flex">
      <Button
        size="lg"
        className={inverted ? 'bg-white !text-indigo-700 hover:bg-indigo-50 dark:bg-white dark:!text-indigo-700 dark:hover:bg-indigo-50' : ''}
      >
        {label}
        <ArrowRight className="h-4 w-4" />
      </Button>
    </Link>
  );
}

export default function HomePage() {
  const { isAuthenticated } = useAuth();

  return (
    <div className="relative isolate overflow-hidden">
      <div aria-hidden="true" className="pointer-events-none absolute inset-x-0 top-0 h-[760px] overflow-hidden">
        <span className="aurora-blob aurora-indigo absolute -left-32 top-20 h-80 w-80 rounded-full bg-indigo-400/25 blur-3xl dark:bg-indigo-500/10" />
        <span className="aurora-blob aurora-violet absolute right-[8%] top-12 h-96 w-96 rounded-full bg-violet-400/20 blur-3xl dark:bg-violet-500/10" />
        <span className="aurora-blob aurora-sky absolute -right-36 top-72 h-80 w-80 rounded-full bg-sky-400/20 blur-3xl dark:bg-sky-500/10" />
      </div>

      <div className="relative z-10 mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <section className="mx-auto flex max-w-5xl flex-col items-center pb-14 pt-16 text-center sm:pb-16 sm:pt-24 lg:pt-28">
          <div className="hero-enter hero-stagger-1">
            <Badge tone="brand" className="px-3 py-1.5 text-xs sm:text-sm">
              Answers grounded in your files
            </Badge>
          </div>

          <h1 className="hero-enter hero-stagger-2 mt-6 text-[2.55rem] font-extrabold leading-[1.08] tracking-[-0.045em] text-slate-950 sm:text-6xl lg:text-7xl dark:text-white">
            <span className="block">Ask your documents.</span>
            <span className="gradient-animated-text mt-1 block bg-gradient-to-r from-indigo-600 via-violet-600 to-sky-500 bg-clip-text text-transparent dark:from-indigo-400 dark:via-violet-400 dark:to-sky-300">
              Get answers you can verify.
            </span>
          </h1>

          <p className="hero-enter hero-stagger-3 mx-auto mt-6 max-w-2xl text-base leading-7 text-slate-600 sm:text-lg sm:leading-8 dark:text-slate-300">
            Keep your files in a private workspace. Ask in plain language and get answers with cited passages when relevant text is found.
          </p>

          <div className="hero-enter hero-stagger-4 mt-8 flex w-full flex-col items-center justify-center gap-3 sm:w-auto sm:flex-row">
            <ActionButtons isAuthenticated={isAuthenticated} />
            <a href="#how-it-works" className="inline-flex">
              <Button variant="outline" size="lg">
                See how it works
                <ArrowRight className="h-4 w-4" />
              </Button>
            </a>
          </div>

          <p className="hero-enter hero-stagger-4 mt-5 flex flex-wrap items-center justify-center gap-x-2 text-xs font-medium text-slate-500 sm:text-sm dark:text-slate-400">
            <span>Private to your account</span>
            <span aria-hidden="true" className="text-indigo-400">·</span>
            <span>PDF, DOCX &amp; TXT</span>
          </p>
        </section>

        <Reveal as="section" delay={80} className="pb-20 sm:pb-24">
          <HeroDemo />
        </Reveal>

        <Reveal as="section" id="how-it-works" className="scroll-mt-24 py-16 sm:py-20">
          <div className="mx-auto max-w-2xl text-center">
            <p className="mb-3 text-xs font-bold uppercase tracking-[0.18em] text-indigo-600 dark:text-indigo-400">Simple by design</p>
            <h2 className="text-3xl font-bold tracking-tight text-slate-900 sm:text-4xl dark:text-white">
              From document to answer in four steps
            </h2>
            <p className="mt-4 text-base leading-7 text-slate-600 dark:text-slate-400">
              Spend less time searching and more time using what your documents say.
            </p>
          </div>

          <div className="relative mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
            <span aria-hidden="true" className="steps-connector hidden lg:block" />
            {STEPS.map((step, index) => {
              const Icon = step.icon;
              return (
                <Reveal key={step.title} delay={index * 110} className="h-full">
                  <article className="relative h-full rounded-3xl border border-slate-200/80 bg-white/80 p-6 shadow-sm backdrop-blur transition-all duration-300 hover:-translate-y-1 hover:shadow-lg dark:border-slate-800/80 dark:bg-slate-900/75">
                    <div className="relative z-10 flex items-center justify-between">
                      <div className={`flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br ${['from-indigo-500 to-violet-500', 'from-violet-500 to-fuchsia-500', 'from-sky-500 to-indigo-500', 'from-indigo-500 to-sky-400'][index]} text-white shadow-lg shadow-indigo-500/15`}>
                        <Icon className="h-5 w-5" />
                      </div>
                      <span className="flex h-7 min-w-7 items-center justify-center rounded-full border border-indigo-200 bg-white px-2 text-xs font-bold text-indigo-700 dark:border-indigo-800 dark:bg-slate-950 dark:text-indigo-300">
                        0{index + 1}
                      </span>
                    </div>
                    <h3 className="mt-5 text-lg font-bold text-slate-900 dark:text-white">{step.title}</h3>
                    <p className="mt-2 text-sm leading-6 text-slate-600 dark:text-slate-400">{step.description}</p>
                  </article>
                </Reveal>
              );
            })}
          </div>
        </Reveal>

        <Reveal as="section" className="py-16 sm:py-20">
          <div className="mx-auto max-w-2xl text-center">
            <p className="mb-3 text-xs font-bold uppercase tracking-[0.18em] text-violet-600 dark:text-violet-400">Confidence through source checks</p>
            <h2 className="text-3xl font-bold tracking-tight text-slate-900 sm:text-4xl dark:text-white">
              Built for answers you can verify
            </h2>
          </div>
          <div className="mt-10 grid gap-5 md:grid-cols-4">
            {FEATURES.map((feature, index) => {
              const Icon = feature.icon;
              return (
                <Reveal key={feature.title} delay={index * 90} className={feature.className || ''}>
                  <article className={`glow-card h-full rounded-3xl p-6 sm:p-7 ${feature.className || ''}`}>
                    <div className={`flex h-11 w-11 items-center justify-center rounded-2xl bg-gradient-to-br ${feature.accent} text-white shadow-md`}>
                      <Icon className="h-5 w-5" />
                    </div>
                    <h3 className="mt-5 text-lg font-bold text-slate-900 dark:text-white">{feature.title}</h3>
                    <p className="mt-2 max-w-xl text-sm leading-6 text-slate-600 dark:text-slate-400">{feature.description}</p>
                  </article>
                </Reveal>
              );
            })}
          </div>
        </Reveal>

        <Reveal as="section" className="py-16 sm:py-20">
          <div className="mx-auto max-w-2xl text-center">
            <p className="mb-3 text-xs font-bold uppercase tracking-[0.18em] text-indigo-600 dark:text-indigo-400">Clear about your files</p>
            <h2 className="text-3xl font-bold tracking-tight text-slate-900 sm:text-4xl dark:text-white">Your documents, your control</h2>
            <p className="mt-4 text-sm leading-6 text-slate-700 dark:text-slate-300">See what the app stores, what is sent to Gemini, and what deleting a document does.</p>
          </div>
          <div className="mt-9 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {TRUST_POINTS.map(({ icon: Icon, title, description }, index) => (
              <Reveal key={title} delay={index * 70}>
                <article className="h-full rounded-2xl border border-slate-200/80 bg-white/80 p-5 shadow-sm dark:border-slate-800/80 dark:bg-slate-900/70">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
                    <Icon className="h-5 w-5" aria-hidden="true" />
                  </div>
                  <h3 className="mt-4 text-sm font-bold text-slate-900 dark:text-white">{title}</h3>
                  <p className="mt-2 text-sm leading-6 text-slate-700 dark:text-slate-300">{description}</p>
                </article>
              </Reveal>
            ))}
          </div>
          <div className="mt-6 text-center">
            <Link to="/privacy" className="inline-flex items-center gap-2 text-sm font-semibold text-indigo-700 underline-offset-4 hover:underline dark:text-indigo-300">
              <ShieldCheck className="h-4 w-4" aria-hidden="true" /> Read our privacy &amp; data controls
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
          </div>
        </Reveal>

        <Reveal as="section" className="py-16 sm:py-20">
          <div className="mx-auto max-w-2xl text-center">
            <p className="mb-3 text-xs font-bold uppercase tracking-[0.18em] text-sky-600 dark:text-sky-400">Your work, made easier</p>
            <h2 className="text-3xl font-bold tracking-tight text-slate-900 sm:text-4xl dark:text-white">
              Made for people who work with documents
            </h2>
          </div>
          <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {USE_CASES.map((useCase, index) => {
              const Icon = useCase.icon;
              return (
                <Reveal key={useCase.title} delay={index * 85}>
                  <article className="glow-card h-full rounded-3xl p-6">
                    <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600 dark:bg-indigo-950/70 dark:text-indigo-300">
                      <Icon className="h-5 w-5" />
                    </div>
                    <h3 className="mt-4 font-bold text-slate-900 dark:text-white">{useCase.title}</h3>
                    <p className="mt-2 text-sm leading-6 text-slate-600 dark:text-slate-400">{useCase.description}</p>
                  </article>
                </Reveal>
              );
            })}
          </div>
        </Reveal>

        <Reveal as="section" className="mx-auto max-w-3xl py-16 sm:py-20">
          <div className="text-center">
            <p className="mb-3 text-xs font-bold uppercase tracking-[0.18em] text-indigo-600 dark:text-indigo-400">Good to know</p>
            <h2 className="text-3xl font-bold tracking-tight text-slate-900 sm:text-4xl dark:text-white">Questions, answered</h2>
          </div>
          <div className="mt-8 divide-y divide-slate-200 rounded-3xl border border-slate-200/80 bg-white/80 px-5 dark:divide-slate-800 dark:border-slate-800/80 dark:bg-slate-900/70 sm:px-7">
            {FAQS.map((item) => (
              <details key={item.question} className="faq-item group py-5">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-4 text-left font-semibold text-slate-900 marker:hidden dark:text-white">
                  <span>{item.question}</span>
                  <ChevronDown className="faq-chevron h-4 w-4 shrink-0 text-indigo-500 transition-transform duration-200" />
                </summary>
                <p className="max-w-2xl pr-8 pt-3 text-sm leading-6 text-slate-600 dark:text-slate-400">{item.answer}</p>
              </details>
            ))}
          </div>
        </Reveal>

        <Reveal as="section" className="pb-20 pt-10 sm:pb-28">
          <div className="relative overflow-hidden rounded-[2rem] bg-gradient-to-br from-indigo-600 via-violet-600 to-sky-600 px-6 py-12 text-center shadow-xl shadow-indigo-900/15 sm:px-12 sm:py-16">
            <span aria-hidden="true" className="pointer-events-none absolute -right-10 -top-20 h-64 w-64 rounded-full bg-white/10 blur-3xl" />
            <div className="relative mx-auto max-w-2xl">
              <div className="mx-auto mb-5 flex h-12 w-12 items-center justify-center rounded-2xl bg-white/15 text-white ring-1 ring-white/25">
                <Search className="h-6 w-6" />
              </div>
              <h2 className="text-3xl font-extrabold tracking-tight text-white sm:text-5xl">Stop searching. Start asking.</h2>
              <p className="mx-auto mt-4 max-w-xl text-sm leading-6 text-indigo-50 sm:text-base">
                Put your documents to work and get answers you can trace back to the source.
              </p>
              <div className="mt-7 flex justify-center">
                <ActionButtons isAuthenticated={isAuthenticated} inverted />
              </div>
              <p className="mt-4 flex items-center justify-center gap-1.5 text-xs text-indigo-100">
                <Check className="h-3.5 w-3.5" />
                Private to your account
              </p>
            </div>
          </div>
        </Reveal>
      </div>
    </div>
  );
}
