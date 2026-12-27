import type { ApprovalPreview } from '../types';

export interface ApprovalPreviewCardProps {
  preview: ApprovalPreview;
  nowMs: number;
  busy?: boolean;
  onDecide: (approvalId: string, decision: 'approve' | 'deny', actionHash: string) => void;
}

export function formatRemainingSeconds(expiresAt: string, nowMs: number): number {
  const targetMs = Date.parse(expiresAt);
  if (Number.isNaN(targetMs)) return 0;
  return Math.max(0, Math.ceil((targetMs - nowMs) / 1000));
}

function tierBadgeClass(tier: number): string {
  if (tier >= 3) return 'err';
  if (tier === 2) return 'warn';
  if (tier === 1) return 'cyan';
  return 'ok';
}

export function ApprovalPreviewCard({
  preview,
  nowMs,
  busy = false,
  onDecide,
}: ApprovalPreviewCardProps) {
  const remaining = formatRemainingSeconds(preview.expires_at, nowMs);
  const expired = remaining <= 0;

  return (
    <article
      className="approval-card"
      data-approval-id={preview.approval_id}
      aria-label={`Approval required for ${preview.tool_name}`}
    >
      <div className="approval-head">
        <span className="approval-tool">{preview.tool_name}</span>
        <span className={`hud-pill ${tierBadgeClass(preview.risk_tier)}`}>
          Tier {preview.risk_tier}
        </span>
      </div>

      <p className="approval-summary">{preview.summary}</p>

      <div className="approval-grid">
        <div className="approval-row">
          <span className="metric-k">Target</span>
          <span className="approval-val mono">{preview.target || '—'}</span>
        </div>
        <div className="approval-row">
          <span className="metric-k">Expected Effect</span>
          <span className="approval-val">{preview.expected_effect || '—'}</span>
        </div>
        <div className="approval-row">
          <span className="metric-k">Reversibility</span>
          <span className="approval-val">{preview.reversibility || '—'}</span>
        </div>
        <div className="approval-row">
          <span className="metric-k">Consequences</span>
          <span className="approval-val">{preview.potential_consequences || '—'}</span>
        </div>
        <div className="approval-row">
          <span className="metric-k">Surface</span>
          <span className="approval-val mono">
            {preview.requires_main_window ? 'Main Window Only' : 'Main or HUD'}
          </span>
        </div>
        <div className="approval-row">
          <span className="metric-k">Action Hash</span>
          <span className="approval-val mono">{preview.action_hash.slice(0, 16)}…</span>
        </div>
        <div className="approval-row">
          <span className="metric-k">Expires In</span>
          <span className={`approval-val mono ${expired ? 'err' : remaining <= 20 ? 'warn' : 'cyan'}`}>
            {expired ? 'EXPIRED' : `${remaining}s`}
          </span>
        </div>
      </div>

      <div className="approval-params-wrap">
        <span className="metric-k">Parameters</span>
        <pre className="approval-params">{JSON.stringify(preview.parameters, null, 2)}</pre>
      </div>

      <div className="approval-actions">
        <button
          type="button"
          className="approval-btn approve"
          disabled={busy || expired}
          onClick={() => onDecide(preview.approval_id, 'approve', preview.action_hash)}
        >
          Approve
        </button>
        <button
          type="button"
          className="approval-btn reject"
          disabled={busy}
          onClick={() => onDecide(preview.approval_id, 'deny', preview.action_hash)}
        >
          Reject
        </button>
      </div>
    </article>
  );
}
