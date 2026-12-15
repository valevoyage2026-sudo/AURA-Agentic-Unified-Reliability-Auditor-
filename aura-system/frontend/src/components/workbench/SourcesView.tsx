import React, { useEffect, useMemo, useState } from 'react';
import { AlertCircle, ArrowLeft, ArrowRight, CheckCircle2, ChevronDown, Eye, FileText, Info, Library } from 'lucide-react';
import type { AuditReportData, ClaimItem, EvidenceDetail } from './AuditWorkbench';
import { PolicyPreview } from './PolicyPreview';
import { apiFetch } from '../../services/apiClient';
import { auraStore, useAuraStore } from '../../store/useAuraStore';

interface Props {
  report: AuditReportData;
  scope: string[]; // category names the check was limited to; empty = all policies
  onBack: () => void;
}

interface LibraryItem { doc_id: string; title: string; category?: string | null; version?: number | null; last_updated?: string | null }
interface Preview { id: string; title: string; highlights: string[] }

const resultOf = (v: string) =>
  v === 'supported' ? { label: 'Matches policy', color: 'var(--or)', icon: CheckCircle2 }
  : v === 'contradicted' || v === 'invalid' ? { label: 'Conflicts with policy', color: 'var(--bad)', icon: AlertCircle }
  : { label: 'Not covered', color: 'var(--warn)', icon: AlertCircle };

const tint = (color: string, pct = 14) => `color-mix(in srgb, ${color} ${pct}%, transparent)`;
const date = (iso?: string | null) => (iso ? iso.slice(0, 10) : '');
const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

const Pill: React.FC<{ color: string; icon: React.ElementType; children: React.ReactNode }> = ({ color, children }) => (
  <span className="inline-flex items-center gap-2 text-xs font-semibold whitespace-nowrap" style={{ color }}>
    <span className="w-2.5 h-2.5 shrink-0" style={{ background: color }} aria-hidden="true" />{children}
  </span>
);

const PreviewButton: React.FC<{ onClick: () => void; label?: string }> = ({ onClick, label = 'Preview policy' }) => (
  <button type="button" onClick={onClick}
    className="inline-flex items-center gap-1.5 px-3 py-1.5 border text-xs font-semibold cursor-pointer hover:bg-[var(--card)] shrink-0"
    style={{ borderColor: 'var(--line)', color: 'var(--ink)' }}>
    <Eye className="w-3.5 h-3.5" aria-hidden="true" />{label}
  </button>
);

// The policy section with the exact sentence that was compared picked out.
const Passage: React.FC<{ ev: EvidenceDetail }> = ({ ev }) => {
  const text = ev.context && ev.context.includes(ev.snippet) ? ev.context : ev.snippet;
  const at = text.indexOf(ev.snippet);
  return (
    <p className="text-sm leading-relaxed" style={{ color: 'var(--txt)' }}>
      {at > 0 && <span style={{ color: 'var(--mut)' }}>{text.slice(0, at)}</span>}
      <mark className="px-0.5" style={{ background: tint('var(--or)', 22), color: 'var(--ink)' }}>{ev.snippet}</mark>
      {at >= 0 && at + ev.snippet.length < text.length && <span style={{ color: 'var(--mut)' }}>{text.slice(at + ev.snippet.length)}</span>}
    </p>
  );
};

const SectionTitle: React.FC<{ title: string; count?: string }> = ({ title, count }) => (
  <div className="flex items-baseline justify-between gap-3 pb-2 mb-0 border-b-2" style={{ borderColor: 'var(--ink)' }}>
    <h2 className="aura-serif text-2xl" style={{ color: 'var(--ink)' }}>{title}</h2>
    {count && <span className="text-sm" style={{ color: 'var(--mut)' }}>{count}</span>}
  </div>
);

interface RowProps {
  number: number;
  claim: ClaimItem;
  open: boolean;
  onToggle: () => void;
  children: React.ReactNode;
}

const StatementRow: React.FC<RowProps> = ({ number, claim, open, onToggle, children }) => {
  const r = resultOf(claim.verdict);
  const id = `row-${claim.claim_id}`;
  return (
    <li className="border-b last:border-b-0" style={{ borderColor: 'var(--line)' }}>
      <button type="button" onClick={onToggle} aria-expanded={open} aria-controls={id}
        className="w-full flex items-center gap-4 px-2 py-3.5 text-left cursor-pointer hover:bg-[var(--card)]">
        <span className="aura-serif w-8 text-xl tabular-nums shrink-0" style={{ color: 'var(--mut)' }}>{String(number).padStart(2, '0')}</span>
        <span className="flex-1 min-w-0 text-[15px]" style={{ color: 'var(--ink)' }}>{claim.text}</span>
        <Pill color={r.color} icon={r.icon}>{r.label}</Pill>
        <ChevronDown className={`w-5 h-5 shrink-0 transition-transform ${open ? 'rotate-180' : ''}`} style={{ color: 'var(--ink)' }} aria-hidden="true" />
      </button>
      {open && <div id={id} className="px-2 pb-4 pl-14 flex flex-col gap-3">{children}</div>}
    </li>
  );
};

export const SourcesView: React.FC<Props> = ({ report, scope, onBack }) => {
  const role = useAuraStore((s) => s.currentUser?.role);
  const [library, setLibrary] = useState<LibraryItem[] | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [open, setOpen] = useState<Set<string>>(new Set());

  useEffect(() => {
    apiFetch('/v1/policies').then((r) => (r.ok ? r.json() : [])).then(setLibrary).catch(() => setLibrary([]));
  }, []);

  const toggle = (id: string) => setOpen((prev) => { const n = new Set(prev); n.has(id) ? n.delete(id) : n.add(id); return n; });

  const rows = report.claims_breakdown.map((claim, i) => ({ claim, number: i + 1 }));
  const found = rows.filter((r) => (r.claim.evidence_details ?? []).length > 0);
  const uncovered = rows.filter((r) => (r.claim.evidence_details ?? []).length === 0);
  const total = rows.length;

  const usedCounts = useMemo(() => {
    const m = new Map<string, number>();
    found.forEach(({ claim }) => (claim.evidence_details ?? []).forEach((ev) => m.set(ev.source_id, (m.get(ev.source_id) ?? 0) + 1)));
    return m;
  }, [found]);
  const usedPolicies = useMemo(
    () => (library ?? []).filter((p) => usedCounts.has(p.doc_id)).sort((a, b) => (usedCounts.get(b.doc_id) ?? 0) - (usedCounts.get(a.doc_id) ?? 0)),
    [library, usedCounts],
  );
  const highlightsFor = (docId: string) => found.flatMap(({ claim }) => (claim.evidence_details ?? []).filter((e) => e.source_id === docId).map((e) => e.snippet));

  const canOpenLibrary = role === 'reviewer' || role === 'admin';
  const allUncovered = found.length === 0 && total > 0;

  const stats = [
    { label: 'Statements reviewed', value: total, color: 'var(--ink)' },
    { label: 'Match found', value: found.length, color: 'var(--or)' },
    { label: 'Not covered', value: uncovered.length, color: 'var(--warn)' },
  ];

  return (
    <div className="flex-1 overflow-y-auto aura-main select-text">
      <button type="button" onClick={onBack}
        className="inline-flex items-center gap-2 px-3.5 py-2 mb-5 border-2 text-sm font-semibold cursor-pointer transition-colors hover:bg-[var(--card)]"
        style={{ color: 'var(--ink)', borderColor: 'var(--ink)' }}>
        <ArrowLeft className="w-4 h-4" aria-hidden="true" />
        Back to results
      </button>

      <div className="flex flex-wrap items-start justify-between gap-4 mb-6">
        <div className="min-w-0">
          <h1 className="aura-serif text-4xl leading-tight" style={{ color: 'var(--ink)' }}>Where we found each result</h1>
          <p className="aura-serif text-lg mt-1" style={{ color: 'var(--txt)' }}>{report.document_title}</p>
          <p className="text-sm mt-1" style={{ color: 'var(--mut)' }}>{scope.length ? `Searched only in: ${scope.join(', ')}` : 'Searched all your policies'}</p>
        </div>
        <span className="inline-flex items-center gap-2 px-3 py-1.5 border text-xs font-semibold" style={{ borderColor: 'var(--or)', color: 'var(--or)' }}>
          <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />Analysis complete
        </span>
      </div>

      <dl className="grid grid-cols-1 sm:grid-cols-3 sm:divide-x border-y-2 mb-6" style={{ borderColor: 'var(--ink)' }}>
        {stats.map((s) => (
          <div key={s.label} className="px-5 py-4" style={{ borderColor: 'var(--line)' }}>
            <dt className="text-sm" style={{ color: 'var(--mut)' }}>{s.label}</dt>
            <dd className="aura-serif text-5xl leading-none mt-2 tabular-nums" style={{ color: s.color }}>{s.value}</dd>
          </div>
        ))}
      </dl>

      {uncovered.length > 0 && (
        <div role="status" className="flex flex-wrap items-center gap-4 border px-5 py-4 mb-8" style={{ background: 'var(--bg)', borderColor: 'var(--ink)' }}>
          <span className="w-9 h-9 grid place-items-center shrink-0" style={{ background: 'var(--warn)', color: 'var(--bg)' }}>
            <Info className="w-5 h-5" aria-hidden="true" />
          </span>
          <div className="flex-1 min-w-[16rem]">
            <div className="font-semibold" style={{ color: 'var(--ink)' }}>
              {allUncovered ? 'No matching policy found' : `${plural(uncovered.length, 'statement is', 'statements are')} not covered`}
            </div>
            <div className="text-sm" style={{ color: 'var(--txt)' }}>
              {allUncovered ? 'These statements aren’t covered by any policy in your library yet.' : `No policy in your library talks about ${uncovered.length === 1 ? 'it' : 'them'} yet.`}
              {scope.length ? ` The search was limited to ${scope.join(', ')}.` : ''}
            </div>
          </div>
          {canOpenLibrary && (
            <button type="button" onClick={() => auraStore.setActiveTab('OfficerPortal')}
              className="inline-flex items-center gap-2 pl-5 ml-auto border-l text-sm font-semibold cursor-pointer" style={{ color: 'var(--ink)', borderColor: 'var(--line)' }}>
              View policy library <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </button>
          )}
        </div>
      )}

      {found.length > 0 && (
        <section aria-labelledby="h-found" className="mb-10">
          <SectionTitle title="Found in your policies" count={plural(found.length, 'result', 'results')} />
          <ul className="border-x border-b" style={{ background: 'var(--bg)', borderColor: 'var(--line)' }}>
            {found.map(({ claim, number }) => (
              <StatementRow key={claim.claim_id} number={number} claim={claim} open={open.has(claim.claim_id)} onToggle={() => toggle(claim.claim_id)}>
                {(claim.evidence_details ?? []).map((ev, i) => {
                  const decided = (claim.evidence_refs ?? []).includes(ev.source_id);
                  return (
                    <div key={`${ev.source_id}-${i}`} className="border p-4 flex flex-col gap-2" style={{ background: 'var(--bg)', borderColor: 'var(--line)' }}>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="text-sm font-semibold" style={{ color: 'var(--ink)' }}>{ev.title}</div>
                        <div className="flex items-center gap-3 text-xs">
                          <span className="inline-flex items-center gap-1 font-semibold" style={{ color: decided ? 'var(--or)' : 'var(--mut)' }}>
                            {decided ? <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" /> : <Eye className="w-3.5 h-3.5" aria-hidden="true" />}
                            {decided ? 'This decided the result' : 'Also looked at'}
                          </span>
                          <span style={{ color: 'var(--mut)' }}>Closeness {Math.round(ev.confidence * 100)}%</span>
                          <PreviewButton onClick={() => setPreview({ id: ev.source_id, title: ev.title, highlights: highlightsFor(ev.source_id) })} />
                        </div>
                      </div>
                      <Passage ev={ev} />
                      <div className="text-[11px]" style={{ color: 'var(--mut)' }}>The highlighted sentence is what your statement was compared with.</div>
                    </div>
                  );
                })}
              </StatementRow>
            ))}
          </ul>
        </section>
      )}

      {uncovered.length > 0 && (
        <section aria-labelledby="h-uncovered" className="mb-10">
          <SectionTitle title="Uncovered statements" count={plural(uncovered.length, 'result', 'results')} />
          <ul className="border-x border-b" style={{ background: 'var(--bg)', borderColor: 'var(--line)' }}>
            {uncovered.map(({ claim, number }) => (
              <StatementRow key={claim.claim_id} number={number} claim={claim} open={open.has(claim.claim_id)} onToggle={() => toggle(claim.claim_id)}>
                <p className="text-sm" style={{ color: 'var(--txt)' }}>
                  None of the policies searched talk about this, so it could not be checked. Add a policy about this topic{canOpenLibrary ? ' in the Policy Library' : ', or ask your reviewer to add one,'} and check the document again.
                </p>
              </StatementRow>
            ))}
          </ul>
        </section>
      )}

      <section aria-labelledby="h-library" className="mb-10">
        <SectionTitle title="Policies used" count={library === null ? '' : plural(usedPolicies.length, 'policy', 'policies')} />
        <div className="border-x border-b" style={{ background: 'var(--bg)', borderColor: 'var(--line)' }}>
          {library && usedPolicies.length === 0 && (
            <div className="px-5 py-4 text-sm flex items-center gap-3" style={{ color: 'var(--mut)' }}><Library className="w-4 h-4" aria-hidden="true" />{library.length === 0 ? 'Your policy library is empty.' : 'No policy was used for this check.'}</div>
          )}
          <ul>
            {usedPolicies.map((p) => {
              const n = usedCounts.get(p.doc_id) ?? 0;
              return (
                <li key={p.doc_id} className="px-5 py-3.5 flex flex-wrap items-center gap-3 justify-between border-b last:border-b-0" style={{ borderColor: 'var(--line)' }}>
                  <div className="min-w-0">
                    <div className="text-sm font-semibold" style={{ color: 'var(--ink)' }}>{p.title}</div>
                    <div className="text-xs" style={{ color: 'var(--mut)' }}>
                      {[p.category, p.version ? `Version ${p.version}` : '', p.last_updated ? `Updated ${date(p.last_updated)}` : ''].filter(Boolean).join(' · ') || 'No category'}
                    </div>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="text-xs font-semibold" style={{ color: 'var(--or)' }}>{`Used for ${plural(n, 'statement', 'statements')}`}</span>
                    <PreviewButton onClick={() => setPreview({ id: p.doc_id, title: p.title, highlights: highlightsFor(p.doc_id) })} label="Preview" />
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      </section>

      {preview && <PolicyPreview docId={preview.id} title={preview.title} highlights={preview.highlights} onClose={() => setPreview(null)} />}
    </div>
  );
};
