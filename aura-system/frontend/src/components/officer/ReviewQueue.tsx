import React, { useCallback, useEffect, useState } from 'react';
import { apiFetch } from '../../services/apiClient';

interface QueueItem {
  trace_id: string;
  document_title: string;
  claim_id: string;
  text: string;
  verdict: string;
  explanation: string;
  timestamp: string;
}

const RESULT_LABEL: Record<string, string> = {
  contradicted: 'Conflicts with policy',
  invalid: 'Source not valid',
  insufficient_evidence: 'Not covered by policy',
  weak_attribution: 'Weak source match',
  supported: 'Matches policy',
};

export const ReviewQueue: React.FC = () => {
  const [items, setItems] = useState<QueueItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [overriding, setOverriding] = useState<string | null>(null);
  const [newResult, setNewResult] = useState('supported');
  const [reason, setReason] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await apiFetch('/v1/reviews');
      if (!res.ok) throw new Error('Could not load the review list.');
      setItems((await res.json()).items);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load the review list.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const decide = async (item: QueueItem, body: Record<string, string>) => {
    setError('');
    const res = await apiFetch(`/v1/reviews/${item.trace_id}/${item.claim_id}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      setError((await res.json().catch(() => ({}))).detail || 'Could not save your decision.');
      return;
    }
    setOverriding(null);
    setReason('');
    setItems((prev) => prev.filter((i) => !(i.trace_id === item.trace_id && i.claim_id === item.claim_id)));
  };

  if (loading) return <div className="text-xs" style={{ color: 'var(--mut)' }}>Loading…</div>;

  return (
    <div className="flex flex-col gap-3">
      {error && <div role="alert" className="text-xs" style={{ color: 'var(--bad)' }}>{error}</div>}
      {items.length === 0 && !error && (
        <div className="aura-card p-6 text-sm" style={{ color: 'var(--mut)' }}>
          Nothing needs review right now. Flagged statements from checked documents show up here.
        </div>
      )}
      {items.map((item) => {
        const key = `${item.trace_id}/${item.claim_id}`;
        return (
          <div key={key} className="aura-card p-4 flex flex-col gap-2">
            <div className="flex items-center justify-between gap-3">
              <span className="text-[11px]" style={{ color: 'var(--mut)' }}>{item.document_title}</span>
              <span className="aura-badge">{RESULT_LABEL[item.verdict] ?? item.verdict}</span>
            </div>
            <p className="text-sm" style={{ color: 'var(--ink)' }}>“{item.text}”</p>
            {item.explanation && <p className="text-xs" style={{ color: 'var(--mut)' }}>{item.explanation}</p>}

            {overriding === key ? (
              <div className="flex flex-col gap-2 pt-1">
                <select value={newResult} onChange={(e) => setNewResult(e.target.value)}
                  className="p-2 rounded border text-xs" style={{ background: 'var(--card)', borderColor: 'var(--line)', color: 'var(--ink)' }}>
                  <option value="supported">Matches policy</option>
                  <option value="contradicted">Conflicts with policy</option>
                  <option value="insufficient_evidence">Not covered by policy</option>
                </select>
                <textarea value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why are you changing this result?"
                  className="p-2 rounded border text-xs" rows={2} style={{ background: 'var(--card)', borderColor: 'var(--line)', color: 'var(--ink)' }} />
                <div className="flex gap-2">
                  <button type="button" disabled={!reason.trim()} onClick={() => decide(item, { decision: 'override', new_verdict: newResult, reason })}
                    className="px-3 py-1.5 rounded text-xs font-semibold text-white cursor-pointer disabled:opacity-50" style={{ background: 'var(--nav)' }}>
                    Save change
                  </button>
                  <button type="button" onClick={() => setOverriding(null)} className="px-3 py-1.5 rounded text-xs cursor-pointer border"
                    style={{ borderColor: 'var(--line)', color: 'var(--ink)' }}>Cancel</button>
                </div>
              </div>
            ) : (
              <div className="flex gap-2 pt-1">
                <button type="button" onClick={() => decide(item, { decision: 'confirm' })}
                  className="px-3 py-1.5 rounded text-xs font-semibold text-white cursor-pointer" style={{ background: 'var(--nav)' }}>
                  Confirm result
                </button>
                <button type="button" onClick={() => { setOverriding(key); setNewResult('supported'); }}
                  className="px-3 py-1.5 rounded text-xs cursor-pointer border" style={{ borderColor: 'var(--line)', color: 'var(--ink)' }}>
                  Change result
                </button>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
};
