import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  Database,
  FileCheck2,
  FileText,
  LockKeyhole,
  Shield,
  Trash2,
} from 'lucide-react';
import Card from '../components/common/Card';

const sections = [
  {
    icon: Database,
    title: 'What we store',
    body: (
      <>
        <p>To run the service, DocuSense AI stores your account name and email, a password hash (not your plain-text password), uploaded files, extracted text and search data, and saved chat messages with their source passages.</p>
        <p>The service writes these records to its configured storage. The exact storage location depends on the deployment.</p>
      </>
    ),
  },
  {
    icon: Shield,
    title: 'Who can see your documents',
    body: (
      <>
        <p>Documents and conversations are associated with your account. The application checks account ownership when listing, reading, searching, and deleting them; its tests verify that another account cannot read or delete your document.</p>
        <p>This describes the access controls implemented by the application. It is not a claim about infrastructure, encryption, or access by service operators.</p>
      </>
    ),
  },
  {
    icon: FileCheck2,
    title: 'How answers are generated',
    body: (
      <>
        <p>When you ask a question, relevant passages found in your documents, your question, and up to eight recent conversation messages are sent to Google Gemini to generate an answer. The passages are included so the answer can refer to sources.</p>
        <p>The app does not provide controls for Gemini’s data retention or use of submitted content. Review Google’s terms and privacy information before uploading sensitive material.</p>
      </>
    ),
  },
  {
    icon: Trash2,
    title: 'Deleting your data',
    body: (
      <>
        <p>Deleting a document removes its original file, metadata, extracted text, and the search data created from it from the app’s active storage.</p>
        <p>Saved conversations are stored separately. Deleting a document does not delete chat history that may contain its source passages; delete those conversations separately from Chat. The app does not offer a self-serve account deletion or data-export feature.</p>
        <p>The document action does not manage copies in backups or data already sent to Gemini. The app provides no controls for Gemini retention, backup retention, or an automatic cleanup schedule.</p>
      </>
    ),
  },
  {
    icon: AlertTriangle,
    title: 'Limits',
    body: (
      <>
        <p>PDF, DOCX, and TXT files are supported, up to 25 MB per file. PDF text is extracted from selectable text; OCR is not implemented, so scanned or image-only PDFs may not work.</p>
        <p>Answers can be incomplete or wrong. Check the cited passages in the original document before relying on an answer.</p>
        <p>The application code does not define encryption at rest, provider-retention terms, or backup deletion guarantees. We do not make those claims here.</p>
      </>
    ),
  },
];

export default function PrivacyPage() {
  return (
    <main className="mx-auto w-full max-w-4xl px-4 py-10 sm:px-6 lg:py-16">
      <header className="mb-8 max-w-2xl">
        <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-100 text-indigo-700 dark:bg-indigo-950/70 dark:text-indigo-300">
          <LockKeyhole className="h-6 w-6" aria-hidden="true" />
        </div>
        <p className="text-xs font-bold uppercase tracking-[0.18em] text-indigo-700 dark:text-indigo-300">Plain-English policy</p>
        <h1 className="mt-2 text-3xl font-bold tracking-tight text-slate-900 dark:text-white sm:text-4xl">Privacy &amp; data controls</h1>
        <p className="mt-3 text-sm leading-6 text-slate-700 dark:text-slate-300">Here is what the current application does—and what it does not promise. This page reflects the code that runs the service, not a certification or guarantee about the hosting environment.</p>
      </header>

      <div className="space-y-4">
        {sections.map(({ icon: Icon, title, body }) => (
          <Card key={title} className="p-5 sm:p-6">
            <div className="flex items-start gap-4">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
                <Icon className="h-5 w-5" aria-hidden="true" />
              </div>
              <section className="min-w-0">
                <h2 className="text-lg font-bold text-slate-900 dark:text-white">{title}</h2>
                <div className="mt-2 space-y-3 text-sm leading-6 text-slate-700 dark:text-slate-300">{body}</div>
              </section>
            </div>
          </Card>
        ))}
      </div>

      <Card className="mt-6 border-indigo-200/80 bg-indigo-50/60 p-5 dark:border-indigo-900/60 dark:bg-indigo-950/30">
        <div className="flex items-start gap-3">
          <FileText className="mt-0.5 h-5 w-5 shrink-0 text-indigo-700 dark:text-indigo-300" aria-hidden="true" />
          <div>
            <h2 className="text-sm font-bold text-slate-900 dark:text-white">Not available yet</h2>
            <p className="mt-1 text-sm leading-6 text-slate-700 dark:text-slate-300">You can delete individual documents and chats, but there is currently no account-deletion or data-export control in the app.</p>
          </div>
        </div>
      </Card>

      <div className="mt-8 flex flex-wrap gap-3">
        <Link to="/register" className="rounded-xl px-1 py-2 text-sm font-semibold text-indigo-700 underline-offset-4 hover:underline dark:text-indigo-300">Create an account</Link>
        <Link to="/" className="rounded-xl px-1 py-2 text-sm font-semibold text-slate-700 underline-offset-4 hover:underline dark:text-slate-300">Back to home</Link>
      </div>
    </main>
  );
}
