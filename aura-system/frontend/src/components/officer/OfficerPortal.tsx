import React, { useState, useRef } from 'react';
import { ReviewQueue } from './ReviewQueue';
import { apiFetch } from '../../services/apiClient';
import { useAuraStore, auraStore } from '../../store/useAuraStore';
import { AgentConfigurationPanel } from '../config/AgentConfigurationPanel';
import {
  Plus,
  Database,
  UploadCloud,
  Globe,
  FileText,
  ShieldCheck,
  CheckCircle2,
  AlertTriangle,
  Clock,
  Download,
  Trash2,
  RefreshCw,
  Search,
  Sliders,
  Activity,
  Layers,
  ArrowUpRight,
  FileCheck,
  Key, ClipboardCheck } from 'lucide-react';

interface IndexedDocument {
  id: string;
  title: string;
  type: 'PDF' | 'Markdown' | 'Catalog' | 'Web URL';
  chunks: number;
  trustTier: number;
  indexedAt: string;
  status: 'indexed' | 'processing' | 'pending';
  hash: string;
  categoryId: string;
  supersededBy: string;
}

interface PolicyCategory {
  id: string;
  name: string;
  document_count: number;
}

const NEW_CATEGORY = '__new__';

export const OfficerPortal: React.FC = () => {
  const theme = useAuraStore((s) => s.theme);
  const currentUser = useAuraStore((s) => s.currentUser);
  const [activeSubTab, setActiveSubTab] = useState<'vault' | 'reviews' | 'telemetry' | 'config'>('vault');

  // Vault state
  const [documents, setDocuments] = useState<IndexedDocument[]>([]);
  const [uploading, setUploading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [linkUrl, setLinkUrl] = useState('');
  const [linkTitle, setLinkTitle] = useState('');
  const [notification, setNotification] = useState<{ message: string; type: 'success' | 'error' } | null>(null);
  const [searchFilter, setSearchFilter] = useState('');
  const [categories, setCategories] = useState<PolicyCategory[]>([]);
  const [categoryView, setCategoryView] = useState<string>('all'); // 'all' | 'none' | category id
  const [uploadCategory, setUploadCategory] = useState<string>(''); // '' = no category
  const [newCategory, setNewCategory] = useState('');
  const [uploadNewName, setUploadNewName] = useState(''); // used when uploadCategory === NEW_CATEGORY
  const [metrics, setMetrics] = useState<{
    total_audits: number;
    overall_reliability_rate: number;
    contradictions_intercepted: number;
    ground_truth_documents_active: number;
  }>({
    total_audits: 0,
    overall_reliability_rate: 0,
    contradictions_intercepted: 0,
    ground_truth_documents_active: 0,
  });
  const [auditReports, setAuditReports] = useState<Array<{
    trace_id: string;
    document_title: string;
    domain: string;
    timestamp: string;
    overall_score: number;
    reliability_bucket: string;
  }>>([]);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const showNotification = (message: string, type: 'success' | 'error' = 'success') => {
    setNotification({ message, type });
    setTimeout(() => setNotification(null), 4000);
  };

  const fetchDocuments = async () => {
    try {
      const response = await apiFetch('/v1/documents/ground_truth/list');
      if (response.ok) {
        const data = await response.json();
        if (Array.isArray(data.documents)) {
          setDocuments(
            data.documents.map((d: any) => ({
              id: d.doc_id,
              title: d.title,
              type: d.title.endsWith('.pdf') ? 'PDF' : d.title.endsWith('.md') ? 'Markdown' : 'Catalog',
              chunks: d.total_chunks,
              trustTier: d.source_trust_tier || 1,
              indexedAt: d.created_at ? d.created_at.replace('T', ' ').slice(0, 16) : 'Active',
              status: d.status === 'INDEXED' ? 'indexed' : 'pending',
              hash: d.doc_id.length > 20 ? d.doc_id : `sha256:${d.doc_id}`,
              categoryId: (d.metadata && d.metadata.category_id) || '',
              supersededBy: (d.metadata && d.metadata.superseded_by) || '',
            }))
          );
        }
      }
    } catch {
      // Offline: keep whatever is shown
    }
  };

  const fetchCategories = async () => {
    try {
      const response = await apiFetch('/v1/policy-categories');
      if (response.ok) setCategories(await response.json());
    } catch {
      // keep what is shown
    }
  };

  const categoryRequest = async (path: string, method: string, body?: object, okMessage?: string) => {
    try {
      const response = await apiFetch(path, {
        method,
        headers: body ? { 'Content-Type': 'application/json' } : undefined,
        body: body ? JSON.stringify(body) : undefined,
      });
      if (!response.ok) {
        const err = await response.json().catch(() => null);
        showNotification((err && err.detail) || 'Could not update categories.', 'error');
        return false;
      }
      if (okMessage) showNotification(okMessage);
      await Promise.all([fetchCategories(), fetchDocuments()]);
      return true;
    } catch {
      showNotification('Could not update categories.', 'error');
      return false;
    }
  };

  const handleCreateCategory = async () => {
    const name = newCategory.trim();
    if (!name) {
      showNotification('Type a name for the new category first.', 'error');
      return;
    }
    if (await categoryRequest('/v1/policy-categories', 'POST', { name }, `Created category "${name}".`)) setNewCategory('');
  };

  const handleRenameCategory = async (cat: PolicyCategory) => {
    const name = window.prompt('New category name', cat.name)?.trim();
    if (name && name !== cat.name) await categoryRequest(`/v1/policy-categories/${cat.id}`, 'PATCH', { name }, 'Category renamed.');
  };

  const handleDeleteCategory = async (cat: PolicyCategory) => {
    if (!window.confirm(`Delete the empty category "${cat.name}"?`)) return;
    if (await categoryRequest(`/v1/policy-categories/${cat.id}`, 'DELETE', undefined, 'Category deleted.')) setCategoryView('all');
  };

  const handleMoveDocument = async (docId: string, categoryId: string) => {
    await categoryRequest(`/v1/documents/ground_truth/${docId}/category`, 'PATCH', { category_id: categoryId || null });
  };

  const handleSupersede = async (docId: string, replacementId: string) => {
    await categoryRequest(`/v1/documents/ground_truth/${docId}/supersession`, 'PATCH', { superseded_by: replacementId || null },
      replacementId ? 'Policy marked as replaced. It will no longer be used as evidence.' : 'Policy is active again.');
  };

  const fetchTelemetry = async () => {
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
        if (rData.reports) setAuditReports(rData.reports);
      }
    } catch {
      // Keep defaults
    }
  };

  React.useEffect(() => {
    fetchDocuments();
    fetchCategories();
    fetchTelemetry();
  }, []);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    if (files.length === 0) return;

    // Resolve the target category first: an existing one, or a new one created from the typed name.
    let categoryId = uploadCategory;
    if (uploadCategory === NEW_CATEGORY) {
      const name = uploadNewName.trim();
      if (!name) {
        showNotification('Type a name for the new category, or choose an existing one.', 'error');
        if (fileInputRef.current) fileInputRef.current.value = '';
        return;
      }
      const existing = categories.find((c) => c.name.toLowerCase() === name.toLowerCase());
      if (existing) {
        categoryId = existing.id;
      } else {
        const res = await apiFetch('/v1/policy-categories', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name }),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => null);
          showNotification((err && err.detail) || 'Could not create the category.', 'error');
          if (fileInputRef.current) fileInputRef.current.value = '';
          return;
        }
        categoryId = (await res.json()).id;
      }
    }

    setUploading(true);
    try {
      // Files are sent together; the server waits a few seconds for all of them, then ingests them as one batch.
      const results = await Promise.all(files.map(async (file) => {
        const formData = new FormData();
        formData.append('file', file);
        formData.append('domain', 'academic');
        formData.append('source_trust_tier', '1');
        if (categoryId) formData.append('category_id', categoryId);
        try {
          const response = await apiFetch('/v1/documents/ground_truth/upload', { method: 'POST', body: formData });
          if (response.ok) return { name: file.name, error: null };
          const body = await response.json().catch(() => null);
          return { name: file.name, error: (body && body.detail) || 'Upload failed.' };
        } catch {
          return { name: file.name, error: 'Upload failed.' };
        }
      }));

      await Promise.all([fetchDocuments(), fetchCategories()]);
      if (uploadCategory === NEW_CATEGORY) {
        setUploadCategory(categoryId);
        setUploadNewName('');
      }
      const failed = results.filter((r) => r.error);
      const added = results.length - failed.length;
      if (failed.length === 0) {
        showNotification(added === 1 ? `Added policy "${results[0].name}".` : `Added ${added} policies.`);
      } else {
        const detail = failed.map((r) => `${r.name}: ${r.error}`).join(' ');
        showNotification(added > 0 ? `Added ${added}, but ${failed.length} failed. ${detail}` : detail, 'error');
      }
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleSyncStarterPolicies = async () => {
    setSyncing(true);
    try {
      const response = await apiFetch('/v1/documents/ground_truth/sync', {
        method: 'POST',
      });

      if (!response.ok) throw new Error('Sync failed');
      const data = await response.json();
      await fetchDocuments();
      showNotification(`Sample policies loaded: ${data.indexed_count} added, ${data.skipped_count} already there.`);
    } catch {
      showNotification('We could not load the sample policies. Please try again.', 'error');
    } finally {
      setSyncing(false);
    }
  };

  const handleDeleteDocument = async (docId: string, title: string) => {
    try {
      const response = await apiFetch(`/v1/documents/ground_truth/${docId}`, {
        method: 'DELETE',
      });

      if (!response.ok) throw new Error('Delete failed');
      setDocuments((prev) => prev.filter((d) => d.id !== docId));
      showNotification(`Removed policy "${title}".`);
    } catch {
      showNotification(`We could not remove "${title}". Please try again.`, 'error');
    }
  };

  const handleIngestLink = async () => {
    if (!linkUrl.trim()) return;
    setUploading(true);
    try {
      const response = await apiFetch('/v1/documents/ingest_link', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          url: linkUrl,
          title: linkTitle || linkUrl,
          domain: 'academic',
          source_trust_tier: 1,
        }),
      });

      const data = response.ok ? await response.json() : null;
      const chunks = data?.total_chunks || 8;

      await fetchDocuments();
      setLinkUrl('');
      setLinkTitle('');
      showNotification(`Policy added from the web page.`);
    } catch {
      showNotification(`We could not read that web page. Check the link and try again.`, 'error');
    } finally {
      setUploading(false);
    }
  };

  const filteredDocs = documents.filter((d) =>
    (categoryView === 'all' || (categoryView === 'none' ? !d.categoryId : d.categoryId === categoryView)) &&
    (d.title.toLowerCase().includes(searchFilter.toLowerCase()) || d.type.toLowerCase().includes(searchFilter.toLowerCase()))
  );
  const uploadTarget = uploadCategory === NEW_CATEGORY
    ? uploadNewName.trim()
    : categories.find((c) => c.id === uploadCategory)?.name ?? '';
  const uncategorizedCount = documents.filter((d) => !d.categoryId).length;
  const selectedCategory = categories.find((c) => c.id === categoryView);

  return (
    <div className="flex-1 flex flex-col h-full overflow-y-auto" style={{ background: 'var(--bg)', color: 'var(--txt)' }}>
      {/* Page Heading Block (exact aura.html measurements: padding 22 24 30 22) */}
      <div className="relative border-b" style={{ padding: '22px 24px 20px 22px', borderColor: 'var(--line)' }}>
        <span className="aura-pill-tag">REVIEWER</span>

        <div className="flex items-center justify-between mt-2.5 pl-3.5">
          <div>
            <h1 className="aura-serif text-[44px] leading-tight" style={{ color: 'var(--ink)' }}>
              Policy Library
            </h1>
            <p className="text-[14px] mt-0.5" style={{ color: 'var(--txt)' }}>
              Manage the official policies that documents are checked against.{currentUser?.name ? ` Signed in as ${currentUser.name}.` : ''}
            </p>
          </div>

          <div className="text-[10.5px] font-mono tracking-[0.22em] uppercase hidden lg:block" style={{ color: 'var(--mut)' }}>
            OFFICIAL POLICIES
          </div>
        </div>

        {/* Sub-Navigation Tabs */}
        <div className="flex items-center gap-2 mt-5 ml-3.5 border-b" style={{ borderColor: 'var(--line)' }}>
          <button
            type="button"
            onClick={() => setActiveSubTab('vault')}
            className={`flex items-center gap-2 px-5 py-2.5 rounded-t-lg text-xs font-semibold transition-all cursor-pointer border ${
              activeSubTab === 'vault'
                ? 'shadow-xs'
                : 'hover:opacity-80'
            }`}
            style={{
              background: activeSubTab === 'vault' ? 'var(--nav)' : 'transparent',
              color: activeSubTab === 'vault' ? '#fff' : 'var(--ink)',
              borderColor: activeSubTab === 'vault' ? 'var(--nav)' : 'transparent',
            }}
          >
            <Database className="w-3.5 h-3.5" />
            <span>Policies ({documents.length})</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveSubTab('reviews')}
            className="flex items-center gap-2 px-5 py-2.5 rounded-t-lg text-xs font-semibold transition-all cursor-pointer border hover:opacity-80"
            style={{
              background: activeSubTab === 'reviews' ? 'var(--nav)' : 'transparent',
              color: activeSubTab === 'reviews' ? '#fff' : 'var(--ink)',
              borderColor: activeSubTab === 'reviews' ? 'var(--nav)' : 'transparent',
            }}
          >
            <ClipboardCheck className="w-3.5 h-3.5" />
            <span>Needs review</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveSubTab('telemetry')}
            className={`flex items-center gap-2 px-5 py-2.5 rounded-t-lg text-xs font-semibold transition-all cursor-pointer border ${
              activeSubTab === 'telemetry'
                ? 'shadow-xs'
                : 'hover:opacity-80'
            }`}
            style={{
              background: activeSubTab === 'telemetry' ? 'var(--nav)' : 'transparent',
              color: activeSubTab === 'telemetry' ? '#fff' : 'var(--ink)',
              borderColor: activeSubTab === 'telemetry' ? 'var(--nav)' : 'transparent',
            }}
          >
            <Activity className="w-3.5 h-3.5" />
            <span>Usage</span>
          </button>

        </div>
      </div>

      {/* Main Content Area */}
      <div className="p-6 flex flex-col gap-5">
        {notification && (
          <div
            className="p-3 rounded-md border text-xs flex items-center justify-between shadow-xs"
            style={{
              background: notification.type === 'success' ? '#e3f3e8' : '#fde8e8',
              borderColor: notification.type === 'success' ? 'var(--ok)' : 'var(--err)',
              color: notification.type === 'success' ? 'var(--ok)' : 'var(--err)',
            }}
          >
            <div className="flex items-center gap-2 font-medium">
              <CheckCircle2 className="w-4 h-4" />
              <span>{notification.message}</span>
            </div>
            <button onClick={() => setNotification(null)} className="cursor-pointer text-xs font-bold">×</button>
          </div>
        )}

        {/* TAB 1: KNOWLEDGE VAULT */}
        {activeSubTab === 'vault' && (
          <div className="flex flex-col gap-5">
            {/* Action Bar: Upload File + Ingest URL */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {/* Document File Uploader */}
              <div className="p-4 rounded-2xl border flex flex-col justify-between gap-3" style={{ background: 'var(--card)', borderColor: 'var(--line)' }}>
                <div>
                  <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--ink)' }}>
                    <UploadCloud className="w-4 h-4" style={{ color: 'var(--or)' }} />
                    <span>Add a policy file</span>
                  </div>
                  <p className="text-xs mt-1" style={{ color: 'var(--mut)' }}>
                    Upload an official policy (PDF, Markdown or text). It is split into sections so statements can be checked against it.
                  </p>
                </div>

                <div className="flex items-center gap-3 flex-wrap">
                  <select
                    value={uploadCategory}
                    onChange={(e) => setUploadCategory(e.target.value)}
                    aria-label="Category for the uploaded files (optional)"
                    className="px-2 py-2 rounded border text-xs"
                    style={{ background: 'var(--bg)', borderColor: 'var(--line)', color: 'var(--ink)' }}
                  >
                    <option value="">No category</option>
                    {categories.map((c) => (
                      <option key={c.id} value={c.id}>{c.name}</option>
                    ))}
                    <option value={NEW_CATEGORY}>+ New category...</option>
                  </select>
                  {uploadCategory === NEW_CATEGORY && (
                    <input
                      type="text"
                      value={uploadNewName}
                      onChange={(e) => setUploadNewName(e.target.value)}
                      maxLength={80}
                      placeholder="Category name"
                      aria-label="Name of the new category"
                      className="px-2 py-2 rounded border text-xs w-36 bg-transparent"
                      style={{ borderColor: 'var(--line)', color: 'var(--ink)' }}
                    />
                  )}
                  <input
                    type="file"
                    ref={fileInputRef}
                    onChange={handleFileUpload}
                    accept=".pdf,.md,.txt,.csv,.json"
                    multiple
                    className="hidden"
                  />
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={uploading}
                    className="px-4 py-2 rounded text-xs font-semibold text-white flex items-center gap-2 cursor-pointer transition-all disabled:opacity-50"
                    style={{ background: 'var(--or)', boxShadow: '0 4px 10px rgba(30, 123, 94, 0.25)' }}
                  >
                    <UploadCloud className="w-3.5 h-3.5" />
                    <span>{uploading ? 'Adding...' : uploadTarget ? `Upload to category "${uploadTarget}"` : 'Choose a file'}</span>
                  </button>
                  <span className="text-[11px] font-mono" style={{ color: 'var(--mut)' }}>
                    Up to 25 MB
                  </span>
                </div>
              </div>

              {/* Web Policy Ingester */}
              <div className="p-4 rounded-2xl border flex flex-col justify-between gap-3" style={{ background: 'var(--card)', borderColor: 'var(--line)' }}>
                <div>
                  <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--ink)' }}>
                    <Globe className="w-4 h-4" style={{ color: 'var(--link)' }} />
                    <span>Add a policy from a web page</span>
                  </div>
                  <p className="text-xs mt-1" style={{ color: 'var(--mut)' }}>
                    Reads the policy text from a web page and keeps track of the link.
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <input
                    type="url"
                    value={linkUrl}
                    onChange={(e) => setLinkUrl(e.target.value)}
                    placeholder="https://example.com/policies/refunds"
                    className="flex-1 p-2 rounded border text-xs outline-none font-mono"
                    style={{ background: 'var(--bg)', borderColor: 'var(--line)', color: 'var(--ink)' }}
                  />
                  <button
                    type="button"
                    onClick={handleIngestLink}
                    disabled={!linkUrl.trim() || uploading}
                    className="px-3.5 py-2 rounded text-xs font-semibold text-white flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                    style={{ background: 'var(--nav)' }}
                  >
                    <span>Add policy</span>
                  </button>
                </div>
              </div>
            </div>

            {/* Inventory Table Card */}
            <div className="p-5 rounded-2xl border flex flex-col gap-4" style={{ background: 'var(--card)', borderColor: 'var(--line)' }}>
              <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter policies by category">
                {[
                  { id: 'all', label: `All (${documents.length})` },
                  ...categories.map((c) => ({ id: c.id, label: `${c.name} (${c.document_count})` })),
                  { id: 'none', label: `No category (${uncategorizedCount})` },
                ].map((chip) => (
                  <button
                    key={chip.id}
                    type="button"
                    aria-pressed={categoryView === chip.id}
                    onClick={() => setCategoryView(chip.id)}
                    className="px-2.5 py-1 rounded-full border text-[11px] font-semibold cursor-pointer"
                    style={{ borderColor: 'var(--line)', background: categoryView === chip.id ? 'var(--or)' : 'var(--bg)', color: categoryView === chip.id ? '#fff' : 'var(--ink)' }}
                  >
                    {chip.label}
                  </button>
                ))}
                {selectedCategory && (
                  <>
                    <button type="button" onClick={() => handleRenameCategory(selectedCategory)} className="px-2 py-1 text-[11px] underline cursor-pointer" style={{ color: 'var(--link)' }}>
                      Rename
                    </button>
                    {selectedCategory.document_count === 0 && (
                      <button type="button" onClick={() => handleDeleteCategory(selectedCategory)} className="px-2 py-1 text-[11px] underline cursor-pointer" style={{ color: 'var(--bad)' }}>
                        Delete
                      </button>
                    )}
                  </>
                )}
                <form
                  className="flex items-center gap-2 ml-auto"
                  onSubmit={(e) => { e.preventDefault(); handleCreateCategory(); }}
                >
                  <input
                    type="text"
                    value={newCategory}
                    onChange={(e) => setNewCategory(e.target.value)}
                    maxLength={80}
                    placeholder="New category"
                    aria-label="New category name"
                    className="px-3 py-1.5 rounded border text-xs w-44 bg-transparent"
                    style={{ borderColor: 'var(--or)', color: 'var(--ink)' }}
                  />
                  <button
                    type="submit"
                    className="px-3 py-1.5 rounded text-xs font-semibold text-white flex items-center gap-1.5 cursor-pointer"
                    style={{ background: 'var(--or)', boxShadow: '0 4px 10px rgba(30, 123, 94, 0.25)' }}
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add category</span>
                  </button>
                </form>
              </div>
              <div className="flex items-center justify-between pb-2 border-b" style={{ borderColor: 'var(--line)' }}>
                <div className="flex items-center gap-2">
                  <Database className="w-4 h-4" style={{ color: 'var(--ink)' }} />
                  <span className="font-bold text-xs uppercase tracking-wider" style={{ color: 'var(--ink)' }}>
                    All policies ({filteredDocs.length})
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={handleSyncStarterPolicies}
                    disabled={syncing}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-semibold border transition-all cursor-pointer disabled:opacity-50"
                    style={{ background: 'var(--card)', borderColor: 'var(--line)', color: 'var(--ink)' }}
                    title="Load the sample policies that come with AURA"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${syncing ? 'animate-spin' : ''}`} style={{ color: 'var(--or)' }} />
                    <span>{syncing ? 'Loading...' : 'Load sample policies'}</span>
                  </button>

                  <div className="flex items-center gap-1.5 px-2.5 py-1 rounded border text-xs" style={{ background: 'var(--bg)', borderColor: 'var(--line)' }}>
                    <Search className="w-3.5 h-3.5" style={{ color: 'var(--mut)' }} />
                    <input
                      type="text"
                      value={searchFilter}
                      onChange={(e) => setSearchFilter(e.target.value)}
                      placeholder="Filter policies..."
                      className="bg-transparent border-none outline-none text-xs w-36"
                      style={{ color: 'var(--ink)' }}
                    />
                  </div>
                </div>
              </div>

              {documents.length === 0 && (
                <div className="rounded-xl border p-4 text-xs" style={{ background: 'var(--bg)', borderColor: 'var(--line)', color: 'var(--ink)' }}>
                  <div className="font-semibold mb-1">No policies yet. To get started:</div>
                  <ol className="list-decimal pl-5 space-y-0.5" style={{ color: 'var(--mut)' }}>
                    <li>Optional: add a category (for example "Fees" or "Exams") to keep policies organised.</li>
                    <li>Choose the category, then pick your policy files. You can select many at once.</li>
                    <li>Go to the audit screen and check a document against them.</li>
                  </ol>
                </div>
              )}
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs" style={{ borderCollapse: 'collapse' }}>
                  <thead>
                    <tr className="border-b" style={{ borderColor: 'var(--line)', color: 'var(--mut)' }}>
                      <th className="py-2.5 font-medium">Name</th>
                      <th className="py-2.5 font-medium">Category</th>
                      <th className="py-2.5 font-medium">File type</th>
                      <th className="py-2.5 font-medium">Sections</th>
                      <th className="py-2.5 font-medium">Source</th>
                      <th className="py-2.5 font-medium">Added on</th>
                      <th className="py-2.5 font-medium">Status</th>
                      <th className="py-2.5 font-medium text-right">Remove</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredDocs.map((doc) => (
                      <tr key={doc.id} className="border-b transition-colors hover:bg-[var(--bg)]" style={{ borderColor: 'var(--line)' }}>
                        <td className="py-3 font-semibold" style={{ color: 'var(--ink)' }}>
                          <div className="flex items-center gap-2">
                            <FileText className="w-4 h-4 shrink-0" style={{ color: 'var(--or)' }} />
                            <span>{doc.title}</span>
                          </div>
                        </td>
                        <td className="py-3">
                          <select
                            value={doc.categoryId}
                            onChange={(e) => handleMoveDocument(doc.id, e.target.value)}
                            aria-label={`Category of ${doc.title}`}
                            className="px-1.5 py-1 rounded border text-[11px] max-w-[9rem]"
                            style={{ background: 'var(--bg)', borderColor: 'var(--line)', color: 'var(--ink)' }}
                          >
                            <option value="">None</option>
                            {categories.map((c) => (
                              <option key={c.id} value={c.id}>{c.name}</option>
                            ))}
                          </select>
                        </td>
                        <td className="py-3">
                          <span className="aura-badge">
                            {doc.type}
                          </span>
                        </td>
                        <td className="py-3 font-mono font-semibold" style={{ color: 'var(--ink)' }}>
                          {doc.chunks} {doc.chunks === 1 ? 'section' : 'sections'}
                        </td>
                        <td className="py-3">
                          <span className="aura-badge">
                            {doc.trustTier === 1 ? 'Official policy' : 'Other'}
                          </span>
                        </td>
                        <td className="py-3 font-mono text-[11px]" style={{ color: 'var(--mut)' }}>
                          {doc.indexedAt}
                        </td>
                        <td className="py-3">
                          <select
                            value={doc.supersededBy}
                            onChange={(e) => handleSupersede(doc.id, e.target.value)}
                            aria-label={`Status of ${doc.title}`}
                            className="px-1.5 py-1 rounded border text-[11px] max-w-[11rem]"
                            style={{ background: 'var(--bg)', borderColor: 'var(--line)', color: doc.supersededBy ? 'var(--bad)' : 'var(--ink)' }}
                          >
                            <option value="">Active</option>
                            {documents.filter((o) => o.id !== doc.id).map((o) => (
                              <option key={o.id} value={o.id}>Replaced by {o.title}</option>
                            ))}
                          </select>
                        </td>
                        <td className="py-3 text-right">
                          <button
                            type="button"
                            onClick={() => handleDeleteDocument(doc.id, doc.title)}
                            className="p-1 rounded hover:bg-red-500/10 text-red-500 transition-colors cursor-pointer"
                            title="Remove this policy"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {/* TAB 2: CAMPUS AUDIT TELEMETRY */}
        {activeSubTab === 'reviews' && <ReviewQueue />}

        {activeSubTab === 'telemetry' && (
          <div className="flex flex-col gap-5">
            {/* Top Metric Cards */}
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <div className="p-4 rounded-2xl border flex flex-col justify-between shadow-xs" style={{ background: 'var(--card)', borderColor: 'var(--line)' }}>
                <span className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--mut)' }}>Documents checked</span>
                <div className="text-2xl font-bold mt-2" style={{ color: 'var(--ink)' }}>{metrics.total_audits}</div>
                <span className="text-[10px] font-medium mt-1" style={{ color: 'var(--ok)' }}>All time</span>
              </div>

              <div className="p-4 rounded-2xl border flex flex-col justify-between shadow-xs" style={{ background: 'var(--card)', borderColor: 'var(--line)' }}>
                <span className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--mut)' }}>Statements that match policy</span>
                <div className="text-2xl font-bold mt-2" style={{ color: 'var(--ok)' }}>{(metrics.overall_reliability_rate * 100).toFixed(1)}%</div>
                <span className="text-[10px] font-medium mt-1" style={{ color: 'var(--mut)' }}>Share of checked statements</span>
              </div>

              <div className="p-4 rounded-2xl border flex flex-col justify-between shadow-xs" style={{ background: 'var(--card)', borderColor: 'var(--line)' }}>
                <span className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--mut)' }}>Conflicts found</span>
                <div className="text-2xl font-bold mt-2" style={{ color: 'var(--or)' }}>{metrics.contradictions_intercepted}</div>
                <span className="text-[10px] font-medium mt-1" style={{ color: 'var(--or)' }}>Statements that conflict with a policy</span>
              </div>

              <div className="p-4 rounded-2xl border flex flex-col justify-between shadow-xs" style={{ background: 'var(--card)', borderColor: 'var(--line)' }}>
                <span className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--mut)' }}>Policies in the library</span>
                <div className="text-2xl font-bold mt-2" style={{ color: 'var(--ink)' }}>{documents.length}</div>
                <span className="text-[10px] font-medium mt-1" style={{ color: 'var(--ok)' }}>Ready to use</span>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
