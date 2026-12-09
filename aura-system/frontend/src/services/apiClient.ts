// Single place for talking to the backend: base URL, saved sign-in, and the auth header.
export const API_URL: string = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';

const TOKEN_KEY = 'aura.token';

export const getToken = (): string | null => sessionStorage.getItem(TOKEN_KEY);
export const setToken = (token: string | null) => {
  if (token) sessionStorage.setItem(TOKEN_KEY, token);
  else sessionStorage.removeItem(TOKEN_KEY);
};

export interface OrgProfile {
  org_id: string;
  name: string;
  policy_pack: string;
  logo_url?: string | null;
  accent_color?: string | null;
}

export interface SessionData {
  access_token: string;
  user: { id: string; email: string; name: string; role: 'user' | 'reviewer'; department: string };
  organization: OrgProfile;
}

export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers || {});
  const token = getToken();
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const res = await fetch(`${API_URL}${path}`, { ...init, headers });
  if (res.status === 401 && token) {
    // Session expired or invalid: drop it and let the app return to the sign-in page.
    setToken(null);
    window.dispatchEvent(new Event('aura:signed-out'));
  }
  return res;
}

export async function login(email: string, password: string): Promise<SessionData> {
  const res = await fetch(`${API_URL}/v1/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || 'Could not sign in.');
  return res.json();
}

export async function demoLogin(role: 'user' | 'reviewer'): Promise<SessionData> {
  const res = await fetch(`${API_URL}/v1/auth/demo`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ role }),
  });
  if (!res.ok) throw new Error('Demo sign-in is not enabled on this server.');
  return res.json();
}

export async function restoreSession(): Promise<SessionData | null> {
  if (!getToken()) return null;
  const res = await apiFetch('/v1/auth/me');
  return res.ok ? res.json() : null;
}

export async function registerOrg(input: { org_name: string; name: string; email: string; password: string }): Promise<SessionData> {
  const res = await fetch(`${API_URL}/v1/auth/register-org`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...input, policy_pack: 'registrar' }),
  });
  if (!res.ok) {
    const detail = (await res.json().catch(() => ({}))).detail;
    throw new Error(typeof detail === 'string' ? detail : 'Could not create the organization.');
  }
  return res.json();
}
