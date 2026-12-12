import { useLocation } from 'react-router-dom';
import Navbar from './Navbar';
import Footer from './Footer';

export default function MainLayout({ children }) {
  const location = useLocation();
  const isChatRoute = location.pathname.startsWith('/chat');

  return (
    <div className="relative flex min-h-screen flex-col bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      {/* Ambient grid */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 bg-grid-pattern opacity-60"
      />
      {/* Top gradient wash */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-x-0 top-0 h-[480px] bg-gradient-to-b from-indigo-500/[0.07] via-violet-500/[0.04] to-transparent dark:from-indigo-500/[0.11] dark:via-violet-500/[0.05]"
      />
      <Navbar />

      <main className={`relative z-10 flex-1 ${isChatRoute ? 'flex min-h-0 flex-col' : ''}`}>
        {children}
      </main>

      {!isChatRoute && <Footer />}
    </div>
  );
}
