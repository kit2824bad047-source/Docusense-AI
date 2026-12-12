import { useState } from 'react';
import {
  Check, ChevronDown, CircleAlert, File, FileText, FileType2,
  FolderOpen, LoaderCircle, Sparkles, UploadCloud, X,
} from 'lucide-react';
import Badge from '../common/Badge';
import Button from '../common/Button';
import Card from '../common/Card';

const STATUS = {
  uploaded: { label: 'Uploaded', tone: 'neutral' },
  extracting: { label: 'Reading text', tone: 'warning' },
  extracted: { label: 'Preparing for search', tone: 'brand' },
  chunked: { label: 'Preparing for search', tone: 'brand' },
  embedded: { label: 'Preparing for search', tone: 'brand' },
  indexed: { label: 'Ready to chat', tone: 'success' },
  processing_failed: { label: 'Processing failed', tone: 'error' },
};

const FILE_STYLES = {
  PDF: 'bg-rose-50 text-rose-600 dark:bg-rose-950/50 dark:text-rose-300',
  DOCX: 'bg-blue-50 text-blue-600 dark:bg-blue-950/50 dark:text-blue-300',
  TXT: 'bg-emerald-50 text-emerald-600 dark:bg-emerald-950/50 dark:text-emerald-300',
};

export function formatSize(bytes) {
  if (!bytes) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / 1024 ** index).toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
}

export function relativeDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Date unavailable';
  const seconds = Math.round((date.getTime() - Date.now()) / 1000);
  const units = [
    ['year', 31536000], ['month', 2592000], ['week', 604800],
    ['day', 86400], ['hour', 3600], ['minute', 60],
  ];
  const [unit, length] = units.find(([, size]) => Math.abs(seconds) >= size) || ['second', 1];
  return new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' }).format(Math.round(seconds / length), unit);
}

export function UploadDropzone({ inputRef, files, onFiles, onRemove, onUpload, dragActive, setDragActive, uploading, busy, progress }) {
  const onDrop = (event) => {
    event.preventDefault();
    setDragActive(false);
    onFiles(event.dataTransfer.files);
  };

  return (
    <Card className="p-4 sm:p-6">
      <div
        onDragEnter={(event) => { event.preventDefault(); setDragActive(true); }}
        onDragOver={(event) => event.preventDefault()}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget)) setDragActive(false);
        }}
        onDrop={onDrop}
        className={`rounded-2xl border-2 px-4 py-9 text-center transition-colors sm:px-8 sm:py-12 ${
          dragActive
            ? 'border-solid border-indigo-500 bg-indigo-50/80 dark:bg-indigo-950/40'
            : 'border-dashed border-slate-300 bg-slate-50/70 hover:border-indigo-300 dark:border-slate-700 dark:bg-slate-950/40'
        }`}
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
          aria-label="Choose PDF, DOCX, or TXT documents"
          onChange={(event) => { onFiles(event.target.files); event.target.value = ''; }}
          className="hidden"
        />
        <div className={`mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-indigo-100 text-indigo-600 transition-transform dark:bg-indigo-950/70 dark:text-indigo-300 ${dragActive ? 'animate-bounce' : ''}`}>
          <UploadCloud className="h-7 w-7" />
        </div>
        <h2 className="mt-4 text-lg font-semibold text-slate-900 dark:text-white">
          {dragActive ? 'Drop to upload' : 'Add documents to your library'}
        </h2>
        <p className="mt-1 text-sm text-slate-500">PDF, DOCX, or TXT · Up to 10 files · 25 MB per file</p>
        <Button
          variant="outline"
          className="mt-5"
          onClick={() => inputRef.current?.click()}
          disabled={busy}
          aria-label="Browse for documents"
        >
          <FolderOpen className="h-4 w-4" /> Browse files
        </Button>

        {files.length > 0 && (
          <div className="mx-auto mt-5 flex max-w-3xl flex-wrap justify-center gap-2">
            {files.map((file, index) => (
              <span key={`${file.name}-${file.size}-${file.lastModified}`} className="inline-flex max-w-full items-center gap-2 rounded-full border border-slate-200 bg-white px-3 py-1.5 text-left text-xs dark:border-slate-700 dark:bg-slate-900">
                <FileText className="h-3.5 w-3.5 shrink-0 text-indigo-500" />
                <span className="max-w-52 truncate">{file.name}</span>
                <span className="shrink-0 text-slate-600 dark:text-slate-300">{formatSize(file.size)}</span>
                <button type="button" onClick={() => onRemove(index)} aria-label={`Remove ${file.name}`} disabled={busy} className="rounded-full p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:opacity-50 dark:hover:bg-slate-800 dark:hover:text-white">
                  <X className="h-3.5 w-3.5" />
                </button>
              </span>
            ))}
          </div>
        )}

        {uploading && (
          <div className="mx-auto mt-5 max-w-xl">
            <div role="progressbar" aria-label="Document upload progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={progress} className="h-2 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800">
              <div className="h-full rounded-full bg-linear-to-r from-indigo-600 to-violet-500 transition-all" style={{ width: `${progress}%` }} />
            </div>
            <p className="mt-2 text-xs text-slate-500" aria-live="polite">Uploading… {progress}%</p>
          </div>
        )}
        {files.length > 0 && (
          <div className="mt-5">
            <Button size="lg" onClick={onUpload} disabled={busy}>
              {uploading ? 'Uploading…' : `Upload & process ${files.length} ${files.length === 1 ? 'document' : 'documents'}`}
            </Button>
          </div>
        )}
      </div>
    </Card>
  );
}

export function ProcessingStepper({ document, progress }) {
  const status = document.processing_status || 'uploaded';
  const failed = status === 'processing_failed';
  const active = progress?.active;
  const activeStep = active ? ({ extract: 1, chunks: 2, embeddings: 2, index: 3 }[active] ?? 0) : 0;
  const completeThrough = progress?.completedThrough ?? (status === 'indexed' ? 3
    : status === 'embedded' ? 2
      : status === 'extracted' ? 1 : 0);
  const currentStep = active ? activeStep : failed ? (progress?.failedStepIndex ?? Math.min(completeThrough + 1, 3)) : Math.min(completeThrough + 1, 3);
  const steps = ['Uploaded', 'Reading text', 'Preparing for search', 'Ready to chat'];
  const announcement = failed
    ? `Processing failed: ${progress?.error || 'Please retry this document.'}`
    : active
      ? `Processing: ${steps[activeStep]}`
      : status === 'indexed'
        ? 'Ready to chat'
        : `Current step: ${steps[currentStep]}`;

  return (
    <div>
      <p className="sr-only" aria-live="polite" aria-atomic="true">{announcement}</p>
      <ol aria-label="Document processing progress" className="mt-4 flex min-w-0 items-start">
        {steps.map((label, index) => {
          const complete = !failed && (status === 'indexed' || (!active && index <= completeThrough) || (active && index < activeStep));
          const isCurrent = !complete && index === currentStep;
          const isFailed = failed && index === currentStep;
          return (
            <li key={label} aria-current={isCurrent ? 'step' : undefined} className="relative flex min-w-0 flex-1 flex-col items-center text-center">
              {index > 0 && <span className={`absolute right-1/2 top-3.5 h-0.5 w-full -translate-y-1/2 ${complete || index <= completeThrough ? 'bg-indigo-400' : 'bg-slate-200 dark:bg-slate-700'}`} />}
              <span className={`relative z-10 flex h-7 w-7 items-center justify-center rounded-full border text-xs ${
                isFailed ? 'border-rose-500 bg-rose-50 text-rose-600 dark:bg-rose-950/50'
                  : complete ? 'animate-bounce-in border-indigo-500 bg-indigo-600 text-white'
                    : isCurrent ? 'border-indigo-400 bg-white text-indigo-600 ring-4 ring-indigo-100 dark:bg-slate-900 dark:ring-indigo-950'
                      : 'border-slate-200 bg-white text-slate-400 dark:border-slate-700 dark:bg-slate-900'
              }`}>
                {isFailed ? <CircleAlert className="h-3.5 w-3.5" /> : complete ? <Check className="h-4 w-4" /> : isCurrent ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> : index + 1}
              </span>
              <span className={`mt-1 max-w-full truncate text-[9px] sm:mt-2 sm:text-[11px] ${isCurrent || isFailed || (status === 'indexed' && index === 3) ? 'block' : 'hidden sm:block'} ${isCurrent || (status === 'indexed' && index === 3) ? 'font-semibold text-indigo-700 dark:text-indigo-300' : isFailed ? 'font-semibold text-rose-600' : 'text-slate-500'}`}>{label}</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export function DocumentCard({ document, progress, stagger, onContinue, onRetry, onDelete, onPreview, navigate }) {
  const [confirmDelete, setConfirmDelete] = useState(false);
  const status = document.processing_status || 'uploaded';
  const badge = STATUS[status] || { label: 'Status unavailable', tone: 'neutral' };
  const fileType = (document.file_type || '').toUpperCase();
  const iconClass = FILE_STYLES[fileType] || 'bg-indigo-50 text-indigo-600 dark:bg-indigo-950/50 dark:text-indigo-300';
  const Icon = fileType === 'PDF' ? FileType2 : File;
  const isRunning = Boolean(progress?.active);
  const ready = status === 'indexed';
  const failed = status === 'processing_failed';

  return (
    <Card hover className={`animate-fade-up stagger-${Math.min(stagger, 4)} p-4 ${ready ? 'success-glow' : ''}`}>
      <div className="flex items-start gap-3">
        <div className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${iconClass}`}><Icon className="h-5 w-5" /></div>
        <div className="min-w-0 flex-1">
          <p title={document.name} className="truncate text-sm font-semibold text-slate-900 dark:text-white">{document.name}</p>
          <p className="mt-1 text-xs text-slate-500">{fileType || 'File'} · {formatSize(document.size)} · {relativeDate(document.uploaded_at)}</p>
        </div>
        <Badge tone={badge.tone} dot>{badge.label}</Badge>
      </div>

      <ProcessingStepper document={document} progress={progress} />

      {failed && (
        <div role="alert" className="mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:border-rose-900/60 dark:bg-rose-950/30 dark:text-rose-200">
          {progress?.error || 'We could not finish processing this document. Please try again.'}
        </div>
      )}
      <div className="mt-4 flex flex-wrap gap-2">
        {ready ? (
          <Button className="w-full sm:w-auto" onClick={() => navigate('/chat', { state: { documentId: document.id } })}>
            <Sparkles className="h-4 w-4" /> Chat with this document
          </Button>
        ) : failed ? (
          <Button onClick={() => onRetry(document)} disabled={isRunning} aria-label={`Retry processing ${document.name}`}>
            {isRunning ? 'Continuing…' : 'Retry'}
          </Button>
        ) : (
          <Button variant="outline" onClick={() => onContinue(document)} disabled={isRunning} aria-label={`Continue processing ${document.name}`}>
            {isRunning ? 'Processing…' : 'Continue processing'}
          </Button>
        )}
        {!ready && <Button variant="ghost" disabled aria-label={`Chat with ${document.name} when processing is complete`}>Chat</Button>}
        <Button variant="outline" onClick={() => onPreview(document)} aria-label={`Preview ${document.name}`}>Preview</Button>
        <div className="relative ml-auto">
          {!confirmDelete ? (
            <Button variant="ghost" onClick={() => setConfirmDelete(true)} aria-label={`Delete ${document.name}`}>Delete</Button>
          ) : (
            <div role="alertdialog" aria-label="Confirm document deletion" className="absolute right-0 top-full z-20 mt-2 w-64 rounded-xl border border-slate-200 bg-white p-3 text-left shadow-xl dark:border-slate-700 dark:bg-slate-900">
              <p className="text-sm font-semibold text-slate-900 dark:text-white">Delete this document?</p>
              <p className="mt-1 text-xs leading-relaxed text-slate-500">The document and its search index will be removed.</p>
              <div className="mt-3 flex justify-end gap-2">
                <Button variant="ghost" size="sm" onClick={() => setConfirmDelete(false)}>Cancel</Button>
                <Button variant="danger" size="sm" onClick={() => { setConfirmDelete(false); onDelete(document); }}>Delete</Button>
              </div>
            </div>
          )}
        </div>
      </div>
    </Card>
  );
}

export function EmptyState({ onUpload, onTrySample, hasSample, sampleLoading, filtered }) {
  return (
    <Card className="flex min-h-64 flex-col items-center justify-center px-5 py-10 text-center">
      <div className="relative flex h-16 w-16 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600 dark:bg-indigo-950/50 dark:text-indigo-300">
        <FileText className="h-7 w-7" />
        <Sparkles className="absolute -right-2 -top-2 h-5 w-5 text-violet-500" />
      </div>
      <h3 className="mt-4 text-lg font-semibold text-slate-900 dark:text-white">{filtered ? 'No matching documents' : 'No documents yet'}</h3>
      <p className="mt-1 max-w-sm text-sm text-slate-500">{filtered ? 'Try another search or file-type filter.' : 'Upload a document and we’ll get it ready for you to chat with.'}</p>
      {!filtered && (
        <div className="mt-5 flex flex-wrap justify-center gap-2">
          <Button onClick={onUpload}><UploadCloud className="h-4 w-4" /> Choose a document</Button>
          <Button variant="outline" onClick={onTrySample} loading={sampleLoading} disabled={sampleLoading}>
            {hasSample ? 'Open sample' : 'Try a sample document'}
          </Button>
        </div>
      )}
    </Card>
  );
}

export function AdvancedSettings({ settings, setSettings, onReset, invalid, documents, searchQuery, setSearchQuery, searchDocumentId, setSearchDocumentId, topK, setTopK, onSearch, searching, results, stats, statsLoading, onLoadStats }) {
  const fields = [
    ['chunkSize', 'Chunk size', 'Approximate text length in each section used for search.'],
    ['chunkOverlap', 'Chunk overlap', 'Text repeated between sections to preserve context.'],
    ['embeddingBatchSize', 'Embedding batch size', 'How many sections are prepared together.'],
    ['vectorBatchSize', 'Vector batch size', 'How many prepared sections are added to search at once.'],
  ];

  return (
    <details className="group mt-6 rounded-2xl border border-slate-200 bg-white/80 dark:border-slate-800 dark:bg-slate-900/70">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-4 sm:px-5">
        <span><span className="block text-sm font-semibold text-slate-900 dark:text-white">Advanced settings</span><span className="mt-0.5 block text-xs text-slate-500">Optional processing controls and developer tools</span></span>
        <ChevronDown aria-hidden="true" className="h-4 w-4 shrink-0 text-slate-500 transition-transform group-open:rotate-180" />
      </summary>
      <div className="border-t border-slate-200 p-4 sm:p-5 dark:border-slate-800">
        <div className="grid gap-4 sm:grid-cols-2">
          {fields.map(([key, label, explanation]) => (
            <div key={key}>
              <label htmlFor={`setting-${key}`} className="text-sm font-medium text-slate-800 dark:text-slate-200">{label}</label>
              <input id={`setting-${key}`} type="number" min={key === 'chunkOverlap' ? 0 : 1} step="1" value={settings[key]} onChange={(event) => setSettings((current) => ({ ...current, [key]: event.target.value === '' ? '' : Number(event.target.value) }))} aria-invalid={Boolean(invalid[key])} className="mt-1 h-10 w-full rounded-xl border border-slate-200 bg-white px-3 text-sm outline-none focus:border-indigo-500 dark:border-slate-700 dark:bg-slate-950" />
              <p className="mt-1 text-xs text-slate-500">{explanation}</p>
              {invalid[key] && <p className="mt-1 text-xs text-rose-600" role="alert">{invalid[key]}</p>}
            </div>
          ))}
        </div>
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-slate-500">Defaults: 800 / 120 / 32 / 32</p>
          <Button variant="outline" size="sm" onClick={onReset}>Reset to defaults</Button>
        </div>

        <div className="mt-6 border-t border-slate-200 pt-5 dark:border-slate-800">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Developer tools · Vector search</h3>
          <p className="mt-1 text-xs text-slate-500">Test similarity search against your prepared document library.</p>
          <div className="mt-3 grid gap-2 sm:grid-cols-[minmax(0,1fr)_150px_130px_auto]">
            <input value={searchQuery} onChange={(event) => setSearchQuery(event.target.value)} aria-label="Vector search query" placeholder="Search query" className="h-10 min-w-0 rounded-xl border border-slate-200 bg-white px-3 text-sm dark:border-slate-700 dark:bg-slate-950" />
            <select value={searchDocumentId} onChange={(event) => setSearchDocumentId(event.target.value)} aria-label="Filter vector search by document" className="h-10 min-w-0 rounded-xl border border-slate-200 bg-white px-3 text-sm dark:border-slate-700 dark:bg-slate-950">
              <option value="">All documents</option>
              {documents.map((document) => <option key={document.id} value={document.id}>{document.name}</option>)}
            </select>
            <input type="number" min="1" value={topK} onChange={(event) => setTopK(Math.max(1, Number(event.target.value) || 1))} aria-label="Maximum search results" className="h-10 min-w-0 rounded-xl border border-slate-200 bg-white px-3 text-sm dark:border-slate-700 dark:bg-slate-950" />
            <Button variant="outline" onClick={onSearch} disabled={searching || !searchQuery.trim()}>{searching ? 'Searching…' : 'Search'}</Button>
          </div>
          {results && (
            <div className="mt-4 space-y-3">
              <p className="text-xs text-slate-500">{results.result_count ?? 0} matching sections</p>
              {results.matches?.map((match) => (
                <div key={match.chunk_id} className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950">
                  <div className="flex flex-wrap items-center justify-between gap-2"><p className="text-sm font-medium text-slate-900 dark:text-white">{match.filename ?? 'Document'}</p><Badge tone="brand">Similarity {Number.isFinite(match.similarity) ? `${(match.similarity * 100).toFixed(1)}%` : '—'}</Badge></div>
                  <p className="mt-2 whitespace-pre-wrap wrap-break-word text-sm text-slate-600 dark:text-slate-300">{match.chunk_text}</p>
                </div>
              ))}
              {!results.matches?.length && <p className="text-sm text-slate-500">No matching sections found.</p>}
            </div>
          )}
        </div>

        <div className="mt-6 border-t border-slate-200 pt-5 dark:border-slate-800">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div><h3 className="text-sm font-semibold text-slate-900 dark:text-white">Vector index stats</h3><p className="mt-1 text-xs text-slate-500">A snapshot of the search index for your account.</p></div>
            <Button variant="outline" size="sm" onClick={onLoadStats} disabled={statsLoading}>{statsLoading ? 'Loading…' : 'Refresh stats'}</Button>
          </div>
          <dl className="mt-3 grid gap-2 sm:grid-cols-3">
            {[['Indexed documents', stats?.indexed_document_count], ['Vector count', stats?.vector_count], ['Collection', stats?.collection_name], ['Distance metric', stats?.distance_metric]].map(([label, value]) => (
              <div key={label} className="rounded-xl bg-slate-50 p-3 dark:bg-slate-950">
                <dt className="text-xs text-slate-500">{label}</dt>
                <dd className="mt-1 truncate text-sm font-medium text-slate-800 dark:text-slate-200">{value === undefined || value === null || value === '' ? '—' : value}</dd>
              </div>
            ))}
          </dl>
        </div>
      </div>
    </details>
  );
}
