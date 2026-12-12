import { lazy, Suspense, useEffect } from 'react';
import { BrowserRouter, Route, Routes, useLocation } from 'react-router-dom';
import { ThemeProvider, useTheme } from './context/ThemeContext';
import { AuthProvider, useAuth } from './context/AuthContext';
import ToastProvider from './components/workspace/ToastProvider';
import MainLayout from './components/layout/MainLayout';
import AppSplash from './components/common/AppSplash';
import AppErrorBoundary from './components/common/AppErrorBoundary';
import ProtectedRoute from './components/auth/ProtectedRoute';

const HomePage = lazy(() => import('./pages/HomePage'));
const PrivacyPage = lazy(() => import('./pages/PrivacyPage'));
const AccountPage = lazy(() => import('./pages/AccountPage'));
const WorkspacePage = lazy(() => import('./pages/WorkspacePage'));
const ChatPage = lazy(() => import('./pages/ChatPage'));
const NotFoundPage = lazy(() => import('./pages/NotFoundPage'));
const LoginPage = lazy(() => import('./pages/LoginPage'));
const RegisterPage = lazy(() => import('./pages/RegisterPage'));

function routeMetadata(pathname) {
  if (pathname === '/privacy') {
    return {
      title: 'Privacy & Data Controls · DocuSense AI',
      description: 'Learn what DocuSense AI stores, how document passages are sent to Gemini, and what deleting your data does.',
      robots: 'index,follow',
    };
  }
  if (pathname === '/account') {
    return {
      title: 'Account · DocuSense AI',
      description: 'Manage your DocuSense AI account details and document data.',
      robots: 'noindex,nofollow',
    };
  }
  if (pathname === '/workspace') {
    return {
      title: 'Workspace · DocuSense AI',
      description: 'Upload, organize, and prepare your documents for private, source-grounded chat.',
      robots: 'noindex,nofollow',
    };
  }
  if (pathname.startsWith('/chat')) {
    return {
      title: 'Chat · DocuSense AI',
      description: 'Ask questions about your documents and explore answers with their sources.',
      robots: 'noindex,nofollow',
    };
  }
  if (pathname === '/login') {
    return {
      title: 'Sign in · DocuSense AI',
      description: 'Sign in to your private DocuSense AI document workspace.',
      robots: 'index,follow',
    };
  }
  if (pathname === '/register') {
    return {
      title: 'Create account · DocuSense AI',
      description: 'Create a private DocuSense AI account for your documents and chats.',
      robots: 'index,follow',
    };
  }
  if (pathname === '/') {
    return {
      title: 'DocuSense AI — Upload. Understand. Ask. Discover.',
      description: 'Upload your documents, ask in plain language, and get answers grounded in sources.',
      robots: 'index,follow',
    };
  }
  return {
    title: 'Page not found · DocuSense AI',
    description: 'The page you requested could not be found. Return to your DocuSense AI workspace.',
    robots: 'noindex,nofollow',
  };
}

function AppRouter() {
  const { loading } = useAuth();
  const { theme } = useTheme();
  const location = useLocation();

  useEffect(() => {
    const metadata = routeMetadata(location.pathname);
    document.title = metadata.title;
    const description = document.querySelector('meta[name="description"]');
    if (description) description.setAttribute('content', metadata.description);
    const robots = document.querySelector('meta[name="robots"]');
    if (robots) robots.setAttribute('content', metadata.robots);
    const themeColor = document.querySelector('meta[name="theme-color"]');
    if (themeColor) themeColor.setAttribute('content', theme === 'dark' ? '#020617' : '#f8fafc');
  }, [location.pathname, theme]);

  if (loading) {
    return <AppSplash fullScreen label="Restoring your private workspace…" />;
  }

  const isChatRoute = location.pathname.startsWith('/chat');
  return (
    <MainLayout>
      <div
        key={location.pathname}
        className={`route-enter w-full ${isChatRoute ? 'flex min-h-0 flex-1 flex-col' : ''}`}
      >
        <Suspense fallback={<AppSplash label="Loading your page…" />}>
          <Routes location={location}>
            <Route path="/" element={<HomePage />} />
            <Route path="/privacy" element={<PrivacyPage />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route element={<ProtectedRoute />}>
              <Route path="/workspace" element={<WorkspacePage />} />
              <Route path="/chat" element={<ChatPage />} />
              <Route path="/account" element={<AccountPage />} />
            </Route>
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </Suspense>
      </div>
    </MainLayout>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <ToastProvider>
          <AppErrorBoundary>
            <BrowserRouter>
              <AppRouter />
            </BrowserRouter>
          </AppErrorBoundary>
        </ToastProvider>
      </AuthProvider>
    </ThemeProvider>
  );
}
