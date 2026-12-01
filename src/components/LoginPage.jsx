import React, { useState } from 'react';
import {
  Database,
  Mail,
  Lock,
  User,
  Eye,
  EyeOff,
  ArrowRight,
  AlertCircle,
  Loader2
} from 'lucide-react';

export default function LoginPage({ onAuthSuccess }) {
  const [isSignup, setIsSignup] = useState(false);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState(null);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (isLoading) return;

    setError(null);
    setIsLoading(true);

    try {
      const endpoint = isSignup ? '/api/auth/signup' : '/api/auth/login';
      const payload = isSignup
        ? { name: name.trim(), email: email.trim(), password }
        : { email: email.trim(), password };

      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      const data = await res.json().catch(() => ({}));

      if (!res.ok || !data.success) {
        throw new Error(data.detail || data.message || 'Authentication failed.');
      }

      localStorage.setItem('filespace_token', data.token);
      localStorage.setItem('filespace_user', JSON.stringify(data.user));
      onAuthSuccess(data.user, data.token);
    } catch (err) {
      setError(err.message || 'Unable to connect to server.');
    } finally {
      setIsLoading(false);
    }
  };

  const toggleMode = () => {
    setIsSignup((prev) => !prev);
    setError(null);
  };

  return (
    <div className="min-h-screen w-full bg-[#f3f5f9] flex flex-col justify-between p-5 md:p-8 select-none">
      {/* Center Auth Card */}
      <main className="w-full max-w-[410px] mx-auto my-auto py-8">
        <div className="text-center mb-7">
          <div className="w-12 h-12 rounded-2xl bg-[#172033] text-white flex items-center justify-center mx-auto mb-4 shadow-[0_12px_28px_rgba(23,32,51,0.2)]">
            <Database className="w-5 h-5 stroke-[1.8]" />
          </div>
          <h1 className="text-[26px] md:text-[28px] font-bold text-[#172033] tracking-[-0.03em]">
            {isSignup ? 'Create your account' : 'Welcome back'}
          </h1>
          <p className="text-[13px] text-[#788397] mt-1.5">
            {isSignup
              ? 'Sign up to analyze documents, datasets, and generate reports.'
              : 'Sign in to continue to your FileSpace workspace.'}
          </p>
        </div>

        <div className="rounded-[24px] border border-[#dce4ef] bg-white p-6 md:p-7 shadow-[0_18px_45px_rgba(23,32,51,0.07)]">
          {error && (
            <div className="mb-4 rounded-xl bg-red-50 border border-red-200 px-3.5 py-2.5 flex items-start gap-2 text-red-700 text-[12.5px]">
              <AlertCircle className="w-4 h-4 text-red-500 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            {isSignup && (
              <div>
                <label className="block text-[11px] font-semibold uppercase tracking-[0.1em] text-[#68768b] mb-1.5">
                  Full name
                </label>
                <div className="relative">
                  <User className="w-4 h-4 text-[#98a3b3] absolute left-3.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="e.g. Vishali K"
                    className="w-full rounded-xl border border-[#d8e0ea] bg-[#fbfcfd] pl-10 pr-3.5 py-2.5 text-[13.5px] text-[#172033] placeholder:text-[#a0a9b7] focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#4f7db8]/15 focus:border-[#4f7db8] transition-all"
                  />
                </div>
              </div>
            )}

            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-[0.1em] text-[#68768b] mb-1.5">
                Email address
              </label>
              <div className="relative">
                <Mail className="w-4 h-4 text-[#98a3b3] absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@example.com"
                  className="w-full rounded-xl border border-[#d8e0ea] bg-[#fbfcfd] pl-10 pr-3.5 py-2.5 text-[13.5px] text-[#172033] placeholder:text-[#a0a9b7] focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#4f7db8]/15 focus:border-[#4f7db8] transition-all"
                />
              </div>
            </div>

            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-[0.1em] text-[#68768b] mb-1.5">
                Password
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-[#98a3b3] absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type={showPassword ? 'text' : 'password'}
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={isSignup ? 'Create a password (min 6 chars)' : 'Enter your password'}
                  className="w-full rounded-xl border border-[#d8e0ea] bg-[#fbfcfd] pl-10 pr-10 py-2.5 text-[13.5px] text-[#172033] placeholder:text-[#a0a9b7] focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#4f7db8]/15 focus:border-[#4f7db8] transition-all"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-[#98a3b3] hover:text-[#475569] p-1 cursor-pointer"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={isLoading}
              className="w-full mt-2 bg-[#172033] hover:bg-[#26324a] disabled:opacity-50 text-white text-[13.5px] font-semibold py-3 px-4 rounded-xl flex items-center justify-center gap-2 shadow-[0_10px_24px_rgba(23,32,51,0.18)] transition-all cursor-pointer"
            >
              {isLoading ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <>
                  <span>{isSignup ? 'Continue' : 'Log in'}</span>
                  <ArrowRight className="w-4 h-4" />
                </>
              )}
            </button>
          </form>

          <div className="mt-5 pt-4 border-t border-[#edf0f4] text-center">
            <p className="text-[12.5px] text-[#68768b]">
              {isSignup ? 'Already have an account?' : "Don't have an account?"}{' '}
              <button
                type="button"
                onClick={toggleMode}
                className="font-semibold text-[#172033] hover:underline cursor-pointer"
              >
                {isSignup ? 'Log in' : 'Sign up'}
              </button>
            </p>
          </div>
        </div>
      </main>

      {/* Minimal Footer */}
      <footer className="text-center text-[11px] text-[#8994a4]">
        FileSpace · AI Document &amp; Data Analysis Workspace
      </footer>
    </div>
  );
}