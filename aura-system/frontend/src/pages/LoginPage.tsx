import React, { useState } from 'react';
import { auraStore } from '../store/useAuraStore';
import { demoLogin, login, registerOrg } from '../services/apiClient';
import { ArrowLeft, ArrowRight, Lock, Mail } from 'lucide-react';

const DEMO_ENABLED = import.meta.env.VITE_DEMO_LOGIN === 'true';

export const LoginPage: React.FC = () => {
  const [mode, setMode] = useState<'signin' | 'create'>('signin');
  const [orgName, setOrgName] = useState('');
  const [inviteCode, setInviteCode] = useState('');
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const run = async (action: () => Promise<Parameters<typeof auraStore.startSession>[0]>) => {
    setBusy(true);
    setError('');
    try {
      auraStore.startSession(await action());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not sign in.');
    } finally {
      setBusy(false);
    }
  };

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (mode === 'create') run(() => registerOrg({ org_name: orgName.trim(), name: fullName.trim(), email: email.trim(), password, invite_code: inviteCode.trim() || undefined }));
    else run(() => login(email.trim(), password));
  };

  return (
    <div className="min-h-screen flex flex-col md:flex-row font-sans" style={{ background: 'var(--bg)', color: 'var(--txt)' }}>
      <div
        className="flex-1 p-8 lg:p-12 flex flex-col gap-16 hidden md:flex border-r"
        style={{
          borderColor: 'var(--line)',
          backgroundColor: 'var(--card)',
          backgroundImage: "linear-gradient(160deg, color-mix(in srgb, var(--card) 92%, transparent) 0%, color-mix(in srgb, var(--card) 60%, transparent) 45%, transparent 80%), url('/assets/aura/landing-bg.jpg')",
          backgroundSize: 'cover',
          backgroundPosition: 'right bottom',
        }}
      >
        <div className="flex items-center gap-3">
          <img src="/assets/aura/logo.svg" alt="AURA" className="w-7 h-7" />
          <b className="tracking-widest text-lg font-semibold" style={{ color: 'var(--ink)' }}>AURA</b>
          <small className="border-l pl-3 text-xs tracking-wider" style={{ borderColor: 'var(--line)', color: 'var(--mut)' }}>
            Audit · Verify · Trust
          </small>
        </div>
        <div className="max-w-md">
          <h1 className="text-4xl aura-serif leading-[1.15]  text-balance mb-4" style={{ color: 'var(--ink)' }}>
            Check documents against your own policies.
          </h1>
          <p className="text-base leading-relaxed" style={{ color: 'var(--txt)' }}>
            Users check documents and see the exact policy behind every result. Reviewers manage the policy library and look at flagged results.
          </p>
        </div>
      </div>

      <div className="flex-1 flex flex-col justify-center p-6 sm:p-10 lg:p-16">
        <div className="w-full max-w-sm mx-auto">
          <button
            type="button"
            onClick={() => auraStore.setViewState('landing')}
            className="inline-flex items-center gap-2 px-3.5 py-2 mb-6 rounded-md border text-sm font-semibold cursor-pointer transition-colors hover:bg-[var(--card)]"
            style={{ color: 'var(--ink)', borderColor: 'var(--ink)', background: 'transparent' }}
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" />
            Back to home
          </button>
          <h2 className="text-2xl aura-serif mb-1" style={{ color: 'var(--ink)' }}>
            {mode === 'create' ? 'Create your organization' : 'Sign in'}
          </h2>
          <p className="text-sm mb-6" style={{ color: 'var(--mut)' }}>
            {mode === 'create'
              ? 'You become the organization admin. You can add your team afterwards.'
              : 'Use the account your organization gave you.'}
          </p>

          <form onSubmit={onSubmit} className="flex flex-col gap-3">
            {mode === 'create' && (
              <>
            <label className="flex flex-col gap-1 text-xs font-medium" style={{ color: 'var(--ink)' }}>
              Organization name
              <input
                type="text" value={orgName} onChange={(e) => setOrgName(e.target.value)} required
                className="w-full p-2.5 rounded border text-xs outline-none"
                style={{ background: 'var(--card)', borderColor: 'var(--line)', color: 'var(--ink)' }}
              />
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium" style={{ color: 'var(--ink)' }}>
              Your name
              <input
                type="text" value={fullName} onChange={(e) => setFullName(e.target.value)} required
                className="w-full p-2.5 rounded border text-xs outline-none"
                style={{ background: 'var(--card)', borderColor: 'var(--line)', color: 'var(--ink)' }}
              />
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium" style={{ color: 'var(--ink)' }}>
              Invite code <span style={{ color: 'var(--mut)', fontWeight: 400 }}>(if your operator gave you one)</span>
              <input
                type="password" value={inviteCode} onChange={(e) => setInviteCode(e.target.value)} autoComplete="off"
                className="w-full p-2.5 rounded border text-xs outline-none"
                style={{ background: 'var(--card)', borderColor: 'var(--line)', color: 'var(--ink)' }}
              />
            </label>
              </>
            )}
            <label className="flex flex-col gap-1 text-xs font-medium" style={{ color: 'var(--ink)' }}>
              Email
              <span className="relative">
                <Mail className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--mut)' }} />
                <input
                  type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username"
                  className="w-full p-2.5 pl-9 rounded border text-xs outline-none"
                  style={{ background: 'var(--card)', borderColor: 'var(--line)', color: 'var(--ink)' }}
                />
              </span>
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium" style={{ color: 'var(--ink)' }}>
              Password
              <span className="relative">
                <Lock className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--mut)' }} />
                <input
                  type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete={mode === 'create' ? 'new-password' : 'current-password'} minLength={mode === 'create' ? 8 : undefined}
                  className="w-full p-2.5 pl-9 rounded border text-xs outline-none"
                  style={{ background: 'var(--card)', borderColor: 'var(--line)', color: 'var(--ink)' }}
                />
              </span>
            </label>

            {error && <div role="alert" className="text-xs" style={{ color: 'var(--bad)' }}>{error}</div>}

            <button
              type="submit" disabled={busy}
              className="w-full py-2.5 rounded text-xs font-semibold text-white cursor-pointer mt-1 flex items-center justify-center gap-2 disabled:opacity-60"
              style={{ background: 'var(--nav)' }}
            >
              {busy ? 'Please wait…' : mode === 'create' ? 'Create organization' : 'Sign in'} <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </form>

          <button
            type="button"
            onClick={() => { setMode(mode === 'create' ? 'signin' : 'create'); setError(''); }}
            className="w-full mt-4 py-3 rounded-lg border-2 text-sm font-semibold cursor-pointer transition-colors hover:opacity-90"
            style={{ borderColor: 'var(--or)', color: 'var(--or)', background: 'transparent' }}
          >
            {mode === 'create' ? 'I already have an account' : 'Create a new organization'}
          </button>

          {DEMO_ENABLED && mode === 'signin' && (
            <div className="grid grid-cols-2 gap-2 pt-4">
              <button type="button" disabled={busy} onClick={() => run(() => demoLogin('reviewer'))}
                className="py-2 rounded border text-[11px] font-semibold cursor-pointer"
                style={{ borderColor: 'var(--line)', background: 'var(--card)', color: 'var(--ink)' }}>
                Demo: Reviewer
              </button>
              <button type="button" disabled={busy} onClick={() => run(() => demoLogin('user'))}
                className="py-2 rounded border text-[11px] font-semibold cursor-pointer"
                style={{ borderColor: 'var(--line)', background: 'var(--card)', color: 'var(--ink)' }}>
                Demo: User
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
