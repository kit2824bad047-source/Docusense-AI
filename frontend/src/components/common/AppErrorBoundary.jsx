import { Component } from 'react';
import { AlertTriangle, RotateCw } from 'lucide-react';
import Button from './Button';

export default class AppErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidCatch(error, info) {
    console.error('Application render failed.', error, info.componentStack);
  }

  render() {
    if (this.state.hasError) {
      return (
        <main className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-12 text-center dark:bg-slate-950">
          <div className="max-w-md">
            <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-2xl bg-amber-100 text-amber-700 dark:bg-amber-950/50 dark:text-amber-300">
              <AlertTriangle className="h-8 w-8" aria-hidden="true" />
            </div>
            <h1 className="mt-5 text-2xl font-bold text-slate-900 dark:text-white">Something went wrong</h1>
            <p className="mt-2 text-sm leading-6 text-slate-700 dark:text-slate-300">The page could not be displayed. Reload to try again.</p>
            <Button className="mt-6" onClick={() => window.location.reload()}>
              <RotateCw className="h-4 w-4" aria-hidden="true" /> Reload
            </Button>
          </div>
        </main>
      );
    }
    return this.props.children;
  }
}
