import { useEffect, useRef, useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { Check, Eye, EyeOff, LoaderCircle, LockKeyhole, Mail, UserRound, UserPlus } from 'lucide-react';
import Button from '../components/common/Button';
import AuthField from '../components/auth/AuthField';
import AuthLayout from '../components/auth/AuthLayout';
import PasswordStrength from '../components/auth/PasswordStrength';
import { registerAccount } from '../services/api';
import { useAuth } from '../context/AuthContext';

function validateRegisterField(field, value) {
  if (!value.trim()) {
    return {
      displayName: 'Display name is required.',
      email: 'Email is required.',
      password: 'Password is required.',
    }[field];
  }
  if (field === 'displayName' && value.trim().length > 120) return 'Display name must be 120 characters or fewer.';
  if (field === 'email') {
    if (value.length > 254) return 'Email must be 254 characters or fewer.';
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)) return 'Enter a valid email address.';
  }
  if (field === 'password' && (value.length < 10 || value.length > 128)) {
    return 'Password must be between 10 and 128 characters.';
  }
  return '';
}

function prefersReducedMotion() {
  return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
}

export default function RegisterPage() {
  const { isAuthenticated, saveSession, authNotice } = useAuth();
  const navigate = useNavigate();
  const successTimer = useRef(null);
  const [displayName, setDisplayName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [passwordVisible, setPasswordVisible] = useState(false);
  const [fieldErrors, setFieldErrors] = useState({});
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [success, setSuccess] = useState(false);

  useEffect(() => () => {
    if (successTimer.current) window.clearTimeout(successTimer.current);
  }, []);

  if (isAuthenticated && !success) return <Navigate to="/workspace" replace />;

  function updateField(field, value) {
    if (field === 'displayName') setDisplayName(value);
    if (field === 'email') setEmail(value);
    if (field === 'password') setPassword(value);
    setError('');
    setFieldErrors((current) => current[field] ? { ...current, [field]: validateRegisterField(field, value) } : current);
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (loading) return;
    const validationErrors = {
      displayName: validateRegisterField('displayName', displayName),
      email: validateRegisterField('email', email),
      password: validateRegisterField('password', password),
    };
    setFieldErrors(validationErrors);
    if (Object.values(validationErrors).some(Boolean)) return;
    setLoading(true);
    setError('');
    try {
      const session = await registerAccount({
        display_name: displayName.trim(),
        email: email.trim(),
        password,
      });
      setSuccess(true);
      saveSession(session);
      if (prefersReducedMotion()) {
        navigate('/workspace', { replace: true });
        return;
      }
      await new Promise((resolve) => {
        successTimer.current = window.setTimeout(resolve, 320);
      });
      successTimer.current = null;
      navigate('/workspace', { replace: true });
    } catch (submitError) {
      setSuccess(false);
      setError(submitError.message);
      setLoading(false);
    }
  }

  return (
    <AuthLayout brandHeadline="Turn your documents into clear answers.">
      <form onSubmit={handleSubmit} aria-busy={loading} className="rounded-3xl border border-slate-200/90 bg-white/95 p-6 shadow-xl shadow-slate-900/5 backdrop-blur-sm sm:p-8 dark:border-slate-800 dark:bg-slate-900/95 dark:shadow-black/20">
        <div className="mb-6 animate-fade-up">
          <div className="mb-5 flex h-11 w-11 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600 dark:bg-indigo-950/60 dark:text-indigo-300">
            <UserPlus className="h-5 w-5" aria-hidden="true" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">Create your account</h1>
          <p className="mt-1.5 text-sm leading-6 text-slate-600 dark:text-slate-300">Your documents and chats are associated with your account, with access checked by the app.</p>
        </div>

        {authNotice && (
          <div role="status" className="animate-fade-up mb-4 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-3 text-sm text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200">
            {authNotice}
          </div>
        )}
        {error && (
          <div role="alert" className="animate-fade-up mb-4 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm leading-5 text-rose-700 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-300">
            {error}
          </div>
        )}

        <div className="stagger-1 animate-fade-up">
          <AuthField
            id="display-name"
            label="Display name"
            icon={UserRound}
            value={displayName}
            onChange={(event) => updateField('displayName', event.target.value)}
            onBlur={() => setFieldErrors((current) => ({ ...current, displayName: validateRegisterField('displayName', displayName) }))}
            error={fieldErrors.displayName}
            autoFocus
            disabled={loading}
            required
            maxLength={120}
            autoComplete="name"
          />
        </div>

        <div className="stagger-2 mt-4 animate-fade-up">
          <AuthField
            id="email"
            label="Email"
            icon={Mail}
            type="email"
            value={email}
            onChange={(event) => updateField('email', event.target.value)}
            onBlur={() => setFieldErrors((current) => ({ ...current, email: validateRegisterField('email', email) }))}
            error={fieldErrors.email}
            disabled={loading}
            required
            maxLength={254}
            autoComplete="email"
            inputMode="email"
          />
        </div>

        <div className="stagger-3 mt-4 animate-fade-up">
          <AuthField
            id="password"
            label="Password"
            icon={LockKeyhole}
            type={passwordVisible ? 'text' : 'password'}
            value={password}
            onChange={(event) => updateField('password', event.target.value)}
            onBlur={() => setFieldErrors((current) => ({ ...current, password: validateRegisterField('password', password) }))}
            error={fieldErrors.password}
            describedBy="password-strength-hint"
            disabled={loading}
            required
            minLength={10}
            maxLength={128}
            autoComplete="new-password"
            trailing={(
              <button
                type="button"
                onClick={() => setPasswordVisible((visible) => !visible)}
                disabled={loading}
                aria-label={passwordVisible ? 'Hide password' : 'Show password'}
                className="absolute inset-y-1 right-1 inline-flex w-10 items-center justify-center rounded-lg text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-800 focus-visible:outline-indigo-500 dark:hover:bg-slate-800 dark:hover:text-white"
              >
                {passwordVisible ? <EyeOff className="h-4 w-4" aria-hidden="true" /> : <Eye className="h-4 w-4" aria-hidden="true" />}
              </button>
            )}
          />
          <PasswordStrength password={password} />
        </div>

        <Button
          type="submit"
          size="xl"
          disabled={loading}
          aria-busy={loading}
          className="mt-6 h-12 w-full bg-gradient-to-r from-indigo-700 via-violet-700 to-sky-700 text-white shadow-lg shadow-indigo-600/20 transition-all hover:-translate-y-0.5 hover:shadow-indigo-600/30 disabled:translate-y-0 dark:from-indigo-600 dark:via-violet-600 dark:to-sky-700"
        >
          {loading
            ? success
              ? <><Check className="h-4 w-4 animate-bounce-in" aria-hidden="true" /> Account created</>
              : <><LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" /> Creating account…</>
            : <><UserPlus className="h-4 w-4" aria-hidden="true" /> Create account</>}
        </Button>

        <p className="mt-3 text-center text-xs leading-5 text-slate-600 dark:text-slate-300">
          Learn what is stored, sent to Gemini, and removed when you delete a document in our{' '}
          <Link className="font-semibold text-indigo-700 underline-offset-4 hover:underline dark:text-indigo-300" to="/privacy">privacy &amp; data controls</Link>.
        </p>
        <p className="mt-5 text-center text-sm text-slate-500 dark:text-slate-400">
          Already have an account? <Link className="font-semibold text-indigo-600 underline-offset-4 hover:underline dark:text-indigo-400" to="/login">Sign in</Link>
        </p>
      </form>
    </AuthLayout>
  );
}
