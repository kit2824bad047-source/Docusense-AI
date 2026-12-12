import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Check,
  ChevronRight,
  FileText,
  FolderOpen,
  Layers,
  MessageSquare,
  MessageSquarePlus,
  RefreshCw,
  Search,
  Trash2,
  X,
  Zap,
} from 'lucide-react';
import Button from '../common/Button';

function formatRelativeTime(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  const diffSec = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
  if (diffSec < 60) return 'Just now';
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
  return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' }).format(date);
}

function conversationGroup(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Earlier';
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const yesterday = new Date(today);
  yesterday.setDate(yesterday.getDate() - 1);
  if (date >= today) return 'Today';
  if (date >= yesterday) return 'Yesterday';
  return 'Earlier';
}

function SkeletonRow() {
  return (
    <div className="flex items-center gap-2.5 rounded-xl px-2.5 py-2.5" aria-hidden="true">
      <div className="skeleton h-7 w-7 rounded-lg" />
      <div className="flex-1 space-y-1.5">
        <div className="skeleton h-2.5 w-3/4 rounded" />
        <div className="skeleton h-2 w-1/2 rounded" />
      </div>
    </div>
  );
}

export default function ChatSidebar({
  conversations = [],
  documents = [],
  collectionStats = null,
  chatHealth = null,
  healthLoading = false,
  onRefreshHealth,
  activeConversationId = null,
  selectedDocumentId = '',
  loading = false,
  mobileOpen = false,
  onCloseMobile,
  onNewConversation,
  onSelectConversation,
  onDeleteConversation,
  onSelectDocument,
}) {
  const [searchQuery, setSearchQuery] = useState('');
  const [confirmingId, setConfirmingId] = useState(null);

  const groupedConversations = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    const groups = [
      { title: 'Today', conversations: [] },
      { title: 'Yesterday', conversations: [] },
      { title: 'Earlier', conversations: [] },
    ];
    conversations
      .filter((item) => String(item.title || '').toLowerCase().includes(query))
      .forEach((item) => {
        groups.find((group) => group.title === conversationGroup(item.updated_at))
          ?.conversations.push(item);
      });
    return groups.filter((group) => group.conversations.length > 0);
  }, [conversations, searchQuery]);

  const documentNameMap = useMemo(() => {
    const map = new Map();
    documents.forEach((doc) => map.set(doc.id, doc.name));
    return map;
  }, [documents]);

  const assistantReady = Boolean(
    chatHealth?.configured &&
    chatHealth?.status === 'ready' &&
    chatHealth?.retrieval_available
  );
  const technicalDetails = chatHealth
    ? `${chatHealth.model_name || 'Model unavailable'} · ${chatHealth.status || 'status unavailable'} · retrieval ${chatHealth.retrieval_available ? 'available' : 'unavailable'}`
    : healthLoading ? 'Checking assistant status' : 'Assistant status unavailable';

  const content = (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-center gap-2 border-b border-slate-200/80 p-3 dark:border-slate-800/80">
        <Button onClick={onNewConversation} className="flex-1 justify-center text-xs" size="sm">
          <MessageSquarePlus className="h-3.5 w-3.5" />
          New Chat
        </Button>
        {mobileOpen && (
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="Close sidebar"
            className="inline-flex h-8 w-8 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 transition-colors hover:bg-slate-50 hover:text-slate-900 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700 cursor-pointer"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      <div className="custom-scrollbar min-h-0 flex-1 overflow-y-auto">
        <section className="p-3" aria-label="Conversations">
          <div className="mb-2 flex items-center justify-between px-1">
            <span className="text-[11px] font-semibold uppercase tracking-widest text-slate-600 dark:text-slate-300">
              Chats
            </span>
            <span className="rounded-full bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-300">
              {conversations.length}
            </span>
          </div>

          {conversations.length > 3 && (
            <div className="relative mb-2.5">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-500 dark:text-slate-400" aria-hidden="true" />
              <input
                type="search"
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
                placeholder="Search chats…"
                aria-label="Filter conversations"
                className="h-9 w-full rounded-xl border border-slate-200 bg-white pl-8 pr-2.5 text-xs text-slate-800 outline-none transition-colors focus:border-indigo-400 focus:ring-2 focus:ring-indigo-400/15 dark:border-slate-700/80 dark:bg-slate-800/60 dark:text-slate-200 dark:focus:border-indigo-500"
              />
            </div>
          )}

          {loading ? (
            <div className="space-y-1" aria-label="Loading conversations">
              {[0, 1, 2].map((index) => <SkeletonRow key={index} />)}
            </div>
          ) : groupedConversations.length === 0 ? (
            <div className="flex flex-col items-center gap-2 rounded-2xl border border-dashed border-slate-200 py-6 text-center dark:border-slate-700/70">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400">
                <MessageSquare className="h-4 w-4" />
              </div>
              <p className="text-xs text-slate-600 dark:text-slate-300">
                {searchQuery.trim() ? 'No matching chats' : 'No chats yet'}
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {groupedConversations.map((group) => (
                <section key={group.title} aria-label={`${group.title} conversations`}>
                  <h3 className="mb-1.5 px-2 text-[11px] font-semibold text-slate-600 dark:text-slate-300">
                    {group.title}
                  </h3>
                  <div className="space-y-0.5">
                    {group.conversations.map((item) => {
                      const isActive = activeConversationId === item.conversation_id;
                      const isConfirming = confirmingId === item.conversation_id;
                      const docName = item.document_id ? documentNameMap.get(item.document_id) : null;

                      return (
                        <div
                          key={item.conversation_id}
                          className={`group rounded-xl border px-2 py-2 transition-all ${
                            isActive
                              ? 'border-indigo-200 bg-indigo-50/80 shadow-xs dark:border-indigo-800/60 dark:bg-indigo-950/40'
                              : 'border-transparent hover:border-slate-200/80 hover:bg-white dark:hover:border-slate-700/60 dark:hover:bg-slate-800/50'
                          }`}
                        >
                          {isConfirming ? (
                            <div className="flex items-center gap-2">
                              <p className="min-w-0 flex-1 text-[11px] text-slate-700 dark:text-slate-200">
                                Delete this chat?
                              </p>
                              <button
                                type="button"
                                onClick={() => setConfirmingId(null)}
                                aria-label={`Cancel deleting ${item.title}`}
                                className="rounded-md px-2 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-700 cursor-pointer"
                              >
                                Cancel
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setConfirmingId(null);
                                  onDeleteConversation(item.conversation_id);
                                }}
                                aria-label={`Confirm deleting ${item.title}`}
                                className="rounded-md bg-rose-600 px-2 py-1 text-[11px] font-semibold text-white hover:bg-rose-500 cursor-pointer"
                              >
                                Delete
                              </button>
                            </div>
                          ) : (
                            <div className="flex items-center gap-1">
                              <div className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${
                                isActive
                                  ? 'bg-indigo-100 text-indigo-600 dark:bg-indigo-900/60 dark:text-indigo-300'
                                  : 'bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400'
                              }`}>
                                <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
                              </div>
                              <button
                                type="button"
                                onClick={() => onSelectConversation(item.conversation_id)}
                                aria-pressed={isActive}
                                title={item.title}
                                className="min-w-0 flex-1 text-left cursor-pointer focus-visible:outline-indigo-500"
                              >
                                <span className={`block truncate text-xs font-semibold ${
                                  isActive ? 'text-indigo-700 dark:text-indigo-300' : 'text-slate-800 dark:text-slate-200'
                                }`}>
                                  {item.title}
                                </span>
                                <span className="mt-0.5 flex items-center gap-1 text-[11px] text-slate-600 dark:text-slate-300">
                                  <span>{item.message_count} messages</span>
                                  <span aria-hidden="true">·</span>
                                  <span>{formatRelativeTime(item.updated_at)}</span>
                                  {docName && (
                                    <>
                                      <span aria-hidden="true">·</span>
                                      <span className="max-w-16 truncate text-indigo-700 dark:text-indigo-300">{docName}</span>
                                    </>
                                  )}
                                </span>
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmingId(item.conversation_id)}
                                aria-label={`Delete ${item.title}`}
                                title={`Delete ${item.title}`}
                                className="ml-auto rounded-lg p-1.5 text-slate-500 opacity-100 transition-all hover:bg-rose-50 hover:text-rose-600 focus:opacity-100 md:opacity-0 md:group-hover:opacity-100 dark:text-slate-400 dark:hover:bg-rose-950/50 dark:hover:text-rose-300 cursor-pointer"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </section>
              ))}
            </div>
          )}
        </section>

        <div className="mx-3 border-t border-slate-200 dark:border-slate-800/80" />

        <section className="p-3" aria-label="Document scope">
          <div className="mb-2 flex items-center justify-between px-1">
            <span className="text-[11px] font-semibold uppercase tracking-widest text-slate-600 dark:text-slate-300">
              Document scope
            </span>
            {collectionStats?.indexed_document_count > 0 && (
              <span className="font-mono text-[11px] text-slate-600 dark:text-slate-300">
                {collectionStats.indexed_document_count} ready
              </span>
            )}
          </div>

          <div className="space-y-0.5">
            <button
              type="button"
              onClick={() => onSelectDocument('')}
              aria-pressed={selectedDocumentId === ''}
              className={`flex w-full items-center gap-2 rounded-xl border px-2.5 py-2 text-left text-xs transition-all cursor-pointer ${
                selectedDocumentId === ''
                  ? 'border-indigo-200 bg-indigo-50/80 font-semibold text-indigo-700 dark:border-indigo-800/60 dark:bg-indigo-950/40 dark:text-indigo-300'
                  : 'border-transparent text-slate-700 hover:bg-white dark:text-slate-300 dark:hover:bg-slate-800/50'
              }`}
            >
              <Layers className="h-3.5 w-3.5 shrink-0 text-indigo-500" aria-hidden="true" />
              <span className="flex-1 truncate">All your indexed documents</span>
              {selectedDocumentId === '' && <Check className="h-3.5 w-3.5 shrink-0 text-indigo-500" aria-hidden="true" />}
            </button>

            {loading ? (
              <div className="skeleton h-8 w-full rounded-xl" aria-label="Loading documents" />
            ) : documents.length === 0 ? (
              <p className="px-2.5 py-2 text-[11px] text-slate-600 dark:text-slate-300">
                No documents uploaded yet.
              </p>
            ) : (
              documents.map((doc) => {
                const isSelected = selectedDocumentId === doc.id;
                const isIndexed = doc.processing_status === 'indexed';
                return (
                  <button
                    key={doc.id}
                    type="button"
                    onClick={() => onSelectDocument(doc.id)}
                    disabled={!isIndexed}
                    aria-label={`${doc.name}${isIndexed ? '' : ' — not ready for chat'}`}
                    aria-pressed={isSelected}
                    title={!isIndexed ? 'This document is still being prepared' : doc.name}
                    className={`flex w-full items-center gap-2 rounded-xl border px-2.5 py-2 text-left text-xs transition-all cursor-pointer ${
                      isSelected
                        ? 'border-indigo-200 bg-indigo-50/80 font-semibold text-indigo-700 dark:border-indigo-800/60 dark:bg-indigo-950/40 dark:text-indigo-300'
                        : 'border-transparent text-slate-700 hover:bg-white dark:text-slate-300 dark:hover:bg-slate-800/50'
                    } disabled:cursor-not-allowed disabled:opacity-60`}
                  >
                    <FileText className="h-3.5 w-3.5 shrink-0 text-slate-500 dark:text-slate-400" aria-hidden="true" />
                    <span className="min-w-0 flex-1 truncate">{doc.name}</span>
                    <span className="shrink-0 font-mono text-[11px] text-slate-600 dark:text-slate-300">
                      {isIndexed ? doc.file_type : 'Preparing'}
                    </span>
                  </button>
                );
              })
            )}
          </div>

          <Link
            to="/workspace"
            onClick={onCloseMobile}
            className="mt-2.5 flex items-center justify-between gap-2 rounded-xl border border-slate-200/80 bg-white/70 px-3 py-2.5 text-xs font-medium text-slate-700 transition-all hover:border-indigo-300 hover:bg-white hover:text-indigo-700 dark:border-slate-700/70 dark:bg-slate-800/40 dark:text-slate-300 dark:hover:border-indigo-700 dark:hover:text-indigo-300"
          >
            <span className="flex items-center gap-1.5">
              <FolderOpen className="h-3.5 w-3.5" aria-hidden="true" />
              Manage &amp; Upload Documents
            </span>
            <ChevronRight className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
          </Link>
        </section>
      </div>

      <div className="shrink-0 border-t border-slate-200/80 p-3 dark:border-slate-800/80">
        <div
          title={technicalDetails}
          aria-label={assistantReady ? 'Assistant ready' : 'Assistant needs setup'}
          className="flex items-center justify-between gap-2 rounded-xl border border-slate-200/80 bg-white/70 p-2.5 dark:border-slate-700/70 dark:bg-slate-800/50"
        >
          <div className="flex min-w-0 items-center gap-2">
            <Zap className={`h-4 w-4 shrink-0 ${assistantReady ? 'text-emerald-500' : 'text-amber-500'}`} aria-hidden="true" />
            <span className="truncate text-xs font-semibold text-slate-800 dark:text-slate-100">
              {healthLoading ? 'Checking assistant…' : assistantReady ? 'Assistant ready' : 'Assistant needs setup'}
            </span>
          </div>
          <button
            type="button"
            onClick={onRefreshHealth}
            disabled={healthLoading}
            aria-label="Refresh assistant status"
            title="Refresh assistant status"
            className="rounded-lg p-1.5 text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900 disabled:opacity-60 dark:text-slate-300 dark:hover:bg-slate-700 dark:hover:text-white cursor-pointer"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${healthLoading ? 'animate-spin' : ''}`} aria-hidden="true" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <>
      <aside className="hidden h-full min-h-0 overflow-hidden border-r border-slate-200/80 bg-slate-50/80 backdrop-blur-sm lg:flex lg:flex-col dark:border-slate-800/80 dark:bg-slate-900/50">
        {content}
      </aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-modal="true" aria-label="Chat navigation and history">
          <button
            type="button"
            className="fixed inset-0 bg-slate-950/50 backdrop-blur-sm animate-fade-in"
            onClick={onCloseMobile}
            aria-label="Close chat navigation"
          />
          <aside className="animate-slide-left relative z-10 flex h-full w-80 max-w-[85vw] flex-col border-r border-slate-200 bg-white shadow-2xl dark:border-slate-800 dark:bg-slate-900">
            {content}
          </aside>
        </div>
      )}
    </>
  );
}
