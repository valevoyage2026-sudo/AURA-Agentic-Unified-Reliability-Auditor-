import React, { useEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { apiFetch } from '../../services/apiClient';

interface Props {
  docId: string;
  title: string;
  highlights: string[]; // sentences used in this check, picked out in the text
  onClose: () => void;
}

interface Policy {
  title: string;
  category?: string | null;
  version?: number | null;
  last_updated?: string | null;
  url?: string | null;
  content: string;
}

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

const Paragraph: React.FC<{ text: string; pattern: RegExp | null }> = ({ text, pattern }) => {
  if (!pattern) return <p>{text}</p>;
  return (
    <p>
      {text.split(pattern).map((part, i) =>
        i % 2 === 1
          ? <mark key={i} data-used className="px-0.5" style={{ background: 'color-mix(in srgb, var(--or) 24%, transparent)', color: 'var(--ink)' }}>{part}</mark>
          : <React.Fragment key={i}>{part}</React.Fragment>
      )}
    </p>
  );
};

export const PolicyPreview: React.FC<Props> = ({ docId, title, highlights, onClose }) => {
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [error, setError] = useState('');
  const bodyRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('keydown', onKey); opener?.focus?.(); };
  }, [onClose]);

  useEffect(() => {
    let live = true;
    apiFetch(`/v1/policies/${encodeURIComponent(docId)}`)
      .then(async (r) => {
        if (!r.ok) throw new Error('This policy could not be opened. It may have been removed.');
        return r.json();
      })
      .then((p) => live && setPolicy(p))
      .catch((e) => live && setError(e instanceof Error ? e.message : 'This policy could not be opened.'));
    return () => { live = false; };
  }, [docId]);

  useEffect(() => {
    if (policy) bodyRef.current?.querySelector('[data-used]')?.scrollIntoView({ block: 'center' });
  }, [policy]);

  const unique = [...new Set(highlights.filter(Boolean))].sort((a, b) => b.length - a.length);
  const pattern = unique.length ? new RegExp(`(${unique.map(escapeRe).join('|')})`, 'g') : null;
  const paragraphs = (policy?.content ?? '').split(/\n{2,}/).map((p) => p.trim()).filter(Boolean);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4" style={{ background: 'rgba(8, 28, 22, 0.45)' }} onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="preview-title"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-3xl max-h-[88vh] flex flex-col border-2 shadow-xl"
        style={{ background: 'var(--bg)', borderColor: 'var(--ink)', color: 'var(--txt)' }}
      >
        <div className="flex items-start justify-between gap-4 p-5 border-b" style={{ borderColor: 'var(--line)' }}>
          <div className="min-w-0">
            <h2 id="preview-title" className="aura-serif text-2xl" style={{ color: 'var(--ink)' }}>{policy?.title ?? title}</h2>
            <p className="text-xs mt-1" style={{ color: 'var(--mut)' }}>
              {[policy?.category, policy?.version ? `Version ${policy.version}` : '', policy?.last_updated ? `Updated ${policy.last_updated.slice(0, 10)}` : ''].filter(Boolean).join(' · ') || 'Policy document'}
            </p>
            {highlights.length > 0 && policy && (
              <p className="text-xs mt-2">
                <mark className="px-1" style={{ background: 'color-mix(in srgb, var(--or) 24%, transparent)', color: 'var(--ink)' }}>Highlighted</mark>
                <span style={{ color: 'var(--mut)' }}> text is what was used in this check.</span>
              </p>
            )}
          </div>
          <button ref={closeRef} type="button" onClick={onClose} aria-label="Close preview"
            className="p-1.5 border cursor-pointer shrink-0" style={{ borderColor: 'var(--line)', color: 'var(--ink)' }}>
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        <div ref={bodyRef} className="overflow-y-auto p-6 flex flex-col gap-4 text-sm leading-relaxed" style={{ background: 'var(--bg)' }}>
          {error && <div role="alert" style={{ color: 'var(--bad)' }}>{error}</div>}
          {!error && !policy && <div style={{ color: 'var(--mut)' }}>Opening the policy…</div>}
          {paragraphs.map((p, i) => <Paragraph key={i} text={p} pattern={pattern} />)}
        </div>
      </div>
    </div>
  );
};
