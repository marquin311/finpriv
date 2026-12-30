import { AlertCircle, Lock, ShieldCheck } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { ApiError } from '../api/client';
import { useAuth } from '../contexts/AuthContext';

export function LoginPage() {
  const { login } = useAuth();
  const [email, setEmail] = useState('admin@finpriv.local');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retrySeconds, setRetrySeconds] = useState<number | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setRetrySeconds(null);
    try {
      await login(email, password);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
        if (err.status === 429 && err.retryAfter) {
          setRetrySeconds(err.retryAfter);
        }
      } else {
        setError('Erro ao conectar com o servidor.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-canvas px-4 py-12">
      <div className="w-full max-w-md">
        <div className="mb-8 text-center">
          <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-emerald-500/15 ring-1 ring-emerald-500/35">
            <ShieldCheck className="h-8 w-8 text-emerald-400" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-white">FinPriv</h1>
          <p className="mt-1 text-sm text-slate-400">
            Gestão financeira pessoal orientada à privacidade
          </p>
        </div>

        <form onSubmit={handleSubmit} className="card space-y-4">
          {error && (
            <div
              className={`flex items-start gap-2.5 rounded-xl border p-3 text-xs ${
                retrySeconds
                  ? 'border-red-500/40 bg-red-500/10 text-red-200'
                  : 'border-amber-500/40 bg-amber-500/10 text-amber-200'
              }`}
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <div>
                <p>{error}</p>
                {retrySeconds && (
                  <p className="mt-1 text-[11px] opacity-80">
                    Proteção contra força bruta ativa ({retrySeconds}s restantes).
                  </p>
                )}
              </div>
            </div>
          )}

          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">E-mail</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="input-field"
              placeholder="seu@email.com"
              required
              autoComplete="email"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">Senha</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="input-field"
              placeholder="••••••••"
              required
              autoComplete="current-password"
            />
          </div>

          <button type="submit" disabled={submitting} className="btn-primary w-full py-2.5">
            <Lock className="h-4 w-4" />
            {submitting ? 'Entrando...' : 'Entrar com segurança'}
          </button>

          <div className="rounded-xl border border-border bg-canvas/70 p-3 text-[11px] text-slate-400">
            <p className="font-medium text-slate-300">Ambiente local / Demo</p>
            <p className="mt-0.5">
              E-mail: <code className="text-emerald-400">admin@finpriv.local</code> · Senha:{' '}
              <code className="text-emerald-400">FinPriv@2026!</code>
            </p>
          </div>
        </form>

        <p className="mt-6 text-center text-[11px] text-slate-500">
          Sessão protegida via cookie HttpOnly + Argon2id + Rate Limiting.
        </p>
      </div>
    </div>
  );
}
