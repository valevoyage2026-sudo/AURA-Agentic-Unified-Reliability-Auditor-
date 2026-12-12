import React, { useState, useEffect } from 'react';
import { apiFetch } from '../../services/apiClient';
import {
  ShieldCheck,
  FileText,
  AlertTriangle,
  ArrowUpRight,
  Database,
  Search,
  ChevronRight,
  Activity,
  Cpu,
  Layers,
  Sparkles,
  HelpCircle,
  BarChart3,
  CheckCircle2,
  Clock,
  Scale
} from 'lucide-react';
import { useAuraStore, auraStore } from '../../store/useAuraStore';
import { AgentId } from '../../types/verification';

interface AuditRecord {
  id: string;
  title: string;
  domain: 'Financial' | 'Legal' | 'Healthcare' | 'Regulatory' | 'Academic';
  timestamp: string;
  claimsCount: number;
  score: number;
  status: 'Reliable' | 'Borderline' | 'Unreliable';
  traceId: string;
}

const agentIcons: Record<string, React.FC<{ className?: string }>> = {
  orchestrator: Layers,
  planner: HelpCircle,
  searcher: Search,
  researcher: Database,
  verifier: CheckCircle2,
  analyst: Cpu,
  evaluator: Scale,
  writer: Sparkles,
};

export const MinimalDashboard: React.FC = () => {
  const theme = useAuraStore((s) => s.theme);
  const currentUser = useAuraStore((s) => s.currentUser);
  const isDark = theme === 'dark';
  const agents = useAuraStore((s) => s.agents);
  const [filterDomain, setFilterDomain] = useState<string>('All');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [metrics, setMetrics] = useState<{
    total_audits: number;
    overall_reliability_rate: number;
    contradictions_intercepted: number;
    ground_truth_documents_active: number;
    claims_per_audit: number;
    abstention_rate: number;
    reviews_total: number;
    override_rate: number;
  }>({
    total_audits: 0,
    overall_reliability_rate: 0,
    contradictions_intercepted: 0,
    ground_truth_documents_active: 0,
    claims_per_audit: 0,
    abstention_rate: 0,
    reviews_total: 0,
    override_rate: 0,
  });
  const [liveReports, setLiveReports] = useState<AuditRecord[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const fetchDashboardData = async () => {
      setLoading(true);
      const role = currentUser?.role || 'reviewer';
      try {
        const [mRes, rRes] = await Promise.all([
          apiFetch('/v1/audit/metrics'),
          apiFetch('/v1/audit/reports'),
        ]);
        if (mRes.ok) {
          const mData = await mRes.json();
          setMetrics(mData);
        }
        if (rRes.ok) {
          const rData = await rRes.json();
          if (rData.reports && Array.isArray(rData.reports) && rData.reports.length > 0) {
            setLiveReports(rData.reports.map((r: any) => ({
              id: r.trace_id.replace('trace_', 'aud-'),
              title: r.document_title || 'Document Compliance Audit',
              domain: (r.domain.charAt(0).toUpperCase() + r.domain.slice(1)) as any,
              timestamp: r.timestamp ? r.timestamp.replace('T', ' ').slice(0, 19) : new Date().toISOString().replace('T', ' ').slice(0, 19),
              claimsCount: r.total_claims || 4,
              score: r.overall_score || 0.9,
              status: r.reliability_bucket === 'reliable' ? 'Reliable' : r.reliability_bucket === 'borderline' ? 'Borderline' : 'Unreliable',
              traceId: r.trace_id,
            })));
          }
        }
      } catch {
        // Offline: show an empty list
      } finally {
        setLoading(false);
      }
    };

    fetchDashboardData();
  }, [currentUser]);

  const filtered = liveReports.filter((item) => {
    const matchesDomain = filterDomain === 'All' || item.domain === filterDomain;
    const matchesSearch = item.title.toLowerCase().includes(searchQuery.toLowerCase()) || item.traceId.includes(searchQuery);
    return matchesDomain && matchesSearch;
  });

  const agentList = Object.values(agents);

  return (
    <div className="flex-1 flex flex-col h-full overflow-y-auto aura-main gap-5" style={{ background: 'var(--bg)', color: 'var(--txt)' }}>
      {/* Editorial Header (per aura.html measurements) */}
      <div className="relative mb-1">
        <div className="aura-ey font-bold uppercase">
          OVERVIEW
        </div>
        <h1 className="aura-h1">Overview</h1>
        <div className="aura-lead">
          See how many documents have been checked, how many statements match your policies, and the full list of reports.
        </div>
        <div className="aura-tag font-mono hidden md:block select-none">
          REVIEWER
        </div>
      </div>
      {/* Top Overview Metric Cards - Warm Editorial & Deep Navy Architecture */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        {/* Total Audits */}
        <div
          className="p-4 rounded-lg border flex flex-col justify-between transition-all"
          style={{ background: 'var(--card)', borderColor: 'var(--line)' }}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--mut)' }}>
              Documents checked
            </span>
            <div className="p-1.5 rounded-md" style={{ background: 'var(--bg)', color: 'var(--ink)' }}>
              <FileText className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline justify-between">
            <span className="text-2xl font-bold tracking-tight tabular-nums" style={{ color: 'var(--ink)' }}>
              {metrics.total_audits > 0 ? metrics.total_audits : liveReports.length}
            </span>
            <span
              className="text-xs font-semibold px-2 py-0.5 rounded border"
              style={{ background: 'var(--bg)', color: 'var(--txt)', borderColor: 'var(--line)' }}
            >
              All time
            </span>
          </div>
        </div>

        {/* Reliability Score */}
        <div
          className="p-4 rounded-lg border flex flex-col justify-between transition-all"
          style={{ background: 'var(--card)', borderColor: 'var(--line)' }}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--mut)' }}>
              Statements that match policy
            </span>
            <div className="p-1.5 rounded-md" style={{ background: 'rgba(31, 157, 85, 0.1)', color: 'var(--ok)' }}>
              <ShieldCheck className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline justify-between">
            <span className="text-2xl font-bold tracking-tight tabular-nums" style={{ color: 'var(--ok)' }}>
              {(metrics.overall_reliability_rate * 100).toFixed(1)}%
            </span>
            <span
              className="text-xs font-semibold px-2 py-0.5 rounded border"
              style={{ background: 'rgba(31, 157, 85, 0.08)', color: 'var(--ok)', borderColor: 'rgba(31, 157, 85, 0.25)' }}
            >
              Share checked
            </span>
          </div>
        </div>

        {/* Non-Compliance Flagged */}
        <div
          className="p-4 rounded-lg border flex flex-col justify-between transition-all"
          style={{ background: 'var(--card)', borderColor: 'var(--line)' }}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--mut)' }}>
              Conflicts found
            </span>
            <div className="p-1.5 rounded-md" style={{ background: 'rgba(30, 123, 94, 0.1)', color: 'var(--or)' }}>
              <AlertTriangle className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline justify-between">
            <span className="text-2xl font-bold tracking-tight tabular-nums" style={{ color: 'var(--or)' }}>
              {metrics.contradictions_intercepted}
            </span>
            <span
              className="text-xs font-semibold px-2 py-0.5 rounded border"
              style={{ background: 'rgba(30, 123, 94, 0.08)', color: 'var(--or)', borderColor: 'rgba(30, 123, 94, 0.25)' }}
            >
              Needs review
            </span>
          </div>
        </div>

        {/* Knowledge Standards */}
        <div
          className="p-4 rounded-lg border flex flex-col justify-between transition-all"
          style={{ background: 'var(--card)', borderColor: 'var(--line)' }}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--mut)' }}>
              Policy library
            </span>
            <div className="p-1.5 rounded-md" style={{ background: 'var(--bg)', color: 'var(--ink)' }}>
              <Database className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline justify-between">
            <span className="text-2xl font-bold tracking-tight tabular-nums" style={{ color: 'var(--ink)' }}>
              {metrics.ground_truth_documents_active}
            </span>
            <span
              className="text-xs font-semibold px-2 py-0.5 rounded border"
              style={{ background: 'var(--bg)', color: 'var(--txt)', borderColor: 'var(--line)' }}
            >
              In use
            </span>
          </div>
        </div>
      </div>

{/* Second row: how the checks and reviewers are behaving */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {[
          { label: 'Statements per document', value: metrics.claims_per_audit.toFixed(1), note: 'Average' },
          { label: 'Not covered by policy', value: `${(metrics.abstention_rate * 100).toFixed(1)}%`, note: 'Share of statements' },
          { label: 'Reviewer overrides', value: `${(metrics.override_rate * 100).toFixed(1)}%`, note: `${metrics.reviews_total} reviewed` },
        ].map((tile) => (
          <div key={tile.label} className="p-4 rounded-lg border" style={{ background: 'var(--card)', borderColor: 'var(--line)' }}>
            <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--mut)' }}>{tile.label}</span>
            <div className="mt-3 flex items-baseline justify-between">
              <span className="text-2xl font-bold tracking-tight tabular-nums" style={{ color: 'var(--ink)' }}>{tile.value}</span>
              <span className="text-xs" style={{ color: 'var(--mut)' }}>{tile.note}</span>
            </div>
          </div>
        ))}
      </div>

{/* Main Audit Executions Center - Warm Editorial Table */}
      <div
        className="flex-1 rounded-lg border flex flex-col overflow-hidden shadow-xs"
        style={{ background: 'var(--card)', borderColor: 'var(--line)' }}
      >
        {/* Table Header Controls */}
        <div
          className="p-4 border-b flex flex-wrap items-center justify-between gap-3"
          style={{ borderColor: 'var(--line)', background: 'var(--bg)' }}
        >
          <div>
            <div className="text-sm font-bold flex items-center gap-2" style={{ color: 'var(--ink)' }}>
              All reports
            </div>
            <div className="text-xs mt-0.5" style={{ color: 'var(--mut)' }}>
              Every document that has been checked.
            </div>
          </div>

          <div className="flex items-center gap-3">
            {/* Search Input */}
            <div
              className="flex items-center gap-2 px-3 py-1.5 rounded-md border text-xs shadow-xs"
              style={{ background: 'var(--card)', borderColor: 'var(--line)', color: 'var(--ink)' }}
            >
              <Search className="w-3.5 h-3.5" style={{ color: 'var(--mut)' }} />
              <input
                type="text"
                placeholder="Search by document name..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="bg-transparent outline-none w-44 text-xs font-medium"
                style={{ color: 'var(--ink)' }}
              />
            </div>

{/* New Audit Button */}
            <button
              onClick={() => auraStore.setActiveTab('AuditWorkbench')}
              className="px-3.5 py-1.5 rounded-md font-semibold text-xs transition-colors flex items-center gap-1.5 cursor-pointer"
              style={{
                background: 'linear-gradient(90deg, #0f3f32, #63b294)',
                color: '#fff',
                boxShadow: '0 4px 10px rgba(30, 123, 94, 0.27)',
              }}
            >
              Check a document <ArrowUpRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* Minimal Enterprise Data Table */}
        <div className="flex-1 overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr
                className="border-b text-[10px] font-bold uppercase tracking-wider"
                style={{ borderColor: 'var(--line)', background: 'var(--bg)', color: 'var(--mut)' }}
              >
                <th className="py-2.5 px-4">Document</th>
                <th className="py-2.5 px-4">Date</th>
                <th className="py-2.5 px-4">Statements</th>
                <th className="py-2.5 px-4">Policy match</th>
                <th className="py-2.5 px-4">Status</th>
                <th className="py-2.5 px-4">Report ID</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((item) => (
                <tr
                  key={item.id}
                  className="transition-colors border-b hover:bg-black/[0.02] dark:hover:bg-white/[0.02]"
                  style={{ borderColor: 'var(--line)', color: 'var(--txt)' }}
                >
                  <td className="py-3 px-4 font-semibold" style={{ color: 'var(--ink)' }}>
                    {item.title}
                  </td>
                  <td className="py-3 px-4 font-mono tabular-nums text-[11px]" style={{ color: 'var(--mut)' }}>
                    {item.timestamp}
                  </td>
                  <td className="py-3 px-4 font-mono tabular-nums" style={{ color: 'var(--txt)' }}>
                    {item.claimsCount}
                  </td>
                  <td className="py-3 px-4 font-mono tabular-nums font-bold" style={{ color: 'var(--ink)' }}>
                    {(item.score * 100).toFixed(1)}%
                  </td>
                  <td className="py-3 px-4">
                    <span
                      className="px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider border"
                      style={
                        item.status === 'Reliable'
                          ? {
                              background: 'rgba(31, 157, 85, 0.1)',
                              color: 'var(--ok)',
                              borderColor: 'rgba(31, 157, 85, 0.25)',
                            }
                          : {
                              background: 'rgba(30, 123, 94, 0.1)',
                              color: 'var(--or)',
                              borderColor: 'rgba(30, 123, 94, 0.25)',
                            }
                      }
                    >
                      {item.status === 'Reliable' ? 'Looks good' : item.status === 'Borderline' ? 'Needs a look' : 'Has problems'}
                    </span>
                  </td>
                  <td className="py-3 px-4 font-mono tabular-nums text-[11px]" style={{ color: 'var(--mut)' }}>
                    {item.traceId}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {filtered.length === 0 && (
            <p className="text-sm p-6 text-center" style={{ color: 'var(--mut)' }}>
              No reports yet. Check a document and it will appear here.
            </p>
          )}
        </div>
      </div>
    </div>
  );
};

