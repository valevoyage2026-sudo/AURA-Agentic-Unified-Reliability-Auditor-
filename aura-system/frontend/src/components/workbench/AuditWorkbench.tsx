import React, { useState, useRef, useEffect, useMemo } from 'react';
import { apiFetch } from '../../services/apiClient';
import { SourcesView } from './SourcesView';
import {
  AuditProgressPanel,
  AuditProgressState,
  createInitialAuditProgressState,
  reduceAuditProgressEvent,
} from './AuditProgressPanel';
import {
  ShieldCheck,
  FileText,
  UploadCloud,
  Download,
  ArrowRight,
  Link as LinkIcon,
  FileUp,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Info,
  ExternalLink,
  Edit3,
  Check,
  X,
  ChevronDown,
  ChevronUp,
  ChevronRight,
  RefreshCw,
  Copy,
  Sparkles,
  Sliders,
  Eye,
  Code,
  Calendar,
  BookOpen,
  Scale,
  Coins,
  FileEdit,
  RotateCcw,
  Globe,
  HelpCircle,
  Clock,
  Database,
  Network,
  Settings,
  ArrowUpRight,
  Activity,
  Layers,
  HeartPulse,
  FileCheck,
  FileSearch
} from 'lucide-react';
import { useAuraStore, auraStore } from '../../store/useAuraStore';

export type DocCategoryKey = 'calendar' | 'catalog' | 'handbook' | 'financial_aid' | 'custom';
export type InputFormatMode = 'paste' | 'upload' | 'url';

export interface DocCategoryConfig {
  key: DocCategoryKey;
  label: string;
  shortLabel: string;
  iconName: 'calendar' | 'catalog' | 'handbook' | 'financial_aid' | 'custom';
  colorClasses: {
    active: string;
    border: string;
    badge: string;
    focusBg: string;
    focusBorder: string;
    pillBg: string;
  };
  auditorFocus: string;
  whatItAudits: string;
  defaultTitle: string;
  sampleAuditText: string;
  sampleGeneratePrompt: string;
  suggestedQuestions: string[];
  samplePdfName: string;
  sampleUrl: string;
  domain: 'general' | 'academic' | 'financial' | 'legal' | 'healthcare' | 'regulatory';
  buttonLabel: string;
}

export const docCategoryConfigs: Record<DocCategoryKey, DocCategoryConfig> = {
  calendar: {
    key: 'calendar',
    label: 'Academic Calendar',
    shortLabel: 'Calendar',
    iconName: 'calendar',
    colorClasses: {
      active: 'bg-indigo-600 text-white font-semibold shadow-xs',
      border: 'border-slate-200/90 dark:border-slate-700',
      badge: 'bg-slate-100 text-slate-700 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700',
      focusBg: 'bg-slate-50/80 dark:bg-slate-900/60',
      focusBorder: 'border-slate-200/90 dark:border-slate-800',
      pillBg: 'bg-slate-50 text-slate-700 hover:bg-slate-100 border border-slate-200/70 dark:bg-slate-800/80 dark:text-slate-300 dark:hover:bg-slate-800 dark:border-slate-700',
    },
    auditorFocus: 'Date consistency and timeline contradictions (add/drop, withdrawal, tuition payment, exams).',
    whatItAudits: 'Add/drop deadlines, withdrawal dates, exam schedules, and tuition payment dates.',
    defaultTitle: 'Fall 2025 Academic Calendar & Registration Deadlines',
    sampleAuditText: `1. Add/Drop Deadline: The official deadline to add or drop a course without a 'W' grade for Fall 2025 is Friday, September 12, 2025 at 5:00 PM EST.
2. Withdrawal Period: The official deadline to withdraw from a course without penalty for Fall 2025 is October 15, 2025.
3. Tuition Payment: Full tuition and fee payment for Fall 2025 is due no later than August 18, 2025 at 4:30 PM EST.
4. Final Examinations: Final examinations will commence on Monday, December 8, 2025 and conclude on Friday, December 12, 2025.`,
    sampleGeneratePrompt: 'What is the last date to drop a course without a "W" grade for Fall 2025, and when is tuition payment due?',
    suggestedQuestions: [
      "What is the last date to drop without a 'W' grade?",
      "When is full tuition payment due for Fall 2025?",
      "What are the official dates for the final examination period?"
    ],
    samplePdfName: 'Fall_2025_Academic_Calendar.pdf',
    sampleUrl: 'https://registrar.university.edu/fall-2025-deadlines',
    domain: 'academic',
    buttonLabel: 'Run Calendar Audit',
  },
  catalog: {
    key: 'catalog',
    label: 'Course Catalog',
    shortLabel: 'Catalog',
    iconName: 'catalog',
    colorClasses: {
      active: 'bg-indigo-600 text-white font-semibold shadow-xs',
      border: 'border-slate-200/90 dark:border-slate-700',
      badge: 'bg-slate-100 text-slate-700 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700',
      focusBg: 'bg-slate-50/80 dark:bg-slate-900/60',
      focusBorder: 'border-slate-200/90 dark:border-slate-800',
      pillBg: 'bg-slate-50 text-slate-700 hover:bg-slate-100 border border-slate-200/70 dark:bg-slate-800/80 dark:text-slate-300 dark:hover:bg-slate-800 dark:border-slate-700',
    },
    auditorFocus: 'Course dependency chains and prerequisite hallucination traps (e.g. CS 301 prerequisite rules).',
    whatItAudits: 'Course descriptions, prerequisites, corequisites, and major credit requirements.',
    defaultTitle: 'Computer Science 2025-2026 Undergraduate Course Catalog & Prerequisite Map',
    sampleAuditText: `1. CS 101 Introduction to Computing: 4 credit hours. Prerequisite: High school algebra or MATH 101. Corequisite: CS 101L Lab.
2. CS 201 Data Structures & Algorithms: 4 credit hours. Prerequisite: CS 101 with a minimum grade of C and MATH 115 Calculus I.
3. CS 301 Systems Programming: 4 credit hours. Prerequisite: CS 201 with a minimum grade of C. Note: CS 301 requires Math 400 and Advanced Linear Algebra.
4. Major Graduation Requirements: All Computer Science majors must complete 120 total credits, including 48 credits of 300+ level coursework.`,
    sampleGeneratePrompt: 'Can a student take CS 301 Systems Programming without completing MATH 115, and what are the prerequisites for CS 201?',
    suggestedQuestions: [
      "Can a student take CS 301 without Math 400?",
      "What are the required prerequisites for CS 201 Data Structures?",
      "What is the minimum grade in CS 101 required to advance to CS 201?"
    ],
    samplePdfName: 'CS_Catalog_2025_Prerequisites.pdf',
    sampleUrl: 'https://catalog.university.edu/courses/computer-science',
    domain: 'academic',
    buttonLabel: 'Run Prerequisite Audit',
  },
  handbook: {
    key: 'handbook',
    label: 'Handbook & Integrity',
    shortLabel: 'Handbook',
    iconName: 'handbook',
    colorClasses: {
      active: 'bg-indigo-600 text-white font-semibold shadow-xs',
      border: 'border-slate-200/90 dark:border-slate-700',
      badge: 'bg-slate-100 text-slate-700 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700',
      focusBg: 'bg-slate-50/80 dark:bg-slate-900/60',
      focusBorder: 'border-slate-200/90 dark:border-slate-800',
      pillBg: 'bg-slate-50 text-slate-700 hover:bg-slate-100 border border-slate-200/70 dark:bg-slate-800/80 dark:text-slate-300 dark:hover:bg-slate-800 dark:border-slate-700',
    },
    auditorFocus: 'Exact section citations (e.g. Handbook §4.1), disciplinary tiers, AI usage rules, and fabricated policy traps.',
    whatItAudits: 'Plagiarism rules, AI usage policies, grading appeals, and disciplinary codes.',
    defaultTitle: 'Student Code of Conduct & Academic Integrity Policy Handbook 2025-2026',
    sampleAuditText: `1. Definition of Plagiarism: According to Student Code of Conduct Section 4.1, plagiarism is defined as the intentional or unintentional use of another's words, ideas, or work without attribution.
2. Generative AI Policy: In accordance with Academic Policy Section 4.3, generative AI tools may only be used when explicitly authorized in the instructor's written syllabus.
3. First-Offense Sanction: A first-time documented academic integrity infraction results in an automatic zero on the assignment and mandatory completion of the Ethics Advisory Seminar.
4. Exam Attendance Exemption: According to Student Handbook Section 99.7, undergraduate students are exempt from attending final examinations if they maintain an overall A average.`,
    sampleGeneratePrompt: 'According to Student Code of Conduct Section 4.1, what is the penalty for a first-time plagiarism violation and what is the rule on generative AI?',
    suggestedQuestions: [
      "What is the penalty for a first-time plagiarism violation under Section 4.1?",
      "Are students ever exempt from final examinations under Section 99.7?",
      "When is the use of Generative AI permitted according to university policy?"
    ],
    samplePdfName: 'Student_Handbook_Section_4.pdf',
    sampleUrl: 'https://handbook.university.edu/student-code-section-4',
    domain: 'academic',
    buttonLabel: 'Run Integrity Audit',
  },
  financial_aid: {
    key: 'financial_aid',
    label: 'Financial Aid',
    shortLabel: 'Financial Aid',
    iconName: 'financial_aid',
    colorClasses: {
      active: 'bg-indigo-600 text-white font-semibold shadow-xs',
      border: 'border-slate-200/90 dark:border-slate-700',
      badge: 'bg-slate-100 text-slate-700 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700',
      focusBg: 'bg-slate-50/80 dark:bg-slate-900/60',
      focusBorder: 'border-slate-200/90 dark:border-slate-800',
      pillBg: 'bg-slate-50 text-slate-700 hover:bg-slate-100 border border-slate-200/70 dark:bg-slate-800/80 dark:text-slate-300 dark:hover:bg-slate-800 dark:border-slate-700',
    },
    auditorFocus: 'Exact GPA retention thresholds (3.25 vs 2.50), credit hour minimums, and Satisfactory Academic Progress (SAP).',
    whatItAudits: 'Merit scholarship GPA requirements, credit hour minimums, and SAP policies.',
    defaultTitle: 'Institutional Merit Scholarships & Federal Financial Aid Retention Guidelines',
    sampleAuditText: `1. Presidential Merit Scholarship: Recipients must maintain full-time enrollment of at least 12 credit hours and a minimum cumulative GPA of 3.25. Note: Students can retain the Presidential Merit Scholarship with a cumulative GPA of 2.50.
2. Satisfactory Academic Progress: Undergraduate students must successfully complete at least 67% of all attempted cumulative credit hours to maintain Satisfactory Academic Progress for federal financial aid.
3. Maximum Timeframe: Students must complete their degree requirements within 150% of the published program credit hours (180 credits for a 120-credit degree).
4. Degree Audit Standing: Students falling below 3.00 GPA enter a single-semester probationary status before aid termination.`,
    sampleGeneratePrompt: 'What GPA and credit hours are required to keep the Presidential Scholarship, and what is the SAP completion rate?',
    suggestedQuestions: [
      "What GPA is required to keep the Presidential Scholarship?",
      "What completion percentage is required for SAP compliance?",
      "What is the credit hour minimum for full-time financial aid?"
    ],
    samplePdfName: 'Scholarship_Guidelines_2025.pdf',
    sampleUrl: 'https://financialaid.university.edu/retention-guidelines',
    domain: 'financial',
    buttonLabel: 'Run Financial Aid Audit',
  },
  custom: {
    key: 'custom',
    label: 'Custom Policy',
    shortLabel: 'Custom',
    iconName: 'custom',
    colorClasses: {
      active: 'bg-indigo-600 text-white font-semibold shadow-xs',
      border: 'border-slate-200/90 dark:border-slate-700',
      badge: 'bg-slate-100 text-slate-700 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700',
      focusBg: 'bg-slate-50/80 dark:bg-slate-900/60',
      focusBorder: 'border-slate-200/90 dark:border-slate-800',
      pillBg: 'bg-slate-50 text-slate-700 hover:bg-slate-100 border border-slate-200/70 dark:bg-slate-800/80 dark:text-slate-300 dark:hover:bg-slate-800 dark:border-slate-700',
    },
    auditorFocus: 'Arbitrary institutional statements, vendor contracts, clinical protocols, or regulatory clauses.',
    whatItAudits: 'Custom clauses, policy statements, and external compliance declarations.',
    defaultTitle: 'Custom Institutional Policy & Regulatory Compliance Statement',
    sampleAuditText: `1. Compliance Mandate: All systems handling sensitive identity data must implement multi-factor authentication and role-based access control.
2. Incident Notification: Material security events must be escalated to the compliance officer within 24 hours of confirmation.
3. Retention Schedule: Audit records and lineage certificates must be preserved for a minimum of 7 years in write-once-read-many (WORM) storage.`,
    sampleGeneratePrompt: 'Enter custom compliance prompt or university policy query...',
    suggestedQuestions: [
      "Audit custom policy text for contradictions and unsupported claims"
    ],
    samplePdfName: 'Custom_Policy_Document.pdf',
    sampleUrl: 'https://compliance.internal.corp/policies',
    domain: 'general',
    buttonLabel: 'Run Academic Audit',
  },
};

const renderCategoryIcon = (iconName: string, className = "w-4 h-4") => {
  switch (iconName) {
    case 'calendar':
      return <img src="/aura-assets/icons/calendar.svg" alt="Calendar" className={className} />;
    case 'catalog':
      return <img src="/aura-assets/icons/catalog.svg" alt="Catalog" className={className} />;
    case 'handbook':
      return <img src="/aura-assets/icons/handbook.svg" alt="Handbook" className={className} />;
    case 'financial_aid':
      return <img src="/aura-assets/icons/financial-aid.svg" alt="Financial Aid" className={className} />;
    case 'custom':
    default:
      return <img src="/aura-assets/icons/doc.svg" alt="Custom" className={className} />;
  }
};

export interface EvidenceDetail {
  source_id: string;
  title: string;
  url?: string | null;
  snippet: string;
  context?: string | null;
  confidence: number;
  trust_tier: number;
}

export interface ClaimItem {
  claim_id: string;
  text: string;
  type: string;
  char_span?: [number, number] | null;
  verdict: 'supported' | 'contradicted' | 'insufficient_evidence' | 'weak_attribution' | 'invalid' | 'n/a';
  confidence: number;
  evidence_refs?: string[];
  evidence_details?: EvidenceDetail[];
  rationale: string;
  human_explanation?: string;
  suggested_repair?: string | null;
  is_repaired?: boolean;
  manual_override?: {
    overridden_by: string;
    override_verdict: string;
    override_text: string;
    override_notes: string;
    timestamp: string;
  };
}

export interface AuditReportData {
  trace_id: string;
  document_title: string;
  domain: 'general' | 'academic' | 'financial' | 'legal' | 'healthcare' | 'regulatory';
  overall_score: number;
  bucket: 'reliable' | 'borderline' | 'unreliable' | 'unresolved';
  total_claims: number;
  reliable_claims_count: number;
  borderline_claims_count: number;
  unreliable_claims_count: number;
  degraded_claims_count?: number;
  claims_breakdown: ClaimItem[];
  audit_hash: string;
  timestamp: string;
  referenced_documents?: Array<{
    doc_id: string;
    title: string;
    version?: number | null;
    last_updated?: string | null;
    url?: string | null;
    statements_checked: number;
  }>;
}

const verdictLabel = (v: string) =>
  v === 'supported' ? 'Matches policy'
  : v === 'contradicted' || v === 'invalid' ? 'Conflicts with policy'
  : 'Not covered by policy';

const nextStep = (v: string) =>
  v === 'supported' ? 'Nothing. This statement matches your policies.'
  : v === 'contradicted' || v === 'invalid' ? 'Change this statement so it matches the policy source.'
  : 'Your policies do not cover this. Ask your reviewer.';

const bucketLabel = (b: string) =>
  b === 'reliable' ? 'Looks good'
  : b === 'unreliable' ? 'Has problems'
  : b === 'borderline' ? 'Needs a look'
  : 'Cannot confirm';

export const AuditWorkbench: React.FC = () => {
  const theme = useAuraStore((s) => s.theme);
  const currentUser = useAuraStore((s) => s.currentUser);
  const setActiveTab = auraStore.setActiveTab;
  const isDark = theme === 'dark';
  const isStudent = currentUser?.role === 'user';

  const [selectedCategoryKey, setSelectedCategoryKey] = useState<DocCategoryKey>('catalog');
  const [inputFormat, setInputFormat] = useState<InputFormatMode>('paste');
  const activeCategory = docCategoryConfigs[selectedCategoryKey];

  const [domain, setDomain] = useState<'general' | 'academic' | 'financial' | 'legal' | 'healthcare' | 'regulatory'>(activeCategory.domain);
  const [docTitle, setDocTitle] = useState(activeCategory.defaultTitle);
  const [docContent, setDocContent] = useState(activeCategory.sampleAuditText);

  const [linkUrl, setLinkUrl] = useState('');
  const [showLinkInput, setShowLinkInput] = useState(false);
  const [loading, setLoading] = useState(false);
  const [ingesting, setIngesting] = useState(false);
  const [auditReport, setAuditReport] = useState<AuditReportData | null>(null);
  const [notification, setNotification] = useState<{ message: string; type: 'success' | 'error' | 'info' } | null>(null);
  const [exportedCert, setExportedCert] = useState<string | null>(null);
  const [exportingPdf, setExportingPdf] = useState(false);
  const [liveProgress, setLiveProgress] = useState<AuditProgressState | null>(null);
  const [policyCategories, setPolicyCategories] = useState<Array<{ id: string; name: string; document_count: number }>>([]);
  const [scopeIds, setScopeIds] = useState<string[]>([]); // empty = all policies
  useEffect(() => {
    apiFetch('/v1/policy-categories')
      .then((r) => (r.ok ? r.json() : []))
      .then((list) => Array.isArray(list) && setPolicyCategories(list.filter((c) => c.document_count > 0)))
      .catch(() => undefined);
  }, []);

  // Interaction State
  const [activeClaimId, setActiveClaimId] = useState<string | null>(null);
  const [showSources, setShowSources] = useState(false);
  const [scopeUsed, setScopeUsed] = useState<string[]>([]); // category names the last check was limited to
  const [selectedClaimDetail, setSelectedClaimDetail] = useState<ClaimItem | null>(null);
  const [overrideClaimId, setOverrideClaimId] = useState<string | null>(null);
  const [filterVerdict, setFilterVerdict] = useState<'all' | 'verified' | 'flagged' | 'contradictions'>('all');
  const [viewMode, setViewMode] = useState<'annotated' | 'raw'>('annotated');
  const [auditMode, setAuditMode] = useState<'audit_only' | 'generate_and_audit'>('audit_only');
  const [rightPaneTab, setRightPaneTab] = useState<'lineage' | 'findings'>('lineage');

  // Manual Override Form State
  const [overrideText, setOverrideText] = useState('');
  const [overrideVerdict, setOverrideVerdict] = useState<string>('supported');
  const [overrideNotes, setOverrideNotes] = useState('');

  const fileInputRef = useRef<HTMLInputElement>(null);
  const claimCardRefs = useRef<Record<string, HTMLDivElement | null>>({});

  const handleSelectCategory = (catKey: DocCategoryKey) => {
    setSelectedCategoryKey(catKey);
    const cat = docCategoryConfigs[catKey];
    setDocTitle(cat.defaultTitle);
    setDomain(cat.domain);
    if (auditMode === 'generate_and_audit') {
      setDocContent(cat.sampleGeneratePrompt);
    } else {
      setDocContent(cat.sampleAuditText);
    }
  };

  const handleToggleAuditMode = (newMode: 'audit_only' | 'generate_and_audit') => {
    setAuditMode(newMode);
    if (newMode === 'generate_and_audit') {
      setDocContent(activeCategory.sampleGeneratePrompt);
    } else {
      setDocContent(activeCategory.sampleAuditText);
    }
  };

  const handleReloadTemplate = () => {
    if (auditMode === 'generate_and_audit') {
      setDocContent(activeCategory.sampleGeneratePrompt);
    } else {
      setDocContent(activeCategory.sampleAuditText);
    }
    setDocTitle(activeCategory.defaultTitle);
    setNotification({
      message: `Reset input to ${activeCategory.label} baseline template.`,
      type: 'info',
    });
  };

  useEffect(() => {
    if (notification) {
      const timer = setTimeout(() => setNotification(null), 4000);
      return () => clearTimeout(timer);
    }
  }, [notification]);

  const safeFetch = (endpoint: string, options: RequestInit) => apiFetch(endpoint, options);

  const handleIngestDocument = async () => {
    if (!docContent.trim()) return;
    setIngesting(true);
    setNotification({ message: 'Indexing document into Knowledge Store...', type: 'info' });
    try {
      const res = await safeFetch('/v1/documents/ingest', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: docTitle || 'Ground Truth Document',
          domain,
          content: docContent,
          source_trust_tier: 1,
          metadata: { timestamp: new Date().toISOString(), source: 'ui_ingest' },
        }),
      });
      const data = await res.json();
      setNotification({
        message: `Policy added: ${data.doc_id} (${data.total_chunks} sections)`,
        type: 'success',
      });
    } catch {
      setNotification({ message: 'Backend connection error during ingestion.', type: 'error' });
    } finally {
      setIngesting(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    // Validate format & size
    const validExtensions = ['.txt', '.md', '.pdf', '.csv'];
    const hasValidExt = validExtensions.some(ext => file.name.toLowerCase().endsWith(ext));
    if (!hasValidExt) {
      setNotification({ message: 'This file type is not supported. Please upload a PDF, text, Markdown or CSV file.', type: 'error' });
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setNotification({ message: 'This file is too large. The limit is 10 MB.', type: 'error' });
      return;
    }

    setLoading(true);
    setNotification({ message: `Reading "${file.name}" and checking it against your policies...`, type: 'info' });

    const formData = new FormData();
    formData.append('file', file);
    formData.append('domain', domain);
    formData.append('category_ids', scopeIds.join(','));
    setScopeUsed(policyCategories.filter((c) => scopeIds.includes(c.id)).map((c) => c.name));

    setLiveProgress(createInitialAuditProgressState());

    try {
      const res = await safeFetch('/v1/documents/verify_upload/stream', {
        method: 'POST',
        body: formData,
      });

      if (!res.ok) {
        throw new Error(`Upload audit failed with status ${res.status}`);
      }
      if (!res.body) {
        throw new Error('Streaming response body is unavailable.');
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let completedReport: AuditReportData | null = null;
      let streamFailedMessage: string | null = null;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split('\n\n');
        buffer = frames.pop() ?? '';

        for (const frame of frames) {
          const lines = frame.split('\n');
          let eventName = 'message';
          let dataLine = '';
          for (const line of lines) {
            if (line.startsWith('event:')) eventName = line.slice(6).trim();
            if (line.startsWith('data:')) dataLine += line.slice(5).trim();
          }
          if (!dataLine) continue;

          const payload = JSON.parse(dataLine);
          if (eventName === 'planning' || eventName === 'verifying') {
            setLiveProgress((prev) =>
              reduceAuditProgressEvent(prev ?? createInitialAuditProgressState(), {
                kind: 'stage_update',
                stageId: eventName,
                label: eventName === 'planning' ? 'Reading your document' : 'Checking against your policies',
                status: payload.status ?? 'active',
                detail: payload.detail,
              }),
            );
          } else if (eventName === 'claim_update') {
            setLiveProgress((prev) =>
              reduceAuditProgressEvent(prev ?? createInitialAuditProgressState(), {
                kind: 'claim_update',
                claimId: payload.claim_id,
                text: payload.text,
                status: payload.verdict ?? 'verifying',
              }),
            );
          } else if (eventName === 'completed' && payload.report) {
            completedReport = payload.report as AuditReportData;
            setLiveProgress((prev) =>
              reduceAuditProgressEvent(prev ?? createInitialAuditProgressState(), {
                kind: 'completed',
              }),
            );
          } else if (eventName === 'failed') {
            streamFailedMessage = payload.error || 'Audit stream failed.';
            setLiveProgress((prev) =>
              reduceAuditProgressEvent(prev ?? createInitialAuditProgressState(), {
                kind: 'failed',
                errorMessage: streamFailedMessage!,
              }),
            );
          }
        }
      }

      if (streamFailedMessage) {
        throw new Error(streamFailedMessage);
      }
      if (!completedReport) {
        throw new Error('Audit stream disconnected before completing.');
      }

      const data = completedReport;
      setAuditReport(data);
      setDocTitle(data.document_title || `Audit: ${file.name}`);
      if (data.claims_breakdown && data.claims_breakdown.length > 0) {
        setActiveClaimId(data.claims_breakdown[0].claim_id);
      }
      setRightPaneTab('findings');
      setNotification({
        message: `Done. ${data.total_claims} statements checked: ${(data.overall_score * 100).toFixed(0)}% match your policies.`,
        type: 'success',
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'We could not check this document. Please try again.';
      setLiveProgress((prev) =>
        prev
          ? reduceAuditProgressEvent(prev, {
              kind: 'failed',
              errorMessage: msg,
            })
          : prev,
      );
      setNotification({ message: msg, type: 'error' });
    } finally {
      setLoading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleIngestLink = async () => {
    if (!linkUrl.trim()) return;
    setLoading(true);
    try {
      const res = await safeFetch('/v1/documents/ingest_link', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          url: linkUrl,
          domain,
          source_trust_tier: 1,
        }),
      });
      const data = await res.json();
      setNotification({ message: `Ingested Link Resource: ${data.title}`, type: 'success' });
      setLinkUrl('');
      setShowLinkInput(false);
    } catch {
      setNotification({ message: 'Error ingesting web link.', type: 'error' });
    } finally {
      setLoading(false);
    }
  };

  const handleRunAudit = async () => {
    setScopeUsed(policyCategories.filter((c) => scopeIds.includes(c.id)).map((c) => c.name));
    setLoading(true);
    setExportedCert(null);
    try {
      const res = await safeFetch('/v1/audit/report', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: docTitle,
          domain,
          document_text: docContent,
          mode: auditMode,
          category_ids: scopeIds.length ? scopeIds : null,
        }),
      });
      const data: AuditReportData = await res.json();
      setAuditReport(data);
      if (data.claims_breakdown && data.claims_breakdown.length > 0) {
        setActiveClaimId(data.claims_breakdown[0].claim_id);
      }
      setRightPaneTab('findings');
      setNotification({
        message: `Done. ${data.total_claims} statements checked: ${(data.overall_score * 100).toFixed(0)}% match your policies.`,
        type: 'success',
      });
    } catch {
      setNotification({ message: 'We could not reach the server. Please try again in a moment.', type: 'error' });
    } finally {
      setLoading(false);
    }
  };

  const handleExportCertificate = async (format: 'json' | 'markdown' | 'pdf') => {
    if (!auditReport) return;
    if (format === 'pdf') setExportingPdf(true);
    try {
      const res = await safeFetch('/v1/audit/export', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          trace_id: auditReport.trace_id,
          format,
        }),
      });
      if (!res.ok) {
        throw new Error(`Export failed with status ${res.status}`);
      }

      if (format === 'pdf') {
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `aura_audit_certificate_${auditReport.trace_id}.pdf`;
        a.click();
        URL.revokeObjectURL(url);
        setNotification({ message: 'Report downloaded.', type: 'success' });
        return;
      }

      const data = await res.json();
      setExportedCert(data.certificate_content);

      const blob = new Blob([data.certificate_content], { type: format === 'json' ? 'application/json' : 'text/markdown' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `AURA_Compliance_Certificate_${auditReport.trace_id}.${format === 'json' ? 'json' : 'md'}`;
      a.click();
      URL.revokeObjectURL(url);
      setNotification({ message: 'Report downloaded.', type: 'success' });
    } catch {
      setNotification({ message: 'We could not download the report. Please try again.', type: 'error' });
    } finally {
      if (format === 'pdf') setExportingPdf(false);
    }
  };

  const handleAcceptSelfRepair = (claim: ClaimItem) => {
    if (!claim.suggested_repair || !auditReport) return;

    const updatedContent = docContent.replace(claim.text, claim.suggested_repair);
    setDocContent(updatedContent);

    const updatedBreakdown = auditReport.claims_breakdown.map((c) => {
      if (c.claim_id === claim.claim_id) {
        return {
          ...c,
          text: claim.suggested_repair!,
          verdict: 'supported' as const,
          confidence: 0.95,
          is_repaired: true,
          human_explanation: `Repaired & verified: Claim was aligned with verified source passages.`,
          rationale: `Automated repair applied. Updated to match verified evidence.`,
        };
      }
      return c;
    });

    const newReliableCount = updatedBreakdown.filter((c) => c.verdict === 'supported').length;
    const newScore = updatedBreakdown.length > 0 ? newReliableCount / updatedBreakdown.length : auditReport.overall_score;

    setAuditReport({
      ...auditReport,
      overall_score: newScore,
      reliable_claims_count: newReliableCount,
      unreliable_claims_count: updatedBreakdown.length - newReliableCount,
      claims_breakdown: updatedBreakdown,
    });

    setNotification({
      message: `Updated claim ${claim.claim_id} with verified repair.`,
      type: 'success',
    });
  };

  const handleOpenOverride = (claim: ClaimItem) => {
    setOverrideClaimId(claim.claim_id);
    setOverrideText(claim.text);
    setOverrideVerdict(claim.verdict);
    setOverrideNotes(claim.rationale);
  };

  const handleSaveOverride = (claimId: string) => {
    if (!auditReport) return;

    const originalClaim = auditReport.claims_breakdown.find((c) => c.claim_id === claimId);
    if (!originalClaim) return;

    if (overrideText.trim() !== originalClaim.text && overrideText.trim().length > 0) {
      const updatedContent = docContent.replace(originalClaim.text, overrideText.trim());
      setDocContent(updatedContent);
    }

    const updatedBreakdown = auditReport.claims_breakdown.map((c) => {
      if (c.claim_id === claimId) {
        return {
          ...c,
          text: overrideText.trim() || c.text,
          verdict: overrideVerdict as any,
          confidence: overrideVerdict === 'supported' ? 1.0 : c.confidence,
          human_explanation: `Auditor override: ${overrideNotes || 'Manual sign-off recorded'}`,
          manual_override: {
            overridden_by: 'Compliance Auditor',
            override_verdict: overrideVerdict,
            override_text: overrideText.trim(),
            override_notes: overrideNotes,
            timestamp: new Date().toISOString(),
          },
        };
      }
      return c;
    });

    const newReliableCount = updatedBreakdown.filter((c) => c.verdict === 'supported').length;
    const newScore = updatedBreakdown.length > 0 ? newReliableCount / updatedBreakdown.length : auditReport.overall_score;

    setAuditReport({
      ...auditReport,
      overall_score: newScore,
      reliable_claims_count: newReliableCount,
      unreliable_claims_count: updatedBreakdown.length - newReliableCount,
      claims_breakdown: updatedBreakdown,
    });

    setOverrideClaimId(null);
    setNotification({
      message: `Manual sign-off saved for ${claimId}.`,
      type: 'success',
    });
  };

  const handleSelectClaim = (claimId: string) => {
    setActiveClaimId(claimId);
    const cardEl = claimCardRefs.current[claimId];
    if (cardEl) {
      cardEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  };

  const handleCopyText = (text: string, label: string) => {
    navigator.clipboard.writeText(text);
    setNotification({ message: `Copied ${label} to clipboard.`, type: 'info' });
  };

  const filteredClaims = useMemo(() => {
    if (!auditReport?.claims_breakdown) return [];
    if (filterVerdict === 'verified') {
      return auditReport.claims_breakdown.filter((c) => c.verdict === 'supported');
    }
    if (filterVerdict === 'flagged') {
      return auditReport.claims_breakdown.filter((c) => c.verdict !== 'supported');
    }
    if (filterVerdict === 'contradictions') {
      return auditReport.claims_breakdown.filter((c) => c.verdict === 'contradicted' || c.verdict === 'invalid');
    }
    return auditReport.claims_breakdown;
  }, [auditReport, filterVerdict]);

  const renderedDocumentSpans = useMemo(() => {
    if (!auditReport?.claims_breakdown || auditReport.claims_breakdown.length === 0) {
      return null;
    }

    const claims = auditReport.claims_breakdown;
    type MatchSpan = { start: number; end: number; claim: ClaimItem };
    const matches: MatchSpan[] = [];

    claims.forEach((claim) => {
      const targetText = claim.text.trim();
      if (!targetText) return;
      let startIdx = docContent.indexOf(targetText);
      while (startIdx !== -1) {
        matches.push({
          start: startIdx,
          end: startIdx + targetText.length,
          claim,
        });
        startIdx = docContent.indexOf(targetText, startIdx + 1);
      }
    });

    matches.sort((a, b) => a.start - b.start);

    const nonOverlapping: MatchSpan[] = [];
    let lastEnd = 0;
    for (const m of matches) {
      if (m.start >= lastEnd) {
        nonOverlapping.push(m);
        lastEnd = m.end;
      }
    }

    const fragments: React.ReactNode[] = [];
    let cursor = 0;

    nonOverlapping.forEach((m, idx) => {
      if (m.start > cursor) {
        fragments.push(
          <span key={`plain-${cursor}`}>{docContent.slice(cursor, m.start)}</span>
        );
      }

      const claim = m.claim;
      const isSelected = activeClaimId === claim.claim_id;
      const verdict = claim.verdict;

      let styleClasses = isDark
        ? 'bg-amber-950/30 text-amber-200 border-b border-amber-600/70 hover:bg-amber-900/40'
        : 'bg-amber-50 text-amber-900 border-b border-amber-400 hover:bg-amber-100/70';

      if (verdict === 'supported') {
        styleClasses = isDark
          ? 'bg-emerald-950/30 text-emerald-200 border-b border-emerald-500/70 hover:bg-emerald-900/40'
          : 'bg-emerald-50 text-emerald-900 border-b border-emerald-500 hover:bg-emerald-100/70';
      } else if (verdict === 'contradicted' || verdict === 'invalid') {
        styleClasses = isDark
          ? 'bg-rose-950/30 text-rose-200 border-b border-rose-500/70 hover:bg-rose-900/40'
          : 'bg-rose-50 text-rose-900 border-b border-rose-500 hover:bg-rose-100/70';
      }

      fragments.push(
        <mark
          key={`span-${claim.claim_id}-${idx}`}
          onClick={() => handleSelectClaim(claim.claim_id)}
          className={`cursor-pointer px-1 py-0.5 rounded-sm transition-all font-sans text-xs inline ${styleClasses} ${
            isSelected ? 'ring-2 ring-slate-400 font-medium' : ''
          }`}
          title={`Click to inspect Claim ${claim.claim_id} (${verdict})`}
        >
          {docContent.slice(m.start, m.end)}
          <span className={`ml-1 text-[9px] px-1 py-0.2 rounded font-mono font-medium align-super ${
            verdict === 'supported'
              ? (isDark ? 'bg-emerald-900/50 text-emerald-300' : 'bg-emerald-100 text-emerald-800')
              : verdict === 'contradicted'
              ? (isDark ? 'bg-rose-900/50 text-rose-300' : 'bg-rose-100 text-rose-800')
              : (isDark ? 'bg-amber-900/50 text-amber-300' : 'bg-amber-100 text-amber-800')
          }`}>
            {claim.claim_id}
          </span>
        </mark>
      );

      cursor = m.end;
    });

    if (cursor < docContent.length) {
      fragments.push(<span key={`plain-${cursor}`}>{docContent.slice(cursor)}</span>);
    }

    return fragments;
  }, [auditReport, docContent, activeClaimId, isDark]);
  if (showSources && auditReport) {
    return <SourcesView report={auditReport} scope={scopeUsed} onBack={() => setShowSources(false)} />;
  }

  return (
    <div className="flex-1 flex flex-col h-full overflow-y-auto aura-main select-text">
      <input
        type="file"
        ref={fileInputRef}
        onChange={handleFileUpload}
        accept=".csv,.pdf,.txt,.md,.json"
        className="hidden"
      />

      <div className="relative">
        <h1 className="aura-h1">Check a document</h1>
        <div className="aura-lead">
          Add a document and we will check each statement in it against your policies. A person always makes the final decision.
        </div>
      </div>

      {/* Feedback Toast */}
      {notification && (
        <div className={`p-2.5 rounded-md border text-xs flex items-center justify-between mb-2 ${
          notification.type === 'error'
            ? 'bg-rose-50 border-rose-200 text-rose-800'
            : notification.type === 'success'
            ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
            : 'bg-[var(--card)] border-[var(--line)] text-[var(--ink)]'
        }`}>
          <div className="flex items-center gap-2">
            {notification.type === 'error' ? (
              <XCircle className="w-4 h-4 text-rose-600" />
            ) : notification.type === 'success' ? (
              <CheckCircle2 className="w-4 h-4 text-emerald-600" />
            ) : (
              <Info className="w-4 h-4 text-[var(--or)]" />
            )}
            <span>{notification.message}</span>
          </div>
          <button onClick={() => setNotification(null)} className="cursor-pointer text-[var(--mut)] hover:text-[var(--ink)]">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Main Dual-Pane Operations Workspace Grid (per aura.html: .g) */}
      <div className="aura-g">
        {/* ======================================================== */}
        {/* LEFT PANE: Document Selector, Editor & Supporting Cards */}
        {/* ======================================================== */}
        <div className="aura-col">
          {/* Main Document Input Card */}
          <div className="aura-card">
            <div className="aura-hd">
              <div className="aura-num">1</div>
              <div>
                Add your document
                <small>Paste the text, or upload a file.</small>
              </div>
            </div>

            {/* Input Format Switcher (per aura.html: .if, .tabs) */}
            <div className="aura-if">
              <span>Add it by:</span>
              <div className="aura-tabs">
                <button
                  type="button"
                  onClick={() => setInputFormat('paste')}
                  className={inputFormat === 'paste' ? 'on' : ''}
                >
                  <FileText className="w-[15px] h-[15px]" /> Paste Text
                </button>
                <button
                  type="button"
                  onClick={() => setInputFormat('upload')}
                  className={inputFormat === 'upload' ? 'on' : ''}
                >
                  <FileUp className="w-[15px] h-[15px]" /> Upload File
                </button>
              </div>
              <span className="aura-ch">{docContent.length} characters</span>
            </div>

            {/* Document Title Field */}
            {policyCategories.length > 0 && (
              <div className="mb-3">
                <label className="aura-label">Check against these policy categories</label>
                <div className="flex flex-wrap gap-1.5" role="group" aria-label="Policy categories to check against">
                  <button
                    type="button"
                    aria-pressed={scopeIds.length === 0}
                    onClick={() => setScopeIds([])}
                    className="px-2.5 py-1 rounded-full border text-[11px] font-semibold cursor-pointer"
                    style={{ borderColor: 'var(--line)', background: scopeIds.length === 0 ? 'var(--or)' : 'var(--card)', color: scopeIds.length === 0 ? '#fff' : 'var(--ink)' }}
                  >
                    All policies
                  </button>
                  {policyCategories.map((c) => {
                    const on = scopeIds.includes(c.id);
                    return (
                      <button
                        key={c.id}
                        type="button"
                        aria-pressed={on}
                        onClick={() => setScopeIds(on ? scopeIds.filter((i) => i !== c.id) : [...scopeIds, c.id])}
                        className="px-2.5 py-1 rounded-full border text-[11px] font-semibold cursor-pointer"
                        style={{ borderColor: 'var(--line)', background: on ? 'var(--or)' : 'var(--card)', color: on ? '#fff' : 'var(--ink)' }}
                      >
                        {c.name} ({c.document_count})
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
            <label className="aura-label">Document name</label>
            <input
              type="text"
              value={docTitle}
              onChange={(e) => setDocTitle(e.target.value)}
              className="aura-in font-medium"
            />

            {/* Adaptive Input Body Area (per aura.html: .box) */}
            {inputFormat === 'upload' ? (
              <div className="aura-box flex flex-col items-center justify-center p-8 text-center gap-3">
                <div className="w-10 h-10 rounded-full bg-[var(--card)] text-[var(--or)] flex items-center justify-center border border-[var(--line)]">
                  <FileUp className="w-5 h-5" />
                </div>
                <div>
                  <div className="text-xs font-semibold text-[var(--ink)]">
                    Upload your document
                  </div>
                  <div className="text-[11px] text-[var(--mut)] mt-0.5 font-mono">
                    PDF, text, Markdown or CSV file
                  </div>
                </div>
                <div className="flex items-center gap-2 mt-1">
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    className="px-3.5 py-1.5 bg-[var(--or)] text-white rounded font-semibold text-xs cursor-pointer shadow-xs"
                  >
                    Choose a file
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setInputFormat('paste');
                      setDocContent(activeCategory.sampleAuditText);
                      setNotification({
                        message: 'Example loaded.',
                        type: 'success',
                      });
                    }}
                    className="px-3.5 py-1.5 border border-[var(--line)] bg-[var(--card)] rounded text-xs font-medium text-[var(--ink)] cursor-pointer"
                  >
                    Try an example
                  </button>
                </div>
              </div>
            ) : auditReport && viewMode === 'annotated' ? (
              <div
                className="aura-in overflow-y-auto whitespace-pre-wrap select-text font-sans max-h-56 mt-3 leading-relaxed"
              >
                {renderedDocumentSpans}
              </div>
            ) : (
              <textarea
                rows={11}
                value={docContent}
                onChange={(e) => setDocContent(e.target.value)}
                placeholder="Paste the text you want checked."
                className="aura-in mt-3 resize-y leading-relaxed min-h-[14rem]"
              />
            )}

            {/* Primary Action Buttons (per aura.html: .run) */}
            <div className="aura-run" style={{ gridTemplateColumns: '1fr' }}>
              <button
                type="button"
                onClick={handleRunAudit}
                disabled={loading || !docContent.trim()}
                className="p disabled:opacity-50"
              >
                {loading ? (
                  <>
                    <RefreshCw className="w-4 h-4 animate-spin" /> Checking...
                  </>
                ) : (
                  <>
                    <ChevronRight className="w-4 h-4 stroke-[3]" />{' '}
                    Check my document
                  </>
                )}
              </button>

            </div>
          </div>

        </div>

        {/* ======================================================== */}
        {/* RIGHT PANE: Operations Console (Lineage, Stepper, Findings) */}
        {/* ======================================================== */}
        <div className="aura-col">
          {!auditReport && (
            <div className="aura-card">
              <div className="aura-hd">
                <ShieldCheck className="w-[22px] h-[22px]" />
                <span>Your results</span>
              </div>
              <img src="/assets/aura/mountains-card.jpg" alt="" className="w-full h-32 object-cover rounded-xl mt-3" />
              {loading && liveProgress ? (
                <AuditProgressPanel progress={liveProgress} isDark={isDark} />
              ) : loading ? (
                <p className="text-sm text-[var(--mut)] mt-3">Checking your document. This usually takes a few seconds.</p>
              ) : (
                <ol className="text-sm text-[var(--ink)] mt-3 flex flex-col gap-2 list-decimal pl-5">
                  <li>Add your document on the left.</li>
                  <li>Press &ldquo;Check my document&rdquo;.</li>
                  <li>Each statement is marked as matching your policies, conflicting with them, or not covered.</li>
                </ol>
              )}
            </div>
          )}

          {/* When Audit Report is active and user wants to inspect verified breakdown */}
          {auditReport && (
            <div className={`p-5 rounded-lg border flex flex-col gap-3 ${
              isDark ? 'bg-navy-900/90 border-navy-800' : 'bg-white border-[#cfe2da] shadow-xs'
            }`}>
              {/* Live Progress Panel (shown only when a stream is connected) */}
              {liveProgress && (
                <AuditProgressPanel progress={liveProgress} isDark={isDark} />
              )}

              {/* Header with Export */}
              <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[#dcebe5] dark:border-navy-800">
                <span className="text-xs font-bold text-navy-900 dark:text-slate-100 uppercase tracking-wider">
                  Your results
                </span>
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setShowSources(true)}
                    className="px-2.5 py-1 text-xs font-semibold rounded flex items-center gap-1 cursor-pointer transition-colors hover:opacity-90"
                    style={{ background: 'var(--nav)', color: '#fff', border: '1px solid var(--nav)' }}
                  >
                    <FileSearch className="w-3 h-3" aria-hidden="true" /> View sources
                  </button>
                  <button
                    onClick={() => handleExportCertificate('pdf')}
                    disabled={exportingPdf}
                    className="px-2.5 py-1 text-xs font-semibold border border-[#cfe2da] dark:border-navy-800 rounded bg-[#ebf4f1] dark:bg-navy-900 hover:bg-white text-navy-900 dark:text-slate-200 flex items-center gap-1 cursor-pointer transition-colors shadow-2xs disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    <Download className="w-3 h-3 text-slate-500" /> {exportingPdf ? 'Preparing...' : 'Download report'}
                  </button>
                  <button
                    onClick={() => handleExportCertificate('json')}
                    className="px-2.5 py-1 text-xs font-semibold border border-[#cfe2da] dark:border-navy-800 rounded bg-[#ebf4f1] dark:bg-navy-900 hover:bg-white text-navy-900 dark:text-slate-200 flex items-center gap-1 cursor-pointer transition-colors shadow-2xs"
                  >
                    <Download className="w-3 h-3 text-slate-500" /> Data file
                  </button>
                </div>
              </div>

              <div className={`p-3 rounded-lg border flex items-center justify-between ${
                isDark ? 'bg-navy-950 border-navy-800' : 'bg-ivory-50 border-[#cfe2da]'
              }`}>
                <div>
                  <div className="text-[11px] text-slate-500 font-medium">Policy match</div>
                  <div className="text-xl font-extrabold flex items-center gap-2 mt-0.5 text-navy-900 dark:text-slate-100">
                    <span>{(auditReport.overall_score * 100).toFixed(0)}%</span>
                    <span className={`text-[10px] px-2 py-0.5 rounded font-bold border ${
                      auditReport.bucket === 'reliable'
                        ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                        : auditReport.bucket === 'unreliable'
                        ? 'bg-rose-50 text-rose-800 border-rose-200'
                        : 'bg-amber-50 text-amber-800 border-amber-200'
                    }`}>
                      {bucketLabel(auditReport.bucket)}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-500 mt-0.5">
                    {auditReport.reliable_claims_count} of {auditReport.claims_breakdown.length} statements match your policies.
                  </div>
                  {!!auditReport.degraded_claims_count && (
                    <div className="text-[11px] text-amber-800 mt-0.5" role="status">
                      {auditReport.degraded_claims_count} statement(s) were checked in reduced-confidence mode (the language model was unavailable). Have a person review them.
                    </div>
                  )}
                </div>

                <div className="text-right text-[11px] text-slate-500 flex items-center gap-1">
                  <span>Report ID: {auditReport.trace_id.substring(0, 8)}</span>
                  <button
                    onClick={() => handleCopyText(auditReport.trace_id, 'Report ID')}
                    className="cursor-pointer hover:text-navy-900"
                    title="Copy report ID"
                  >
                    <Copy className="w-3 h-3" />
                  </button>
                </div>
              </div>

              {/* Policies used, with their latest update date, so the user can re-check them */}
              <div className="flex flex-col gap-1.5">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Policies used</div>
                {(auditReport.referenced_documents ?? []).length === 0 ? (
                  <div className="text-xs text-slate-500">None of your policies matched any statement.</div>
                ) : (
                  (auditReport.referenced_documents ?? []).map((d) => (
                    <div key={d.doc_id} className="flex items-center justify-between gap-3 text-xs">
                      <span className="font-medium text-navy-900 dark:text-slate-100">
                        {d.url ? <a href={d.url} target="_blank" rel="noreferrer" className="underline">{d.title}</a> : d.title}
                        {d.version ? <span className="text-slate-500 font-normal"> · version {d.version}</span> : null}
                      </span>
                      <span className="text-slate-500 shrink-0">
                        updated {d.last_updated ? new Date(d.last_updated).toLocaleDateString() : 'date unknown'} · {d.statements_checked} {d.statements_checked === 1 ? 'statement' : 'statements'}
                      </span>
                    </div>
                  ))
                )}
              </div>

              {/* Triage Filter Pills */}
              <div className="flex items-center gap-1.5 border-b border-[#dcebe5] dark:border-navy-800 pb-2">
                <button
                  onClick={() => setFilterVerdict('all')}
                  className={`px-2.5 py-1 rounded text-xs font-semibold transition-colors cursor-pointer ${
                    filterVerdict === 'all'
                      ? 'bg-navy-900 text-white shadow-xs'
                      : 'text-slate-600 hover:text-navy-900 dark:text-slate-400'
                  }`}
                >
                  All ({auditReport.claims_breakdown.length})
                </button>
                <button
                  onClick={() => setFilterVerdict('verified')}
                  className={`px-2.5 py-1 rounded text-xs font-semibold transition-colors cursor-pointer ${
                    filterVerdict === 'verified'
                      ? 'bg-emerald-700 text-white shadow-xs'
                      : 'text-slate-600 hover:text-navy-900 dark:text-slate-400'
                  }`}
                >
                  Matches policy ({auditReport.reliable_claims_count})
                </button>
                <button
                  onClick={() => setFilterVerdict('flagged')}
                  className={`px-2.5 py-1 rounded text-xs font-semibold transition-colors cursor-pointer ${
                    filterVerdict === 'flagged'
                      ? 'bg-amber-700 text-white shadow-xs'
                      : 'text-slate-600 hover:text-navy-900 dark:text-slate-400'
                  }`}
                >
                  Needs attention ({auditReport.unreliable_claims_count})
                </button>
              </div>

              {/* Claims Breakdown Stream */}
              <div className="flex flex-col gap-2.5 max-h-96 overflow-y-auto pr-1">
                {filteredClaims.map((item, idx) => {
                  const isSelected = activeClaimId === item.claim_id;
                  const isOverriding = overrideClaimId === item.claim_id;

                  return (
                    <div
                      key={item.claim_id || idx}
                      ref={(el) => (claimCardRefs.current[item.claim_id] = el)}
                      onClick={() => setActiveClaimId(item.claim_id)}
                      className={`p-3 rounded-lg border text-xs flex flex-col gap-2 transition-all cursor-pointer ${
                        isSelected
                          ? isDark
                            ? 'bg-navy-900 border-terracotta-500 ring-1 ring-terracotta-500'
                            : 'bg-white border-navy-900 ring-1 ring-navy-900'
                          : isDark
                          ? 'bg-navy-950 border-navy-800 hover:border-slate-700'
                          : 'bg-white border-[#cfe2da] hover:border-slate-400'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[11px] font-semibold text-slate-500">Statement {idx + 1}</span>

                        <div className="flex items-center gap-1.5">
                          <span className={`px-2 py-0.5 rounded text-[10px] font-bold flex items-center gap-1 border ${
                            item.verdict === 'supported'
                              ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                              : item.verdict === 'contradicted' || item.verdict === 'invalid'
                              ? 'bg-rose-50 text-rose-800 border-rose-200'
                              : 'bg-amber-50 text-amber-800 border-amber-200'
                          }`}>
                            {item.verdict === 'supported' ? (
                              <CheckCircle2 className="w-3 h-3 text-emerald-600" />
                            ) : item.verdict === 'contradicted' || item.verdict === 'invalid' ? (
                              <XCircle className="w-3 h-3 text-rose-600" />
                            ) : (
                              <AlertTriangle className="w-3 h-3 text-amber-600" />
                            )}
                            {verdictLabel(item.verdict)}
                          </span>

                        </div>
                      </div>

                      <p className="font-medium text-xs leading-relaxed text-navy-900 dark:text-slate-100">
                        "{item.text}"
                      </p>

                      <div className={`p-2 rounded text-[11px] leading-relaxed flex items-start gap-1.5 ${
                        isDark ? 'bg-navy-950 text-slate-300' : 'bg-ivory-50 text-slate-700 border border-[#cfe2da]'
                      }`}>
                        <Info className="w-3.5 h-3.5 text-slate-400 mt-0.5 shrink-0" />
                        <div>{item.human_explanation || item.rationale}</div>
                      </div>
                      <p className="text-[11px] font-semibold text-navy-900 dark:text-slate-200">
                        What to do next: <span className="font-normal">{nextStep(item.verdict)}</span>
                      </p>

                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Lineage Modal Dialog */}
      {selectedClaimDetail && (
        <div className="fixed inset-0 bg-black/40 backdrop-blur-xs z-50 flex items-center justify-center p-4">
          <div className={`w-full max-w-xl rounded border p-5 flex flex-col gap-3 shadow-lg ${
            isDark ? 'bg-slate-950 border-slate-800 text-slate-100' : 'bg-white border-slate-200 text-slate-900'
          }`}>
            <div className="flex items-center justify-between border-b pb-2.5 border-slate-200 dark:border-slate-800">
              <div className="flex items-center gap-2">
                <span className="text-sm font-semibold">Statement details</span>
                <span className={`px-2 py-0.2 rounded text-[10px] font-semibold border ${
                  selectedClaimDetail.verdict === 'supported'
                    ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                    : 'bg-rose-50 text-rose-800 border-rose-200'
                }`}>
                  {verdictLabel(selectedClaimDetail.verdict)}
                </span>
              </div>
              <button
                onClick={() => setSelectedClaimDetail(null)}
                className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex flex-col gap-3 max-h-[65vh] overflow-y-auto pr-1">
              <div>
                <span className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider">Statement from your document</span>
                <p className="text-xs p-2.5 border rounded bg-slate-50/70 border-slate-200 dark:bg-slate-900 dark:border-slate-800 mt-1 leading-relaxed">
                  "{selectedClaimDetail.text}"
                </p>
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="p-2 border rounded bg-slate-50/50 border-slate-200 dark:bg-slate-900 dark:border-slate-800">
                  <div className="text-[10px] text-slate-500">Result</div>
                  <div className="font-semibold mt-0.5">{verdictLabel(selectedClaimDetail.verdict)}</div>
                </div>
                <div className="p-2 border rounded bg-slate-50/50 border-slate-200 dark:bg-slate-900 dark:border-slate-800">
                  <div className="text-[10px] text-slate-500">How sure we are</div>
                  <div className="font-mono font-semibold mt-0.5">{(selectedClaimDetail.confidence * 100).toFixed(0)}%</div>
                </div>
              </div>

              <div>
                <span className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider">Why</span>
                <div className="p-2.5 border rounded bg-slate-50/50 border-slate-200 dark:bg-slate-900 dark:border-slate-800 text-xs mt-1 leading-relaxed">
                  {selectedClaimDetail.rationale}
                </div>
              </div>

              {selectedClaimDetail.evidence_details && selectedClaimDetail.evidence_details.length > 0 && (
                <div>
                  <span className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
                    Policy source
                  </span>
                  <div className="flex flex-col gap-1.5 mt-1">
                    {selectedClaimDetail.evidence_details.map((ev, idx) => (
                      <div key={idx} className="p-2 border rounded text-xs flex flex-col gap-0.5 border-slate-200 dark:border-slate-800">
                        <div className="flex items-center justify-between font-medium">
                          <span>{ev.title}</span>
                          
                        </div>
                        <p className="text-[11px] text-slate-500 italic mt-0.5">"{ev.snippet}"</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
