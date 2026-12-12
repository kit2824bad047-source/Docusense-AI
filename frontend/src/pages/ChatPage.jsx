import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ArrowDown,
  ArrowUp,
  Bot,
  ChevronDown,
  MessageSquarePlus,
  PanelLeft,
  PanelLeftClose,
  RotateCcw,
  X,
} from 'lucide-react';
import Badge from '../components/common/Badge';
import Button from '../components/common/Button';
import ChatEmptyState from '../components/chat/ChatEmptyState';
import ChatMessage from '../components/chat/ChatMessage';
import ChatSidebar from '../components/chat/ChatSidebar';
import { useToast } from '../components/workspace/ToastProvider';
import { useAuth } from '../context/AuthContext';
import { markFirstChatMessageSent } from '../utils/onboarding';
import {
  createConversation,
  deleteConversation,
  getChatHealth,
  getCollectionStats,
  getConversation,
  listConversations,
  listDocuments,
  streamChat,
} from '../services/api';

/* ─── Error banner ───────────────────────────────────────────────────────── */
function ErrorBanner({ error, lastFailedQuestion, streaming, onRetry, onDismiss, hasIndexedDocuments }) {
  return (
    <div
      role="alert"
      className="animate-fade-in mx-3 mt-3 flex flex-wrap items-start justify-between gap-2 rounded-2xl border border-rose-200/80 bg-rose-50/90 px-4 py-3 text-sm text-rose-800 sm:mx-5 dark:border-rose-900/50 dark:bg-rose-950/35 dark:text-rose-200"
    >
      <div className="flex min-w-0 flex-1 items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-500 dark:text-rose-400" />
        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold sm:text-sm">{error}</p>
          {!hasIndexedDocuments && (
            <Link
              to="/workspace"
              className="mt-0.5 inline-block text-xs font-semibold underline hover:no-underline"
            >
              Add documents to get started →
            </Link>
          )}
        </div>
      </div>
      <div className="flex items-center gap-1.5">
        {lastFailedQuestion && !streaming && (
          <Button variant="outline" size="sm" onClick={onRetry}>
            <RotateCcw className="h-3 w-3" />
            Retry
          </Button>
        )}
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss error"
          className="rounded-xl p-1.5 text-rose-500 transition-colors hover:bg-rose-100 dark:text-rose-300 dark:hover:bg-rose-900/40 cursor-pointer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}

/* ─── Character counter ──────────────────────────────────────────────────── */
function CharCount({ length, max }) {
  const pct = length / max;
  const color =
    pct > 0.9 ? 'text-rose-600 dark:text-rose-400' : pct > 0.7 ? 'text-amber-700 dark:text-amber-300' : 'text-slate-600 dark:text-slate-300';
  if (length < max * 0.7) return null;
  return (
    <span className={`font-mono text-[11px] tabular-nums ${color}`}>
      {length}/{max}
    </span>
  );
}

/* ─── Main page ──────────────────────────────────────────────────────────── */
export default function ChatPage() {
  /* ── State ──────────────────────────────────────────────────────────── */
  const location = useLocation();
  const navigate = useNavigate();
  const { user } = useAuth();
  const [conversations,    setConversations]    = useState([]);
  const [documents,        setDocuments]        = useState([]);
  const [collectionStats,  setCollectionStats]  = useState(null);
  const [chatHealth,       setChatHealth]       = useState(null);
  const [healthLoading,    setHealthLoading]    = useState(true);

  const [activeConversation,     setActiveConversation]     = useState(null);
  const [messages,               setMessages]               = useState([]);
  const [question,               setQuestion]               = useState(location.state?.question || '');
  const [documentId,             setDocumentId]             = useState(location.state?.documentId || '');
  const [loading,                setLoading]                = useState(true);
  const [streaming,              setStreaming]              = useState(false);
  const [error,                  setError]                  = useState('');
  const [lastFailedQuestion,     setLastFailedQuestion]     = useState('');

  const [desktopSidebarOpen,  setDesktopSidebarOpen]  = useState(true);
  const [mobileSidebarOpen,   setMobileSidebarOpen]   = useState(false);
  const [expandedSources,     setExpandedSources]     = useState({});
  const [highlightedSourceKey, setHighlightedSourceKey] = useState('');
  const [showScrollBottom,    setShowScrollBottom]    = useState(false);
  const [docSelectOpen,       setDocSelectOpen]       = useState(false);

  const { addToast } = useToast();

  const scrollRef         = useRef(null);
  const textareaRef       = useRef(null);
  const userScrolledUpRef = useRef(false);
  const docSelectRef      = useRef(null);
  const sourceTimersRef   = useRef(new Set());

  /* ── Data fetching ──────────────────────────────────────────────────── */
  const refreshConversations = useCallback(async () => {
    const items = await listConversations();
    setConversations(items);
    return items;
  }, []);

  const refreshHealth = useCallback(async () => {
    setHealthLoading(true);
    try {
      const health = await getChatHealth();
      setChatHealth(health);
    } catch {
      setChatHealth(null);
    } finally {
      setHealthLoading(false);
    }
  }, []);

  const selectedDocument = useMemo(
    () => documents.find((d) => d.id === documentId) || null,
    [documents, documentId]
  );

  useEffect(() => {
    Promise.all([listConversations(), listDocuments()])
      .then(([convs, docs]) => { setConversations(convs); setDocuments(docs); })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));

    getCollectionStats().then(setCollectionStats).catch((e) => setError(e.message));
    refreshHealth();
  }, [refreshHealth]);

  useEffect(() => {
    if (loading || !documentId) return;
    if (!selectedDocument) {
      setDocumentId('');
      setError('The selected document is no longer available. Scope has been reset to your indexed documents.');
      return;
    }
    if (selectedDocument.processing_status !== 'indexed') {
      setDocumentId('');
      setError(`${selectedDocument.name} is not indexed yet. Prepare it in Workspace before selecting it for chat.`);
    }
  }, [documentId, loading, selectedDocument]);

  /* ── Auto-scroll ────────────────────────────────────────────────────── */
  useEffect(() => {
    const el = scrollRef.current;
    if (!el || userScrolledUpRef.current) return;
    el.scrollTo({ top: el.scrollHeight, behavior: streaming ? 'auto' : 'smooth' });
  }, [messages, streaming]);

  /* ── Textarea auto-resize ───────────────────────────────────────────── */
  useEffect(() => {
    const ta = textareaRef.current;
    if (!ta) return;
    ta.style.height = 'auto';
    ta.style.height = `${Math.min(ta.scrollHeight, 144)}px`;
  }, [question]);

  /* ── Close doc dropdown on outside click ───────────────────────────── */
  useEffect(() => {
    if (!docSelectOpen) return;
    function handler(e) {
      if (!docSelectRef.current?.contains(e.target)) setDocSelectOpen(false);
    }
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, [docSelectOpen]);

  /* ── Derived ────────────────────────────────────────────────────────── */
  const geminiReady = Boolean(chatHealth?.configured && chatHealth?.status === 'ready');
  const hasIndexedDocuments = documents.some((document) => document.processing_status === 'indexed');
  const assistantReady = Boolean(geminiReady && chatHealth?.retrieval_available);

  useEffect(() => () => {
    sourceTimersRef.current.forEach(clearTimeout);
    sourceTimersRef.current.clear();
  }, []);

  /* ── Scroll handler ─────────────────────────────────────────────────── */
  function handleTranscriptScroll() {
    const el = scrollRef.current;
    if (!el) return;
    const dist = el.scrollHeight - el.scrollTop - el.clientHeight;
    userScrolledUpRef.current = dist > 120;
    setShowScrollBottom(dist > 120);
  }

  function scrollToBottom() {
    userScrolledUpRef.current = false;
    setShowScrollBottom(false);
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }

  /* ── Conversation actions ───────────────────────────────────────────── */
  async function openConversation(id) {
    setError(''); setLastFailedQuestion(''); setMobileSidebarOpen(false);
    try {
      const conv = await getConversation(id);
      setActiveConversation(conv);
      setMessages(conv.messages || []);
      setDocumentId(conv.document_id || '');
      setExpandedSources({});
      setHighlightedSourceKey('');
      userScrolledUpRef.current = false;
    } catch (e) {
      setError(e.message);
    }
  }

  async function startConversation() {
    setError(''); setLastFailedQuestion(''); setMobileSidebarOpen(false);
    try {
      const conv = await createConversation('New conversation', documentId || null);
      setActiveConversation(conv);
      setMessages([]);
      setExpandedSources({});
      setHighlightedSourceKey('');
      userScrolledUpRef.current = false;
      await refreshConversations();
      textareaRef.current?.focus();
    } catch (e) {
      setError(e.message);
    }
  }

  async function removeConversation(id) {
    const conversation = conversations.find((item) => item.conversation_id === id);
    if (!conversation) return;
    setError('');
    try {
      await deleteConversation(id);
      setConversations((prev) => prev.filter((c) => c.conversation_id !== id));
      if (activeConversation?.conversation_id === id) {
        setActiveConversation(null);
        setMessages([]);
        setExpandedSources({});
        setHighlightedSourceKey('');
      }
      addToast('success', 'Conversation deleted.');
    } catch (e) {
      setError(e.message);
    }
  }

  function handleSelectDocument(id) {
    const requestedDocument = documents.find((item) => item.id === id);
    if (id && (!requestedDocument || requestedDocument.processing_status !== 'indexed')) {
      setError(
        requestedDocument
          ? `${requestedDocument.name} is not indexed yet. Prepare it in Workspace before selecting it for chat.`
          : 'That document is no longer available. Your scope has not been changed.'
      );
      setDocSelectOpen(false);
      return;
    }
    setDocumentId(id);
    setMobileSidebarOpen(false);
    setDocSelectOpen(false);
  }

  /* ── Chat streaming ─────────────────────────────────────────────────── */
  async function submitQuestionText(rawText) {
    const q = rawText.trim();
    if (!q || streaming || !hasIndexedDocuments) return;

    markFirstChatMessageSent(user?.id);
    setError(''); setLastFailedQuestion('');
    setQuestion('');
    setStreaming(true);
    userScrolledUpRef.current = false;
    setShowScrollBottom(false);

    let conversationId  = activeConversation?.conversation_id || null;
    const nowIso        = new Date().toISOString();
    const userId        = `user-${Date.now()}`;
    const assistantId   = `pending-${Date.now()}`;

    setMessages((prev) => [
      ...prev,
      { message_id: userId,       role: 'user',      content: q,  created_at: nowIso, sources: [] },
      { message_id: assistantId,  role: 'assistant', content: '', created_at: nowIso, sources: [], streaming: true, streaming_phase: 'searching' },
    ]);

    const opts = { document_id: documentId || null, conversation_id: conversationId, top_k: 5 };

    try {
      await streamChat(q, opts, async (eventName, payload) => {
        if (eventName === 'meta') {
          conversationId = payload.conversation_id;
          setActiveConversation((cur) => ({
            ...(cur || {}),
            conversation_id: payload.conversation_id,
            document_id: documentId || null,
          }));
          setMessages((prev) =>
            prev.map((m) =>
              m.message_id === assistantId
                ? {
                    ...m,
                    sources: payload.sources || [],
                    model_name: payload.model_name,
                    citation_status: payload.citation_status || 'pending',
                    streaming_phase: 'sources',
                  }
                : m
            )
          );
        } else if (eventName === 'token') {
          setMessages((prev) =>
            prev.map((m) =>
              m.message_id === assistantId
                ? {
                    ...m,
                    content: m.content + payload.text,
                    streaming_phase: 'writing',
                    citation_status: payload.citations_verified
                      ? 'verified'
                      : 'pending',
                  }
                : m
            )
          );
        } else if (eventName === 'done') {
          setMessages((prev) =>
            prev.map((m) =>
              m.message_id === assistantId
                ? { ...m, ...payload, message_id: assistantId, role: 'assistant', streaming: false }
                : m
            )
          );
          const updated = await getConversation(payload.conversation_id);
          setActiveConversation(updated);
          setMessages(updated.messages || []);
          await refreshConversations();
        }
      });
    } catch (e) {
      setError(e.message);
      setLastFailedQuestion(q);
      if (conversationId) {
        try {
          const saved = await getConversation(conversationId);
          setActiveConversation(saved);
          setMessages(saved.messages || []);
          await refreshConversations();
        } catch {
          setMessages((prev) => prev.filter((m) => m.message_id !== assistantId));
        }
      } else {
        setMessages((prev) => prev.filter((m) => ![userId, assistantId].includes(m.message_id)));
      }
    } finally {
      setStreaming(false);
    }
  }

  function handleFormSubmit(e) {
    e.preventDefault();
    submitQuestionText(question);
  }

  /* ── Source interactions ─────────────────────────────────────────────── */
  function handleToggleSource(key) {
    setExpandedSources((prev) => ({ ...prev, [key]: !prev[key] }));
  }

  function handleToggleAllSources(messageId, sources, expand) {
    setExpandedSources((prev) => {
      const next = { ...prev };
      sources.forEach((s) => { next[`${messageId}:${s.source_id}`] = expand; });
      return next;
    });
  }

  function handleCitationClick(source, messageId) {
    const key = `${messageId}:${source.source_id}`;
    setExpandedSources((prev) => ({ ...prev, [key]: true }));
    setHighlightedSourceKey(key);
    const scrollTimer = setTimeout(() => {
      sourceTimersRef.current.delete(scrollTimer);
      document.getElementById(`source-${messageId}-${source.source_id}`)
        ?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 50);
    const highlightTimer = setTimeout(() => {
      sourceTimersRef.current.delete(highlightTimer);
      setHighlightedSourceKey((cur) => (cur === key ? '' : cur));
    }, 2200);
    sourceTimersRef.current.add(scrollTimer);
    sourceTimersRef.current.add(highlightTimer);
  }

  /* ─────────────────────────────────────────────────────────────────────
     Render
  ──────────────────────────────────────────────────────────────────────── */
  return (
    <div className="mx-auto flex h-[calc(100vh-4rem)] min-h-0 w-full max-w-[1600px] flex-col overflow-hidden sm:px-4 sm:py-3 lg:px-6">

      {/* ── Chat panel ───────────────────────────────────────────────── */}
      <div
        className={`grid min-h-0 flex-1 overflow-hidden border-slate-200/80 bg-white/90 shadow-sm backdrop-blur-sm sm:rounded-2xl sm:border dark:border-slate-800/80 dark:bg-slate-950/90 ${
          desktopSidebarOpen
            ? 'lg:grid-cols-[280px_minmax(0,1fr)]'
            : 'lg:grid-cols-[minmax(0,1fr)]'
        }`}
      >
        {/* Sidebar */}
        {(desktopSidebarOpen || mobileSidebarOpen) && (
          <ChatSidebar
            conversations={conversations}
            documents={documents}
            collectionStats={collectionStats}
            chatHealth={chatHealth}
            healthLoading={healthLoading}
            onRefreshHealth={refreshHealth}
            activeConversationId={activeConversation?.conversation_id || null}
            selectedDocumentId={documentId}
            loading={loading}
            mobileOpen={mobileSidebarOpen}
            onCloseMobile={() => setMobileSidebarOpen(false)}
            onNewConversation={startConversation}
            onSelectConversation={openConversation}
            onDeleteConversation={removeConversation}
            onSelectDocument={handleSelectDocument}
          />
        )}

        {/* ── Main chat area ─────────────────────────────────────────── */}
        <section className="relative flex min-h-0 min-w-0 flex-col">

          {/* Chat Header */}
          <header className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-slate-200/70 bg-white/95 px-3 py-2.5 sm:px-4 dark:border-slate-800/70 dark:bg-slate-950/95">
            <div className="flex min-w-0 items-center gap-2">
              {/* Mobile sidebar toggle */}
              <button
                type="button"
                onClick={() => setMobileSidebarOpen(true)}
                aria-label="Open sidebar"
                className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-200/80 bg-white text-slate-500 transition-colors hover:bg-slate-50 hover:text-slate-800 lg:hidden dark:border-slate-700/80 dark:bg-slate-900 dark:text-slate-400 dark:hover:bg-slate-800 cursor-pointer"
              >
                <PanelLeft className="h-4 w-4" />
              </button>

              {/* Desktop sidebar toggle */}
              <button
                type="button"
                onClick={() => setDesktopSidebarOpen((v) => !v)}
                aria-label={desktopSidebarOpen ? 'Collapse sidebar' : 'Expand sidebar'}
                className="hidden h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-200/80 bg-white text-slate-500 transition-colors hover:bg-slate-50 hover:text-slate-800 lg:inline-flex dark:border-slate-700/80 dark:bg-slate-900 dark:text-slate-400 dark:hover:bg-slate-800 cursor-pointer"
              >
                {desktopSidebarOpen
                  ? <PanelLeftClose className="h-4 w-4" />
                  : <PanelLeft      className="h-4 w-4" />
                }
              </button>

              {/* Bot icon */}
              <div className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600 sm:flex dark:bg-indigo-950/60 dark:text-indigo-400">
                <Bot className="h-4 w-4" />
              </div>

              {/* Title + scope */}
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <h1 className="truncate text-sm font-semibold text-slate-900 dark:text-white">
                    {activeConversation?.title || 'DocuSense AI Chat'}
                  </h1>
                  {assistantReady && (
                    <Badge
                      tone="success"
                      dot
                      className="hidden text-[11px] md:inline-flex"
                      title={chatHealth.model_name || 'AI assistant'}
                    >
                      AI ready
                    </Badge>
                  )}
                </div>
                <p className="truncate text-[11px] text-slate-600 dark:text-slate-300">
                  {selectedDocument
                    ? `Scoped · ${selectedDocument.name}`
                    : 'All your indexed documents'}
                </p>
              </div>
            </div>

            {/* Right controls */}
            <div className="flex items-center gap-2">
              {/* Document scope dropdown */}
              <div className="relative" ref={docSelectRef}>
                <button
                  type="button"
                  onClick={() => setDocSelectOpen((v) => !v)}
                  aria-label="Choose document scope"
                  aria-expanded={docSelectOpen}
                  className="inline-flex h-9 max-w-44 items-center gap-1.5 rounded-xl border border-slate-200/80 bg-white px-3 text-xs font-medium text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-50 sm:max-w-56 dark:border-slate-700/80 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800 cursor-pointer"
                >
                  <span className="truncate">
                    {selectedDocument ? selectedDocument.name : 'All your documents'}
                  </span>
                  <ChevronDown className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                </button>

                {docSelectOpen && (
                  <div className="animate-scale-in absolute right-0 top-full z-30 mt-1.5 w-64 overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-xl dark:border-slate-700/80 dark:bg-slate-900">
                    <div className="max-h-64 overflow-y-auto">
                      <button
                        type="button"
                        onClick={() => handleSelectDocument('')}
                        className={`flex w-full items-center gap-2 px-3.5 py-2.5 text-left text-xs transition-colors hover:bg-slate-50 dark:hover:bg-slate-800 cursor-pointer ${
                          documentId === '' ? 'bg-indigo-50/80 text-indigo-700 dark:bg-indigo-950/40 dark:text-indigo-300' : 'text-slate-700 dark:text-slate-300'
                        }`}
                      >
                        <span className="flex-1 font-medium">All your indexed documents</span>
                        {documentId === '' && <span className="text-indigo-500">✓</span>}
                      </button>
                      {documents.map((doc) => (
                        <button
                          key={doc.id}
                          type="button"
                          onClick={() => handleSelectDocument(doc.id)}
                          disabled={doc.processing_status !== 'indexed'}
                          aria-label={`${doc.name}${doc.processing_status === 'indexed' ? '' : ' — not ready for chat'}`}
                          className={`flex w-full items-center gap-2 px-3.5 py-2.5 text-left text-xs transition-colors hover:bg-slate-50 dark:hover:bg-slate-800 cursor-pointer ${
                            documentId === doc.id ? 'bg-indigo-50/80 text-indigo-700 dark:bg-indigo-950/40 dark:text-indigo-300' : 'text-slate-700 dark:text-slate-300'
                          } disabled:cursor-not-allowed disabled:opacity-50`}
                        >
                          <span className="min-w-0 flex-1 truncate font-medium">{doc.name}</span>
                          <span className="shrink-0 font-mono text-[11px] uppercase text-slate-600 dark:text-slate-300">{doc.processing_status === 'indexed' ? doc.file_type : 'Not ready'}</span>
                          {documentId === doc.id && <span className="shrink-0 text-indigo-500">✓</span>}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              <Button
                variant="outline"
                size="sm"
                onClick={startConversation}
                className="hidden sm:inline-flex"
              >
                <MessageSquarePlus className="h-3.5 w-3.5" />
                New
              </Button>
            </div>
          </header>

          {/* Error banner */}
          {error && (
            <ErrorBanner
              error={error}
              lastFailedQuestion={lastFailedQuestion}
              streaming={streaming}
              onRetry={() => submitQuestionText(lastFailedQuestion)}
              onDismiss={() => setError('')}
              hasIndexedDocuments={hasIndexedDocuments}
            />
          )}

          {/* Transcript */}
          <div
            ref={scrollRef}
            onScroll={handleTranscriptScroll}
            className="custom-scrollbar min-h-0 flex-1 overflow-y-auto px-3 py-6 sm:px-5"
          >
            <div className="mx-auto max-w-3xl space-y-5">
              {messages.length === 0 ? (
                <ChatEmptyState
                  documents={documents}
                  selectedDocument={selectedDocument}
                  chatHealth={chatHealth}
                  onTrySample={() => {
                    const sample = documents.find((document) => document.name === 'docusense-sample-policy.txt');
                    if (sample?.processing_status === 'indexed') {
                      handleSelectDocument(sample.id);
                    } else {
                      navigate('/workspace', { state: { trySample: true } });
                    }
                  }}
                  onSelectPrompt={(p) => {
                    setQuestion(p);
                    textareaRef.current?.focus();
                  }}
                />
              ) : (
                messages.map((msg) => (
                  <ChatMessage
                    key={msg.message_id}
                    message={msg}
                    onCitationClick={handleCitationClick}
                    expandedSources={expandedSources}
                    onToggleSource={handleToggleSource}
                    onToggleAllSources={handleToggleAllSources}
                    highlightedSourceKey={highlightedSourceKey}
                    onFeedback={addToast}
                  />
                ))
              )}
            </div>
          </div>

          {/* Scroll-to-bottom pill */}
          <div
            className={`pointer-events-none absolute inset-x-0 bottom-28 z-20 flex justify-center transition-all duration-200 ${
              showScrollBottom ? 'translate-y-0 opacity-100' : 'translate-y-2 opacity-0'
            }`}
            aria-hidden={!showScrollBottom}
          >
            <button
              type="button"
              onClick={scrollToBottom}
              aria-label="Jump to latest message"
              tabIndex={showScrollBottom ? 0 : -1}
              className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-slate-200/80 bg-white/95 px-3.5 py-1.5 text-xs font-medium text-slate-700 shadow-md backdrop-blur-sm transition-all hover:border-indigo-300 hover:text-indigo-600 focus-visible:outline-indigo-500 dark:border-slate-700/80 dark:bg-slate-900/95 dark:text-slate-200 dark:hover:border-indigo-700 cursor-pointer"
            >
              <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
              Jump to latest
            </button>
          </div>

          {/* Message composer */}
          <form
            onSubmit={handleFormSubmit}
            className="shrink-0 border-t border-slate-200/70 bg-white/95 px-3 py-3 sm:px-5 sm:py-4 dark:border-slate-800/70 dark:bg-slate-950/95"
          >
            <div className="mx-auto max-w-3xl">
              <div className="composer-ring flex items-end gap-2 rounded-2xl border border-slate-300/70 bg-white p-2 transition-all dark:border-slate-700/70 dark:bg-slate-900">
                <textarea
                  ref={textareaRef}
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      e.currentTarget.form?.requestSubmit();
                    }
                  }}
                  rows={1}
                  maxLength={5000}
                  disabled={streaming || loading || !hasIndexedDocuments}
                  placeholder={
                    !hasIndexedDocuments
                      ? 'Upload a document to start chatting'
                      : selectedDocument
                      ? `Ask about "${selectedDocument.name}"…`
                      : 'Ask a question about your indexed documents…'
                  }
                  aria-label="Your message"
                  aria-describedby={!hasIndexedDocuments ? 'composer-disabled-reason' : undefined}
                  className="custom-scrollbar max-h-40 min-h-10 flex-1 resize-none bg-transparent px-2.5 py-2 text-sm text-slate-900 outline-none placeholder:text-slate-500 disabled:cursor-not-allowed disabled:opacity-70 dark:text-slate-100 dark:placeholder:text-slate-400"
                />
                <Button
                  type="submit"
                  loading={streaming}
                  disabled={loading || !hasIndexedDocuments || !question.trim()}
                  aria-label={streaming ? 'Generating response' : 'Send message'}
                  className="h-10 w-10 shrink-0 rounded-xl p-0"
                >
                  {!streaming && <ArrowUp className="h-4 w-4" />}
                </Button>
              </div>

              {/* Hint bar */}
              <div className="mt-1.5 flex items-center justify-between gap-2 px-1 text-[11px] text-slate-600 dark:text-slate-300">
                {!hasIndexedDocuments ? (
                  <span id="composer-disabled-reason" className="text-slate-600 dark:text-slate-300">
                    {loading
                      ? 'Loading your documents…'
                      : <Link to="/workspace" className="font-medium text-indigo-700 hover:underline dark:text-indigo-300">Upload a document to start chatting</Link>}
                  </span>
                ) : (
                  <>
                    <span className="hidden text-slate-600 dark:text-slate-300 sm:block">
                      Enter to send · Shift+Enter for a new line
                    </span>
                    <span className="text-slate-600 dark:text-slate-300 sm:hidden">Enter to send</span>
                  </>
                )}
                <div className="flex items-center gap-2">
                  <CharCount length={question.length} max={5000} />
                </div>
              </div>
            </div>
          </form>
        </section>
      </div>
    </div>
  );
}
