// Aura shared TypeScript API contracts.
// Mirrors shared/contracts.json and services/backend/app/api/schemas.py.
// Do NOT put secret keys, tokens, or credentials in shared frontend types.

export type RiskTier = 0 | 1 | 2 | 3;

export type WindowSurface = 'main' | 'hud';

export interface HealthResponse {
  status: 'ok';
}

export interface ChatRequest {
  conversation_id: string;
  message: string;
  surface?: WindowSurface;
}

export interface ChatResponse {
  conversation_id: string;
  message_id: string;
  reply: string;
  provider: string;
  pending_approval_ids: string[];
}

export interface ApprovalPreview {
  approval_id: string;
  tool_name: string;
  summary: string;
  risk_tier: RiskTier;
  action_hash: string;
  expires_at: string;
  requires_main_window: boolean;
}

export interface ApprovalDecisionRequest {
  approval_id: string;
  decision: 'approve' | 'deny';
  action_hash: string;
  surface: WindowSurface;
}

export interface HardwareStatus {
  total_ram_gb: number;
  available_ram_gb: number;
  free_disk_a_gb: number | null;
  free_disk_c_gb: number | null;
  has_nvidia_cuda: boolean;
  recommended_model_tier: '1b-3b-cpu' | '4b-7b-conditional' | 'mock-only';
}
