import { useEffect, useRef, useState } from 'react';
import { Link, NavLink } from 'react-router-dom';
import { FileSearch, LogOut, Menu, X } from 'lucide-react';
import ThemeToggle from '../common/ThemeToggle';
import { useAuth } from '../../context/AuthContext';

const PUBLIC_NAV_ITEMS = [{ label: 'Overview', to: '/' }];

const PRIVATE_NAV_ITEMS = [
  ...PUBLIC_NAV_ITEMS,
  { label: 'Workspace', to: '/workspace' },
  { label: 'Chat', to: '/chat' },
];

function navClass(isActive, mobile = false) {
  if (mobile) {
    return `rounded-xl px-3.5 py-2.5 text-sm font-medium transition-colors focus-visible:outline-indigo-500 ${
      isActive
        ? 'bg-indigo-50 text-indigo-800 dark:bg-indigo-950/60 dark:text-indigo-200'
        : 'text-slate-700 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800/60 dark:hover:text-white'
    }`;
  }
  return `nav-tab relative rounded-lg px-3.5 py-2 text-sm font-medium transition-all duration-150 focus-visible:outline-indigo-500 ${
    isActive
      ? 'nav-tab-active bg-slate-100/90 text-slate-900 dark:bg-slate-800/80 dark:text-white'
      : 'text-slate-600 hover:bg-slate-100/60 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800/40 dark:hover:text-white'
  }`;
}

export default function Navbar() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [desktopMenuOpen, setDesktopMenuOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState('');
  const { isAuthenticated, user, logout } = useAuth();
  const accountMenuRef = useRef(null);
  const accountButtonRef = useRef(null);
  const accountPopupRef = useRef(null);
  const navItems = isAuthenticated ? PRIVATE_NAV_ITEMS : PUBLIC_NAV_ITEMS;
  const displayName = user?.display_name || user?.email || 'Account';
  const avatarLetter = displayName.trim().charAt(0).toUpperCase() || 'A';

  useEffect(() => {
    if (!desktopMenuOpen) return undefined;
    accountPopupRef.current?.querySelector('[role="menuitem"]')?.focus();
    function handlePointerDown(event) {
      if (!accountMenuRef.current?.contains(event.target)) setDesktopMenuOpen(false);
    }
    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        setDesktopMenuOpen(false);
        accountButtonRef.current?.focus();
      }
    }
    document.addEventListener('pointerdown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [desktopMenuOpen]);

  async function handleLogout() {
    if (loggingOut) return;
    setLoggingOut(true);
    setLogoutError('');
    try {
      await logout();
    } catch {
      setLogoutError('You are signed out on this device, but the server could not confirm session revocation.');
    } finally {
      setLoggingOut(false);
      setDesktopMenuOpen(false);
      setMobileOpen(false);
    }
  }

  return (
    <header className="sticky top-0 z-40 border-b border-slate-200/70 bg-white/80 backdrop-blur-md dark:border-slate-800/70 dark:bg-slate-950/80">
      <div className="mx-auto flex h-16 max-w-[1600px] items-center justify-between px-4 sm:px-6 lg:px-8">
        <Link to="/" className="group flex shrink-0 items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-sm shadow-indigo-600/25 transition-all duration-200 group-hover:scale-105 group-hover:shadow-indigo-500/40">
            <FileSearch className="h-4.5 w-4.5" aria-hidden="true" />
          </div>
          <div className="flex flex-col leading-none">
            <span className="text-sm font-bold tracking-tight text-slate-900 dark:text-white">
              DocuSense<span className="text-indigo-600 dark:text-indigo-400"> AI</span>
            </span>
            <span className="mt-0.5 hidden text-[11px] font-medium tracking-wide text-slate-600 sm:block dark:text-slate-300">
              Upload · Understand · Ask · Discover
            </span>
          </div>
        </Link>

        <nav className="hidden items-center gap-0.5 lg:flex" aria-label="Primary navigation">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              className={({ isActive }) => navClass(isActive)}
            >
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="flex items-center gap-2">
          <ThemeToggle />
          {isAuthenticated ? (
            <div className="relative hidden sm:block" ref={accountMenuRef}>
              <button
                ref={accountButtonRef}
                type="button"
                onClick={() => setDesktopMenuOpen((open) => !open)}
                aria-label={`Account menu for ${displayName}`}
                aria-haspopup="menu"
                aria-expanded={desktopMenuOpen}
                aria-controls="account-menu"
                title={displayName}
                className="inline-flex max-w-48 items-center gap-2 rounded-xl border border-slate-200 bg-white/80 py-1.5 pl-1.5 pr-3 text-xs font-medium text-slate-700 transition-colors hover:border-indigo-200 hover:bg-indigo-50/60 focus-visible:outline-indigo-500 dark:border-slate-700 dark:bg-slate-900/80 dark:text-slate-200 dark:hover:border-indigo-800 dark:hover:bg-indigo-950/40 cursor-pointer"
              >
                <span aria-hidden="true" className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-600 to-violet-600 text-xs font-bold text-white">
                  {avatarLetter}
                </span>
                <span className="truncate">{displayName}</span>
              </button>
              {desktopMenuOpen && (
                <div
                  id="account-menu"
                  ref={accountPopupRef}
                  role="menu"
                  aria-label="Account options"
                  className="animate-fade-up absolute right-0 top-full z-50 mt-2 w-56 rounded-2xl border border-slate-200 bg-white p-2 shadow-xl dark:border-slate-700 dark:bg-slate-900"
                >
                  <p title={displayName} className="truncate px-2.5 py-2 text-xs text-slate-600 dark:text-slate-300">
                    Signed in as <span className="font-semibold text-slate-800 dark:text-slate-100">{displayName}</span>
                  </p>
                  <Link
                    to="/account"
                    role="menuitem"
                    onClick={() => setDesktopMenuOpen(false)}
                    className="flex w-full items-center rounded-xl px-2.5 py-2 text-left text-xs font-semibold text-slate-700 transition-colors hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
                  >
                    Account settings
                  </Link>
                  <button
                    type="button"
                    role="menuitem"
                    onClick={handleLogout}
                    disabled={loggingOut}
                    className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-xs font-semibold text-rose-700 transition-colors hover:bg-rose-50 disabled:opacity-60 dark:text-rose-300 dark:hover:bg-rose-950/40 cursor-pointer"
                  >
                    <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                    {loggingOut ? 'Signing out…' : 'Sign out'}
                  </button>
                </div>
              )}
            </div>
          ) : (
            <div className="hidden items-center gap-2 sm:flex">
              <Link to="/login" className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 transition-colors hover:bg-slate-50 focus-visible:outline-indigo-500 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800">Sign in</Link>
              <Link to="/register" className="rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-indigo-500 focus-visible:outline-indigo-500">Create account</Link>
            </div>
          )}
          <button
            type="button"
            onClick={() => setMobileOpen((open) => !open)}
            aria-label={mobileOpen ? 'Close navigation menu' : 'Open navigation menu'}
            aria-expanded={mobileOpen}
            aria-controls="mobile-navigation"
            className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-700 transition-colors hover:bg-slate-50 hover:text-slate-900 focus-visible:outline-indigo-500 lg:hidden dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 cursor-pointer"
          >
            {mobileOpen ? <X className="h-4 w-4" aria-hidden="true" /> : <Menu className="h-4 w-4" aria-hidden="true" />}
          </button>
        </div>
      </div>

      <div
        id="mobile-navigation"
        aria-hidden={!mobileOpen}
        inert={!mobileOpen}
        className={`grid overflow-hidden border-t border-slate-200/80 bg-white/95 transition-[grid-template-rows,opacity] duration-300 ease-in-out lg:hidden dark:border-slate-800/80 dark:bg-slate-950/95 ${
          mobileOpen ? 'grid-rows-[1fr] opacity-100' : 'grid-rows-[0fr] opacity-0'
        }`}
      >
        <div className="min-h-0 overflow-hidden">
          <div className="px-4 py-3">
            <nav className="flex flex-col gap-1" aria-label="Mobile navigation">
              {navItems.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === '/'}
                  onClick={() => setMobileOpen(false)}
                  className={({ isActive }) => navClass(isActive, true)}
                >
                  {item.label}
                </NavLink>
              ))}
              {isAuthenticated ? (
                <>
                  <Link to="/account" onClick={() => setMobileOpen(false)} className="rounded-xl px-3.5 py-2.5 text-left text-sm font-medium text-slate-700 dark:text-slate-200">Account settings · {displayName}</Link>
                  <button
                    type="button"
                    onClick={handleLogout}
                    disabled={loggingOut}
                    className="rounded-xl px-3.5 py-2.5 text-left text-sm font-medium text-rose-700 disabled:opacity-60 dark:text-rose-300 cursor-pointer"
                  >
                    {loggingOut ? 'Signing out…' : 'Sign out'}
                  </button>
                </>
              ) : (
                <>
                  <Link to="/login" onClick={() => setMobileOpen(false)} className="rounded-xl px-3.5 py-2.5 text-sm font-medium text-indigo-700 dark:text-indigo-300">Sign in</Link>
                  <Link to="/register" onClick={() => setMobileOpen(false)} className="rounded-xl px-3.5 py-2.5 text-sm font-medium text-indigo-700 dark:text-indigo-300">Create account</Link>
                </>
              )}
            </nav>
          </div>
        </div>
      </div>
      {logoutError && (
        <p role="status" className="border-t border-amber-200 bg-amber-50 px-4 py-2 text-center text-xs text-amber-900 dark:border-amber-900/50 dark:bg-amber-950/40 dark:text-amber-100">
          {logoutError}
        </p>
      )}
    </header>
  );
}
