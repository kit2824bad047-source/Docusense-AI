import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BarChart3,
  BookOpen,
  FileSearch,
  FolderUp,
  ListChecks,
  Workflow,
} from 'lucide-react';
import Badge from '../common/Badge';
import Button from '../common/Button';

const SUGGESTED_PROMPTS = [
  {
    Icon: ListChecks,
    label: 'Key takeaways',
    prompt: 'Summarize the main points and key takeaways from the uploaded documents.',
  },
  {
    Icon: BookOpen,
    label: 'Core concepts',
    prompt: 'What are the most important concepts, terms, or definitions explained in the documents?',
  },
  {
    Icon: Workflow,
    label: 'Architecture & flow',
    prompt: 'Explain the core architecture, methodology, or workflow described in the documents.',
  },
  {
    Icon: BarChart3,
    label: 'Findings & conclusions',
    prompt: 'List the key findings, conclusions, or recommendations with source citations.',
  },
];

export default function ChatEmptyState({
  documents = [],
  selectedDocument = null,
  chatHealth = null,
  onTrySample,
  onSelectPrompt,
}) {
  const indexedDocuments = documents.filter((document) => document.processing_status === 'indexed');
  const hasDocuments = indexedDocuments.length > 0;
  const modelName = chatHealth?.model_name || 'AI assistant';
  const sampleDocument = documents.find((document) => document.name === 'docusense-sample-policy.txt');
  const assistantReady = Boolean(
    chatHealth?.configured &&
    chatHealth?.status === 'ready' &&
    chatHealth?.retrieval_available
  );

  return (
    <div className="mx-auto flex min-h-[52vh] max-w-2xl flex-col items-center justify-center px-4 py-10 text-center animate-fade-up">
      <div className="relative mb-5">
        <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-xl shadow-indigo-500/25">
          <FileSearch className="h-8 w-8" />
        </div>
        <span
          aria-hidden="true"
          className="absolute -right-2 -top-2 flex h-7 w-7 items-center justify-center rounded-xl border border-white/80 bg-white text-indigo-600 shadow-md dark:border-slate-800 dark:bg-slate-900 dark:text-indigo-300"
        >
          <BookOpen className="h-3.5 w-3.5" />
        </span>
      </div>

      <div className="mb-4 flex flex-wrap items-center justify-center gap-2">
        {selectedDocument && (
          <Badge tone="brand" title={selectedDocument.name}>
            <BookOpen className="h-3 w-3" />
            <span className="max-w-56 truncate">{selectedDocument.name}</span>
          </Badge>
        )}
        {assistantReady && (
          <Badge tone="success" dot title={modelName}>
            AI ready
          </Badge>
        )}
      </div>

      <h2 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl dark:text-white">
        Ask your documents anything.
      </h2>
      <p className="mt-2.5 max-w-md text-sm leading-relaxed text-slate-600 dark:text-slate-300">
        Answers show their sources when relevant text is found.
      </p>

      {!hasDocuments ? (
        <div className="mt-8 w-full max-w-sm rounded-2xl border border-indigo-200/80 bg-white/80 p-5 text-left shadow-sm dark:border-indigo-900/60 dark:bg-slate-900/80">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-100 to-violet-100 text-indigo-700 dark:from-indigo-950 dark:to-violet-950 dark:text-indigo-300">
              <FolderUp className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                Upload a document to get started
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-slate-600 dark:text-slate-300">
                Add a file and your assistant will be ready to find the details that matter.
              </p>
              <Link to="/workspace" className="mt-3 inline-flex">
                <Button size="sm">
                  Add your first document
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </Link>
              <Button variant="outline" size="sm" className="mt-2" onClick={onTrySample}>
                {sampleDocument ? 'Open sample' : 'Try a sample document'}
              </Button>
            </div>
          </div>
        </div>
      ) : (
        <div className="mt-8 w-full">
          <p className="mb-3.5 text-xs font-medium text-slate-600 dark:text-slate-300">
            Choose a starting point
          </p>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {SUGGESTED_PROMPTS.map(({ Icon, ...item }, idx) => (
              <button
                key={item.label}
                type="button"
                onClick={() => onSelectPrompt(item.prompt)}
                className={`group flex min-w-0 items-start gap-3 rounded-2xl border border-slate-200/80 bg-white/90 p-4 text-left transition-all duration-200 hover:-translate-y-0.5 hover:border-indigo-300/70 hover:shadow-md focus-visible:outline-indigo-500 dark:border-slate-800/80 dark:bg-slate-900/80 dark:hover:border-indigo-700/60 cursor-pointer stagger-${idx + 1} animate-fade-up`}
              >
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-sm shadow-indigo-500/20">
                  <Icon className="h-4 w-4" aria-hidden="true" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-xs font-semibold text-slate-900 transition-colors group-hover:text-indigo-600 dark:text-white dark:group-hover:text-indigo-300">
                    {item.label}
                  </span>
                  <span className="mt-1 block line-clamp-2 text-xs leading-relaxed text-slate-600 dark:text-slate-300">
                    {item.prompt}
                  </span>
                </span>
                <ArrowRight className="mt-0.5 h-4 w-4 shrink-0 text-indigo-500 opacity-0 transition-all duration-200 group-hover:translate-x-1 group-hover:opacity-100 group-focus-visible:translate-x-1 group-focus-visible:opacity-100" aria-hidden="true" />
              </button>
            ))}
          </div>
          <Button
            variant="outline"
            size="sm"
            className="mt-4"
            onClick={onTrySample}
          >
            {sampleDocument ? 'Open sample' : 'Try a sample document'}
          </Button>
        </div>
      )}
    </div>
  );
}
