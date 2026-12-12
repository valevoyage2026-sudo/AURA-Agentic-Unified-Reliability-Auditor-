import React, { useCallback, useEffect, useState } from 'react';
import { Member, Role, addMember, listMembers, setMemberActive, setAccentColor, uploadLogo, removeLogo, OrgProfile } from '../../services/apiClient';
import { auraStore, useAuraStore } from '../../store/useAuraStore';
import { OrgLogo } from '../layout/OrgLogo';

const field = 'w-full p-2.5 rounded border text-xs outline-none';
const fieldStyle = { background: 'var(--card)', borderColor: 'var(--line)', color: 'var(--ink)' } as const;

export const MembersPanel: React.FC = () => {
  const [members, setMembers] = useState<Member[]>([]);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>('user');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    listMembers().then(setMembers).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await addMember({ name: name.trim(), email: email.trim(), role, password });
      setName(''); setEmail(''); setPassword(''); setRole('user');
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not add the member.');
    } finally {
      setBusy(false);
    }
  };

  const toggle = async (m: Member) => {
    setError('');
    try {
      await setMemberActive(m.id, !m.active);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update the member.');
    }
  };

  const organization = useAuraStore((s) => s.organization);
  const [brandError, setBrandError] = useState('');
  const [colour, setColour] = useState(organization?.accent_color || '#1e7b5e');

  const brand = async (action: () => Promise<OrgProfile>) => {
    setBrandError('');
    try {
      auraStore.setState({ organization: await action() });
    } catch (err) {
      setBrandError(err instanceof Error ? err.message : 'Could not save.');
    }
  };

  return (
    <div className="flex-1 overflow-auto p-6 lg:p-10">
      <h2 className="aura-serif text-xl font-bold mb-1" style={{ color: 'var(--ink)' }}>Organization</h2>
      <p className="text-xs mb-4" style={{ color: 'var(--mut)' }}>Logo (PNG or JPEG, up to 200 KB) and accent colour shown to everyone in your organization.</p>
      <div className="flex flex-wrap items-center gap-4 mb-2 text-xs" style={{ color: 'var(--ink)' }}>
        <OrgLogo className="h-10 w-auto max-w-[160px] object-contain" />
        <label className="cursor-pointer underline" style={{ color: 'var(--link)' }}>
          {organization?.logo_url ? 'Replace logo' : 'Upload logo'}
          <input type="file" accept="image/png,image/jpeg" className="sr-only"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) brand(() => uploadLogo(f)); e.target.value = ''; }} />
        </label>
        {organization?.logo_url && (
          <button type="button" className="cursor-pointer underline" style={{ color: 'var(--link)' }} onClick={() => brand(removeLogo)}>Remove logo</button>
        )}
        <label className="flex items-center gap-2">
          Accent colour
          <input type="color" value={colour} onChange={(e) => setColour(e.target.value)} aria-label="Accent colour" />
        </label>
        <button type="button" className="cursor-pointer underline" style={{ color: 'var(--link)' }} onClick={() => brand(() => setAccentColor(colour))}>Save colour</button>
        {organization?.accent_color && (
          <button type="button" className="cursor-pointer underline" style={{ color: 'var(--link)' }} onClick={() => brand(() => setAccentColor(null))}>Use default colour</button>
        )}
      </div>
      {brandError && <div role="alert" className="text-xs mb-4" style={{ color: 'var(--bad)' }}>{brandError}</div>}

      <h2 className="aura-serif text-xl font-bold mb-1 mt-8" style={{ color: 'var(--ink)' }}>Members</h2>
      <p className="text-xs mb-6" style={{ color: 'var(--mut)' }}>
        Add the people in your organization. Give each person a starting password and ask them to change it.
      </p>

      <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2 mb-4">
        <input className={field} style={fieldStyle} placeholder="Name" aria-label="Name" value={name} onChange={(e) => setName(e.target.value)} required />
        <input className={field} style={fieldStyle} type="email" placeholder="Email" aria-label="Email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <select className={field} style={fieldStyle} aria-label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
          <option value="user">User: checks documents</option>
          <option value="reviewer">Reviewer: manages policies, reviews results</option>
          <option value="admin">Admin: also manages members</option>
        </select>
        <input className={field} style={fieldStyle} type="password" placeholder="Starting password (8+ characters)" aria-label="Starting password" minLength={8} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        <button type="submit" disabled={busy} className="py-2.5 rounded text-xs font-semibold text-white cursor-pointer disabled:opacity-60 sm:col-span-2" style={{ background: 'var(--nav)' }}>
          {busy ? 'Adding…' : 'Add member'}
        </button>
      </form>
      {error && <div role="alert" className="text-xs mb-4" style={{ color: 'var(--bad)' }}>{error}</div>}

      <table className="w-full text-xs" style={{ color: 'var(--ink)' }}>
        <thead>
          <tr className="text-left" style={{ color: 'var(--mut)' }}>
            <th scope="col" className="py-2 font-medium">Name</th><th scope="col" className="font-medium">Email</th><th scope="col" className="font-medium">Role</th><th scope="col"><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {members.map((m) => (
            <tr key={m.id} className="border-t" style={{ borderColor: 'var(--line)', opacity: m.active ? 1 : 0.55 }}>
              <td className="py-2">{m.name}</td>
              <td>{m.email}</td>
              <td className="capitalize">{m.role}{m.active ? '' : ' (inactive)'}</td>
              <td className="text-right">
                <button type="button" onClick={() => toggle(m)} className="cursor-pointer underline" style={{ color: 'var(--link)' }}>
                  {m.active ? 'Deactivate' : 'Reactivate'}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};
