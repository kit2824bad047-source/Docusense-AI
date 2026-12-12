import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowUpDown, FileText, Info, Search, X } from 'lucide-react';
import Badge from '../components/common/Badge';
import Button from '../components/common/Button';
import Card from '../components/common/Card';
import { useToast } from '../components/workspace/ToastProvider';
import OnboardingChecklist from '../components/workspace/OnboardingChecklist';
import { useAuth } from '../context/AuthContext';
import {
  AdvancedSettings, DocumentCard, EmptyState, formatSize, relativeDate, UploadDropzone,
} from '../components/workspace/WorkspaceComponents';
import useDocumentPipeline from '../components/workspace/useDocumentPipeline';
import {
  deleteDocument, getCollectionStats, getDocument, listDocuments,
  semanticSearch, uploadDocuments,
} from '../services/api';
import { SAMPLE_DOCUMENT_NAME, SAMPLE_QUESTIONS, fetchSampleDocument } from './SampleDocument';

const MAX_SIZE = 25 * 1024 * 1024;
const MAX_FILES = 10;

const DEFAULT_SETTINGS = {
  chunkSize: 800,
  chunkOverlap: 120,
  embeddingBatchSize: 32,
  vectorBatchSize: 32,
};

function validateFile(file) {
  const extension = file.name.includes('.') ? file.name.split('.').pop().toLowerCase() : '';
  if (!['pdf', 'docx', 'txt'].includes(extension)) return 'Choose a PDF, DOCX, or TXT file.';
  if (file.size > MAX_SIZE) return 'This file is larger than 25 MB.';
  if (file.size === 0) return 'This file is empty.';
  return '';
}

function WorkspaceContent() {
  const inputRef = useRef(null);
  const mounted = useRef(true);
  const sampleRequestHandled = useRef(false);
  const location = useLocation();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { addToast } = useToast();
  const [documents, setDocuments] = useState([]);
  const [files, setFiles] = useState([]);
  const [dragActive, setDragActive] = useState(false);
  const [progress, setProgress] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [pipelineBatchRunning, setPipelineBatchRunning] = useState(false);
  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('All');
  const [sort, setSort] = useState('newest');
  const [loading, setLoading] = useState(true);
  const [documentsLoaded, setDocumentsLoaded] = useState(false);
  const [preview, setPreview] = useState(null);
  const [settings, setSettings] = useState(DEFAULT_SETTINGS);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchDocumentId, setSearchDocumentId] = useState('');
  const [topK, setTopK] = useState(5);
  const [searching, setSearching] = useState(false);
  const [searchResults, setSearchResults] = useState(null);
  const [collectionStats, setCollectionStats] = useState(null);
  const [statsLoading, setStatsLoading] = useState(false);
  const [sampleRunning, setSampleRunning] = useState(false);
  const [sampleError, setSampleError] = useState('');
  const [sampleRunId, setSampleRunId] = useState('');

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const refreshDocuments = useCallback(async (showLoading = false) => {
    if (showLoading && mounted.current) setLoading(true);
    try {
      const items = await listDocuments();
      if (mounted.current) {
        setDocuments(items);
        setDocumentsLoaded(true);
      }
    } catch (error) {
      if (mounted.current) addToast('error', error.message || 'Could not load your documents.');
    } finally {
      if (showLoading && mounted.current) setLoading(false);
    }
  }, [addToast]);

  useEffect(() => {
    let active = true;
    listDocuments()
      .then((items) => {
        if (active) {
          setDocuments(items);
          setDocumentsLoaded(true);
        }
      })
      .catch((error) => { if (active) addToast('error', error.message || 'Could not load your documents.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [addToast]);

  const { progressById, runDocument } = useDocumentPipeline({
    settings,
    refreshDocuments,
    onIndexed: (document) => addToast('success', `${document.name} is ready to chat.`),
  });

  const sampleDocument = documents.find((document) => document.name === SAMPLE_DOCUMENT_NAME) || null;

  async function handleTrySample() {
    if (uploading || pipelineBatchRunning || sampleRunning) return;
    setSampleError('');
    if (sampleDocument?.processing_status === 'indexed') {
      navigate('/chat', { state: { documentId: sampleDocument.id } });
      return;
    }

    setSampleRunning(true);
    try {
      let document = sampleDocument;
      if (!document) {
        const file = await fetchSampleDocument();
        const response = await uploadDocuments([file]);
        document = response.documents?.[0];
        if (!document) throw new Error('The sample document upload returned no document.');
        setDocuments((current) => [document, ...current.filter((item) => item.id !== document.id)]);
        addToast('success', 'Sample uploaded. Preparing it for chat.');
      }
      setSampleRunId(document.id);
      if (document.processing_status !== 'indexed') {
        await runDocument(document);
      }
      await refreshDocuments();
    } catch (error) {
      setSampleError(error.message || 'The sample could not be prepared. Please try again.');
      addToast('error', error.message || 'The sample could not be prepared.');
    } finally {
      setSampleRunning(false);
    }
  }

  useEffect(() => {
    if (!loading && documentsLoaded && location.state?.trySample && !sampleRequestHandled.current) {
      sampleRequestHandled.current = true;
      navigate('/workspace', { replace: true, state: null });
      handleTrySample();
    }
  }, [documentsLoaded, loading, location.state, navigate]);

  const validation = useMemo(() => {
    const errors = {};
    for (const key of ['chunkSize', 'chunkOverlap', 'embeddingBatchSize', 'vectorBatchSize']) {
      const value = Number(settings[key]);
      if (settings[key] === '' || !Number.isInteger(value) || value < (key === 'chunkOverlap' ? 0 : 1)) errors[key] = 'Enter a valid whole number.';
    }
    if (!errors.chunkSize && !errors.chunkOverlap && Number(settings.chunkOverlap) >= Number(settings.chunkSize)) {
      errors.chunkOverlap = 'Overlap must be smaller than the chunk size.';
    }
    return errors;
  }, [settings]);

  const continueProcessing = useCallback((document) => {
    if (Object.keys(validation).length) {
      addToast('error', 'Check the advanced settings before processing this document.');
      return;
    }
    runDocument(document);
  }, [addToast, runDocument, validation]);

  function chooseFiles(incomingFiles) {
    if (uploading || pipelineBatchRunning || sampleRunning) return;
    const incoming = Array.from(incomingFiles || []);
    const availableCount = Math.max(0, MAX_FILES - files.length);
    const candidates = incoming.slice(0, availableCount);
    const accepted = [];
    const messages = [];
    for (const file of candidates) {
      const error = validateFile(file);
      if (error) messages.push(`${file.name}: ${error}`);
      else accepted.push(file);
    }
    if (incoming.length > availableCount) messages.push(`You can select up to ${MAX_FILES} files at a time.`);
    setFiles((current) => [...current, ...accepted]);
    if (messages.length) addToast('error', messages.join(' '));
  }

  async function uploadAndProcess() {
    if (!files.length || uploading || pipelineBatchRunning || sampleRunning) return;
    if (Object.keys(validation).length) {
      addToast('error', 'Check the advanced settings before uploading.');
      return;
    }
    setUploading(true);
    setProgress(0);
    try {
      const response = await uploadDocuments(files, (event) => {
        if (mounted.current && event.total) setProgress(Math.round((event.loaded * 100) / event.total));
      });
      if (!mounted.current) return;
      const uploaded = response.documents || [];
      setDocuments((current) => [...uploaded, ...current.filter((item) => !uploaded.some((newItem) => newItem.id === item.id))]);
      setFiles([]);
      setProgress(100);
      addToast('success', `${uploaded.length} ${uploaded.length === 1 ? 'document' : 'documents'} uploaded. Processing started.`);
      setPipelineBatchRunning(true);
      setUploading(false);
      for (const document of uploaded) {
        if (!mounted.current) break;
        await runDocument(document);
      }
      await refreshDocuments();
    } catch (error) {
      if (mounted.current) addToast('error', error.message || 'Upload failed. Please try again.');
      await refreshDocuments();
    } finally {
      if (mounted.current) {
        setUploading(false);
        setPipelineBatchRunning(false);
      }
    }
  }

  async function removeDocument(document) {
    try {
      await deleteDocument(document.id);
      if (!mounted.current) return;
      setDocuments((current) => current.filter((item) => item.id !== document.id));
      if (preview?.id === document.id) setPreview(null);
      addToast('success', `${document.name} was deleted.`);
    } catch (error) {
      if (mounted.current) addToast('error', error.message || 'Could not delete this document.');
    }
  }

  async function openPreview(document) {
    try {
      const result = await getDocument(document.id);
      if (mounted.current) setPreview(result);
    } catch (error) {
      if (mounted.current) addToast('error', error.message || 'Could not open this document.');
    }
  }

  async function loadStats() {
    if (!mounted.current) return;
    setStatsLoading(true);
    try {
      const stats = await getCollectionStats();
      if (mounted.current) setCollectionStats(stats);
    } catch (error) {
      if (mounted.current) addToast('error', error.message || 'Could not load search status.');
    } finally {
      if (mounted.current) setStatsLoading(false);
    }
  }

  useEffect(() => { loadStats(); }, []);

  async function searchVectors() {
    if (!mounted.current) return;
    setSearching(true);
    try {
      const result = await semanticSearch(searchQuery.trim(), searchDocumentId || null, topK);
      if (mounted.current) setSearchResults(result);
    } catch (error) {
      if (mounted.current) addToast('error', error.message || 'Vector search failed.');
    } finally {
      if (mounted.current) setSearching(false);
    }
  }

  const visibleDocuments = documents
    .filter((document) => document.name.toLowerCase().includes(search.toLowerCase()))
    .filter((document) => typeFilter === 'All' || document.file_type === typeFilter)
    .sort((a, b) => sort === 'name'
      ? a.name.localeCompare(b.name)
      : new Date(b.uploaded_at).getTime() - new Date(a.uploaded_at).getTime());
  const readyCount = documents.filter((document) => document.processing_status === 'indexed').length;
  const processingCount = documents.filter((document) => !['indexed', 'processing_failed'].includes(document.processing_status)).length;

  return (
    <main className="mx-auto w-full max-w-5xl px-4 py-7 sm:px-6 lg:py-10">
      <header className="mb-6">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white sm:text-3xl">Your documents</h1>
          <Badge tone="brand">Private library</Badge>
        </div>
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">Upload your files and we’ll prepare them for a conversation.</p>
        <div className="mt-4 flex flex-wrap items-center gap-x-2 gap-y-1 rounded-xl border border-slate-200 bg-white/70 px-4 py-3 text-sm text-slate-600 dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-300" aria-live="polite">
          <span className="font-semibold text-slate-900 dark:text-white">{documents.length} {documents.length === 1 ? 'document' : 'documents'}</span>
          <span aria-hidden="true">·</span><span>{readyCount} ready to chat</span>
          <span aria-hidden="true">·</span><span>{processingCount} processing</span>
        </div>
      </header>

      <OnboardingChecklist documents={documents} indexedCount={readyCount} loading={loading || !documentsLoaded} accountId={user?.id} />

      <UploadDropzone
        inputRef={inputRef}
        files={files}
        onFiles={chooseFiles}
        onRemove={(index) => setFiles((current) => current.filter((_, fileIndex) => fileIndex !== index))}
        onUpload={uploadAndProcess}
        dragActive={dragActive}
        setDragActive={setDragActive}
        uploading={uploading}
        busy={uploading || pipelineBatchRunning || sampleRunning}
        progress={progress}
      />

      <div className="mt-4 flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white/70 p-4 dark:border-slate-800 dark:bg-slate-900/60 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
            <FileText className="h-4 w-4" aria-hidden="true" />
          </span>
          <div>
            <p className="text-sm font-semibold text-slate-900 dark:text-white">Want to try it first?</p>
            <p className="mt-0.5 text-xs leading-relaxed text-slate-600 dark:text-slate-300">Use a short fictional company policy. It stays in your library until you delete it.</p>
            <Link to="/privacy" className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-indigo-700 underline-offset-4 hover:underline dark:text-indigo-300">
              <Info className="h-3 w-3" aria-hidden="true" /> How we handle your files
            </Link>
          </div>
        </div>
        <Button
          variant="outline"
          className="shrink-0"
          onClick={handleTrySample}
          disabled={uploading || pipelineBatchRunning || sampleRunning}
          loading={sampleRunning}
        >
          {sampleRunning ? 'Preparing sample…' : sampleDocument ? 'Open sample' : 'Try a sample document'}
        </Button>
      </div>
      {sampleError && <p role="alert" className="mt-2 text-sm text-rose-700 dark:text-rose-300">{sampleError}</p>}
      {sampleDocument?.processing_status === 'indexed' && (
        <Card className={`mt-4 border-emerald-200/80 bg-emerald-50/60 p-4 dark:border-emerald-900/60 dark:bg-emerald-950/20 ${sampleRunId === sampleDocument.id ? 'animate-fade-up' : ''}`}>
          <div className="flex items-start gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-emerald-100 text-emerald-700 dark:bg-emerald-900/50 dark:text-emerald-300">
              <FileText className="h-4 w-4" aria-hidden="true" />
            </span>
            <div className="min-w-0 flex-1">
              <h2 className="text-sm font-bold text-slate-900 dark:text-white">Ready! Try asking:</h2>
              <ul className="mt-2 flex flex-wrap gap-2">
                {SAMPLE_QUESTIONS.map((question) => (
                  <li key={question}>
                    <button
                      type="button"
                      onClick={() => navigate('/chat', { state: { documentId: sampleDocument.id, question } })}
                      className="rounded-xl border border-emerald-200 bg-white px-3 py-2 text-left text-xs font-medium text-slate-800 transition-colors hover:border-indigo-300 hover:text-indigo-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-indigo-500 dark:border-emerald-900/70 dark:bg-slate-900 dark:text-slate-200 dark:hover:text-indigo-300"
                    >
                      {question}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </Card>
      )}

      <section id="library" className="mt-8">
        <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div><h2 className="text-lg font-semibold text-slate-900 dark:text-white">Document library</h2><p className="mt-1 text-xs text-slate-500">{documents.length} stored</p></div>
          <div className="grid grid-cols-2 gap-2 sm:flex">
            <div className="relative col-span-2 sm:col-span-1 sm:w-56">
              <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
              <input value={search} onChange={(event) => setSearch(event.target.value)} aria-label="Search documents" placeholder="Search documents" className="h-9 w-full rounded-xl border border-slate-200 bg-white pl-9 pr-3 text-sm outline-none focus:border-indigo-500 dark:border-slate-800 dark:bg-slate-900" />
            </div>
            <select aria-label="Filter by file type" value={typeFilter} onChange={(event) => setTypeFilter(event.target.value)} className="h-9 rounded-xl border border-slate-200 bg-white px-3 text-sm dark:border-slate-800 dark:bg-slate-900"><option>All</option><option>PDF</option><option>DOCX</option><option>TXT</option></select>
            <label className="sr-only" htmlFor="document-sort">Sort documents</label>
            <div className="relative">
              <ArrowUpDown className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
              <select id="document-sort" aria-label="Sort documents" value={sort} onChange={(event) => setSort(event.target.value)} className="h-9 w-full rounded-xl border border-slate-200 bg-white pl-9 pr-3 text-sm dark:border-slate-800 dark:bg-slate-900"><option value="newest">Newest</option><option value="name">Name</option></select>
            </div>
          </div>
        </div>

        {loading ? (
          <div className="grid gap-3 md:grid-cols-2">
            {[0, 1, 2, 3].map((item) => <Card key={item} className="p-4"><div className="flex gap-3"><div className="skeleton h-11 w-11 shrink-0" /><div className="min-w-0 flex-1"><div className="skeleton h-4 w-3/4" /><div className="skeleton mt-2 h-3 w-1/2" /></div></div><div className="skeleton mt-5 h-8 w-full" /><div className="skeleton mt-4 h-9 w-2/3" /></Card>)}
          </div>
        ) : visibleDocuments.length === 0 ? (
          <EmptyState
            onUpload={() => inputRef.current?.click()}
            onTrySample={handleTrySample}
            hasSample={Boolean(sampleDocument)}
            sampleLoading={sampleRunning}
            filtered={Boolean(documents.length && (search || typeFilter !== 'All'))}
          />
        ) : (
          <div className="grid min-w-0 gap-3 md:grid-cols-2">
            {visibleDocuments.map((document, index) => (
              <DocumentCard
                  key={document.id}
                  document={document}
                  progress={progressById[document.id]}
                  stagger={index + 1}
                  onContinue={continueProcessing}
                  onRetry={continueProcessing}
                  onDelete={removeDocument}
                  onPreview={openPreview}
                  navigate={navigate}
                />
            ))}
          </div>
        )}
      </section>

      <AdvancedSettings
        settings={settings}
        setSettings={setSettings}
        onReset={() => setSettings(DEFAULT_SETTINGS)}
        invalid={validation}
        documents={documents}
        searchQuery={searchQuery}
        setSearchQuery={setSearchQuery}
        searchDocumentId={searchDocumentId}
        setSearchDocumentId={setSearchDocumentId}
        topK={topK}
        setTopK={setTopK}
        onSearch={searchVectors}
        searching={searching}
        results={searchResults}
        stats={collectionStats}
        statsLoading={statsLoading}
        onLoadStats={loadStats}
      />

      {preview && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm" role="presentation" onMouseDown={() => setPreview(null)}>
          <section role="dialog" aria-modal="true" aria-labelledby="preview-title" className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-xl dark:border-slate-700 dark:bg-slate-900" onMouseDown={(event) => event.stopPropagation()}>
            <div className="flex items-start justify-between gap-4"><div className="min-w-0"><Badge tone="brand">{preview.file_type || 'Document'}</Badge><h2 id="preview-title" title={preview.name} className="mt-3 truncate text-lg font-semibold text-slate-900 dark:text-white">{preview.name}</h2></div><button type="button" onClick={() => setPreview(null)} aria-label="Close preview" className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"><X className="h-5 w-5" /></button></div>
            <dl className="mt-5 grid grid-cols-2 gap-3"><div className="rounded-xl bg-slate-50 p-3 dark:bg-slate-950"><dt className="text-xs text-slate-500">File size</dt><dd className="mt-1 text-sm font-medium">{formatSize(preview.size)}</dd></div><div className="rounded-xl bg-slate-50 p-3 dark:bg-slate-950"><dt className="text-xs text-slate-500">Uploaded</dt><dd className="mt-1 text-sm font-medium">{relativeDate(preview.uploaded_at)}</dd></div></dl>
          </section>
        </div>
      )}
    </main>
  );
}

export default function WorkspacePage() {
  return <WorkspaceContent />;
}
