import React from 'react';
import { CheckCircle2, AlertCircle, Loader2, Clock } from 'lucide-react';

export type ProgressStageStatus = 'pending' | 'active' | 'completed' | 'failed';
export type ProgressClaimStatus =
  | 'pending'
  | 'verifying'
  | 'supported'
  | 'contradicted'
  | 'insufficient_evidence'
  | 'failed';

export interface AuditProgressStage {
  id: string;
  label: string;
  status: ProgressStageStatus;
  detail?: string;
}

export interface AuditProgressClaim {
  id: string;
  text: string;
  status: ProgressClaimStatus;
  detail?: string;
}

export interface AuditProgressState {
  status: 'idle' | 'running' | 'completed' | 'failed';
  currentStage?: string;
  stages: AuditProgressStage[];
  claims: AuditProgressClaim[];
  errorMessage?: string;
}

export type AuditProgressEvent =
  | {
      kind: 'stage_update';
      stageId: string;
      label: string;
      status: ProgressStageStatus;
      detail?: string;
    }
  | {
      kind: 'claim_update';
      claimId: string;
      text: string;
      status: ProgressClaimStatus;
      detail?: string;
    }
  | {
      kind: 'completed';
      detail?: string;
    }
  | {
      kind: 'failed';
      errorMessage: string;
    };

export function createInitialAuditProgressState(): AuditProgressState {
  return {
    status: 'running',
    stages: [],
    claims: [],
  };
}

export function reduceAuditProgressEvent(
  state: AuditProgressState,
  event: AuditProgressEvent,
): AuditProgressState {
  switch (event.kind) {
    case 'stage_update': {
      const existingIdx = state.stages.findIndex((s) => s.id === event.stageId);
      const nextStage: AuditProgressStage = {
        id: event.stageId,
        label: event.label,
        status: event.status,
        detail: event.detail,
      };
      const stages =
        existingIdx >= 0
          ? state.stages.map((s, idx) => (idx === existingIdx ? nextStage : s))
          : [...state.stages, nextStage];

      return {
        ...state,
        status: event.status === 'failed' ? 'failed' : state.status === 'idle' ? 'running' : state.status,
        currentStage: event.status === 'active' ? event.label : state.currentStage,
        stages,
      };
    }

    case 'claim_update': {
      const existingIdx = state.claims.findIndex((c) => c.id === event.claimId);
      const nextClaim: AuditProgressClaim = {
        id: event.claimId,
        text: event.text,
        status: event.status,
        detail: event.detail,
      };
      const claims =
        existingIdx >= 0
          ? state.claims.map((c, idx) => (idx === existingIdx ? nextClaim : c))
          : [...state.claims, nextClaim];

      return {
        ...state,
        claims,
      };
    }

    case 'completed':
      return {
        ...state,
        status: 'completed',
        stages: state.stages.map((s) =>
          s.status === 'active' ? { ...s, status: 'completed' } : s,
        ),
      };

    case 'failed':
      return {
        ...state,
        status: 'failed',
        errorMessage: event.errorMessage,
        stages: state.stages.map((s) =>
          s.status === 'active' ? { ...s, status: 'failed' } : s,
        ),
      };
  }
}

interface AuditProgressPanelProps {
  progress: AuditProgressState;
  isDark?: boolean;
}

export const AuditProgressPanel: React.FC<AuditProgressPanelProps> = ({
  progress,
  isDark = false,
}) => {
  return (
    <div
      data-testid="audit-progress-panel"
      className={`rounded-xl border p-4 space-y-3 ${
        isDark
          ? 'bg-navy-900/90 border-navy-800 text-slate-100'
          : 'bg-white border-[#E8E2D5] text-navy-900 shadow-xs'
      }`}
    >
      <div className="flex items-center justify-between">
        <span className="text-xs font-bold uppercase tracking-wider">
          Progress
        </span>
        <span
          data-testid="audit-progress-status"
          className={`text-[11px] font-semibold px-2 py-0.5 rounded-full ${
            progress.status === 'completed'
              ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400'
              : progress.status === 'failed'
              ? 'bg-rose-500/15 text-rose-600 dark:text-rose-400'
              : 'bg-amber-500/15 text-amber-600 dark:text-amber-400'
          }`}
        >
          {progress.status === 'completed' ? 'Done' : progress.status === 'failed' ? 'Problem' : 'Working'}
        </span>
      </div>

      {progress.status === 'failed' && progress.errorMessage && (
        <div
          data-testid="audit-progress-error"
          className="flex items-start gap-2 p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-600 dark:text-rose-400"
        >
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{progress.errorMessage}</span>
        </div>
      )}

      {progress.stages.length > 0 && (
        <div className="space-y-1.5" data-testid="audit-progress-stages">
          {progress.stages.map((stage) => (
            <div key={stage.id} className="flex items-center justify-between text-xs gap-2">
              <div className="flex items-center gap-2 min-w-0">
                {stage.status === 'completed' && (
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                )}
                {stage.status === 'active' && (
                  <Loader2 className="w-3.5 h-3.5 text-amber-500 animate-spin shrink-0" />
                )}
                {stage.status === 'failed' && (
                  <AlertCircle className="w-3.5 h-3.5 text-rose-500 shrink-0" />
                )}
                {stage.status === 'pending' && (
                  <Clock className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                )}
                <span className="font-medium truncate">{stage.label}</span>
              </div>
              {stage.detail && (
                <span className="text-[11px] text-slate-500 shrink-0">{stage.detail}</span>
              )}
            </div>
          ))}
        </div>
      )}

      {progress.claims.length > 0 && (
        <div className="pt-2 border-t border-[#F0EBE0] dark:border-navy-800 space-y-1.5" data-testid="audit-progress-claims">
          <div className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
            Statements ({progress.claims.length})
          </div>
          {progress.claims.map((claim) => (
            <div key={claim.id} className="flex items-center justify-between text-xs gap-2">
              <span className="truncate">{claim.text}</span>
              <span className="text-[11px] font-semibold uppercase shrink-0 text-slate-500">
                {claim.status}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

