import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertTriangle, LogOut, Trash2, UserRound } from 'lucide-react';
import Button from '../components/common/Button';
import Card from '../components/common/Card';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../components/workspace/ToastProvider';
import { deleteDocument, listDocuments } from '../services/api';

export default function AccountPage() {
  const { user, logout } = useAuth();
  const { addToast } = useToast();
  const navigate = useNavigate();
  const deleteAllTriggerRef = useRef(null);
  const deleteAllDialogRef = useRef(null);
  const [documents, setDocuments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmation, setConfirmation] = useState('');
  const [deleting, setDeleting] = useState(false);
  const [progress, setProgress] = useState(0);
  const [deleteError, setDeleteError] = useState('');

  useEffect(() => {
    if (!confirmOpen) return undefined;
    const dialog = deleteAllDialogRef.current;
    const controls = Array.from(dialog?.querySelectorAll('input:not([disabled]), button:not([disabled])') || []);
    controls[0]?.focus();
    function handleDialogKeys(event) {
      if (event.key === 'Escape' && !deleting) {
        setConfirmOpen(false);
        setConfirmation('');
        deleteAllTriggerRef.current?.focus();
      }
      if (event.key !== 'Tab' || !controls.length) return;
      const first = controls[0];
      const last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener('keydown', handleDialogKeys);
    return () => document.removeEventListener('keydown', handleDialogKeys);
  }, [confirmOpen, deleting]);

  useEffect(() => {
    let active = true;
    listDocuments()
      .then((items) => { if (active) setDocuments(items); })
      .catch((error) => { if (active) addToast('error', error.message || 'Could not load your documents.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [addToast]);

  async function deleteAllDocuments(event) {
    event.preventDefault();
    if (confirmation !== 'DELETE' || deleting || !documents.length) return;
    setDeleting(true);
    setDeleteError('');
    setProgress(0);
    const failed = [];
    for (const document of documents) {
      try {
        await deleteDocument(document.id);
      } catch (error) {
        failed.push(`${document.name}: ${error.message || 'Delete failed.'}`);
      }
      setProgress((current) => current + 1);
    }
    try {
      const remaining = await listDocuments();
      setDocuments(remaining);
    } catch (error) {
      setDeleteError(`Could not refresh the document list: ${error.message || 'Please reload and check your library.'}`);
    }
    if (failed.length) {
      setDeleteError(`Some documents could not be deleted: ${failed.join(' ')}`);
      addToast('error', `${failed.length} document${failed.length === 1 ? '' : 's'} could not be deleted.`);
    } else {
      addToast('success', 'Your documents were deleted.');
      setConfirmOpen(false);
      setConfirmation('');
    }
    setDeleting(false);
  }

  async function handleSignOut() {
    try {
      await logout();
      navigate('/login', { replace: true });
    } catch {
      addToast('error', 'Your local session was cleared, but the service could not confirm sign out.');
      navigate('/login', { replace: true });
    }
  }

  return (
    <main className="mx-auto w-full max-w-3xl px-4 py-10 sm:px-6 lg:py-16">
      <header className="mb-7">
        <p className="text-xs font-bold uppercase tracking-[0.18em] text-indigo-700 dark:text-indigo-300">Account</p>
        <h1 className="mt-2 text-3xl font-bold tracking-tight text-slate-900 dark:text-white">Your account</h1>
      </header>

      <Card className="p-5 sm:p-6">
        <div className="flex items-center gap-3">
          <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-sm font-bold text-white" aria-hidden="true">
            {(user?.display_name || user?.email || 'A').trim().charAt(0).toUpperCase()}
          </span>
          <div className="min-w-0">
            <h2 className="truncate text-base font-semibold text-slate-900 dark:text-white">{user?.display_name || 'Account name unavailable'}</h2>
            <p className="truncate text-sm text-slate-600 dark:text-slate-300">{user?.email || 'Email unavailable'}</p>
          </div>
          <UserRound className="ml-auto hidden h-5 w-5 text-slate-400 sm:block" aria-hidden="true" />
        </div>
      </Card>

      <Card className="mt-5 border-rose-200/80 p-5 dark:border-rose-900/60 sm:p-6">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-rose-50 text-rose-700 dark:bg-rose-950/50 dark:text-rose-300">
            <Trash2 className="h-5 w-5" aria-hidden="true" />
          </div>
          <div className="min-w-0 flex-1">
            <h2 className="text-base font-semibold text-slate-900 dark:text-white">Delete all my documents</h2>
            <p className="mt-1 text-sm leading-6 text-slate-700 dark:text-slate-300">This removes your documents and their prepared search data from the active workspace. Saved conversations are separate and will not be deleted here.</p>
            <Button ref={deleteAllTriggerRef} variant="danger" className="mt-4" onClick={() => { setConfirmOpen(true); setDeleteError(''); }} disabled={loading || documents.length === 0}>
              <Trash2 className="h-4 w-4" aria-hidden="true" />
              {loading ? 'Loading documents…' : documents.length ? `Delete ${documents.length} ${documents.length === 1 ? 'document' : 'documents'}` : 'No documents to delete'}
            </Button>
            {deleting && (
              <div className="mt-4" aria-live="polite">
                <div className="h-2 overflow-hidden rounded-full bg-rose-100 dark:bg-rose-950">
                  <div className="h-full rounded-full bg-rose-600 transition-[width]" style={{ width: `${documents.length ? (progress / documents.length) * 100 : 0}%` }} />
                </div>
                <p className="mt-2 text-xs text-slate-700 dark:text-slate-300">Deleting {progress} of {documents.length}…</p>
              </div>
            )}
            {deleteError && <p role="alert" className="mt-3 text-sm text-rose-700 dark:text-rose-300">{deleteError}</p>}
          </div>
        </div>
      </Card>

      <Card className="mt-5 p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-white">Sign out</h2>
            <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">End this session on this device.</p>
          </div>
          <Button variant="outline" onClick={handleSignOut}>
            <LogOut className="h-4 w-4" aria-hidden="true" /> Sign out
          </Button>
        </div>
      </Card>

      {confirmOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm">
          <section ref={deleteAllDialogRef} role="alertdialog" aria-modal="true" aria-labelledby="delete-all-title" aria-describedby="delete-all-description" className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-2xl dark:border-slate-700 dark:bg-slate-900 sm:p-6">
            <div className="flex items-start gap-3">
              <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600 dark:text-rose-400" aria-hidden="true" />
              <div>
                <h2 id="delete-all-title" className="text-lg font-bold text-slate-900 dark:text-white">Delete all your documents?</h2>
                <p id="delete-all-description" className="mt-2 text-sm leading-6 text-slate-700 dark:text-slate-300">This removes records from the active workspace. Saved conversations and copies outside the active app storage are not covered. Type <strong>DELETE</strong> to confirm.</p>
              </div>
            </div>
            <form onSubmit={deleteAllDocuments} className="mt-5">
              <label htmlFor="delete-all-confirmation" className="text-sm font-medium text-slate-800 dark:text-slate-200">Confirmation</label>
              <input id="delete-all-confirmation" autoFocus autoComplete="off" value={confirmation} onChange={(event) => setConfirmation(event.target.value)} disabled={deleting} className="mt-1 h-11 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm text-slate-900 outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:border-slate-700 dark:bg-slate-950 dark:text-white" />
              <div className="mt-5 flex justify-end gap-2">
                <Button variant="ghost" onClick={() => { setConfirmOpen(false); setConfirmation(''); }} disabled={deleting}>Cancel</Button>
                <Button type="submit" variant="danger" disabled={confirmation !== 'DELETE' || deleting || !documents.length} loading={deleting}>
                  {deleting ? 'Deleting…' : 'Delete all'}
                </Button>
              </div>
            </form>
          </section>
        </div>
      )}
    </main>
  );
}
