export type NavPage = "chat" | "models" | "tools" | "telegram" | "settings" | "admin";

export interface SystemStatus {
  connectivity: {
    online: boolean;
    mode: "online" | "offline";
    latency_ms: number | null;
    last_checked: string;
  };
  hardware: {
    os: string;
    cpu_name: string;
    cpu_cores_physical: number;
    cpu_cores_logical: number;
    cpu_percent: number;
    ram_total_gb: number;
    ram_used_gb: number;
    ram_available_gb: number;
    ram_percent: number;
    disk_total_gb: number;
    disk_free_gb: number;
    disk_percent: number;
    gpu: {
      available: boolean;
      vendor: string;
      name: string;
      vram_total_mb: number;
      vram_used_mb: number | null;
      usage_percent: number | null;
    };
  };
  active_route: {
    provider: "local" | "cloud" | "none";
    model: string;
    reason: string;
  };
  ai_mode: "auto" | "local" | "cloud";
  ollama: {
    installed: boolean;
    running: boolean;
    version: string;
    base_url?: string;
    install_instructions?: string;
  };
  telegram: {
    enabled: boolean;
    running: boolean;
  };
  admin_auth_required?: boolean;
  is_admin?: boolean;
}

export interface Conversation {
  id: string;
  title: string;
  model_used: string;
  mode: string;
  source: string;
  created_at: string;
  updated_at: string;
}

export interface ChatAttachment {
  name: string;
  path: string;
  mime_type: string;
  content: string;
  size_bytes: number;
}

export interface ApprovalRequest {
  approval_id: string;
  task_id: string;
  tool: string;
  arguments: Record<string, unknown>;
  reason: string;
  risk_level: string;
  resolved?: boolean;
  approved?: boolean;
}

export interface ToolExecutionEvent {
  step: number;
  tool: string;
  status: "running" | "done" | "error";
  arguments?: Record<string, unknown>;
  result?: Record<string, unknown>;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  metadata?: {
    provider?: string;
    model?: string;
    fallback_used?: boolean;
    tools_used?: string[];
    attachments?: string[];
    error?: boolean;
  };
  created_at: string;
  plan?: { goal?: string; steps: Array<{ tool: string; description: string; arguments: Record<string, unknown> }> };
  toolEvents?: ToolExecutionEvent[];
  approvals?: ApprovalRequest[];
}

export interface CatalogModel {
  name: string;
  family: string;
  size_gb: number;
  min_ram_gb: number;
  min_vram_gb: number;
  recommended_for: string;
  coding_strength: string;
  installed: boolean;
  compatibility: "recommended" | "compatible" | "too_heavy";
  fits_ram: boolean;
  fits_disk: boolean;
}

export interface InstalledOllamaModel {
  name: string;
  size_bytes: number;
  size_gb: number;
  modified_at: string;
}

export interface ModelsOverview {
  ollama: {
    installed: boolean;
    binary_path: string;
    running: boolean;
    version: string;
    base_url: string;
    install_instructions: string;
  };
  hardware: SystemStatus["hardware"];
  installed_models: InstalledOllamaModel[];
  catalog: CatalogModel[];
  recommended_models: string[];
  needs_setup: boolean;
  cloud: {
    enabled: boolean;
    provider_name: string;
    base_url: string;
    active_model: string;
    api_key_configured: boolean;
    api_key_masked: string;
  };
  active_local_model: string;
  ai_mode: "auto" | "local" | "cloud";
}

export interface TelegramStatus {
  enabled: boolean;
  configured: boolean;
  token_masked: string;
  allowed_chat_id: string;
  allowed_user_ids: string;
  running: boolean;
  bot_username: string;
  last_error: string;
}

export interface ToolInfo {
  name: string;
  category: string;
  description: string;
}

export interface MemoryItem {
  id: string;
  category: string;
  key: string;
  value: string;
  updated_at: string;
}
