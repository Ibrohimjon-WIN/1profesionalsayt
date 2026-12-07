import type {
  ChatAttachment,
  Conversation,
  MemoryItem,
  ModelsOverview,
  SystemStatus,
  ToolInfo,
} from "../types";

declare global {
  interface Window {
    argonDesktop?: {
      backendUrl?: string;
      platform?: string;
    };
  }
}

export function getApiBase(): string {
  if (window.argonDesktop?.backendUrl) {
    return window.argonDesktop.backendUrl;
  }
  if (window.location.protocol === "file:") {
    return "http://127.0.0.1:8765";
  }
  return "";
}

const ADMIN_TOKEN_KEY = "argon_admin_token";

export function getAdminToken(): string {
  try {
    return sessionStorage.getItem(ADMIN_TOKEN_KEY) || "";
  } catch {
    return "";
  }
}

export function setAdminToken(token: string): void {
  try {
    if (token) {
      sessionStorage.setItem(ADMIN_TOKEN_KEY, token);
    } else {
      sessionStorage.removeItem(ADMIN_TOKEN_KEY);
    }
  } catch {
    // ignore
  }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const base = getApiBase();
  const token = getAdminToken();
  const res = await fetch(`${base}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getStatus: () => apiFetch<SystemStatus>("/api/status"),
  checkConnectivity: () => apiFetch<SystemStatus["connectivity"]>("/api/connectivity/check", { method: "POST" }),

  listConversations: (search = "") =>
    apiFetch<{ conversations: Conversation[] }>(`/api/conversations?search=${encodeURIComponent(search)}`),
  createConversation: (title = "New Chat") =>
    apiFetch<{ conversation: Conversation }>("/api/conversations", {
      method: "POST",
      body: JSON.stringify({ title }),
    }),
  renameConversation: (id: string, title: string) =>
    apiFetch<{ ok: boolean }>(`/api/conversations/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),
  deleteConversation: (id: string) =>
    apiFetch<{ ok: boolean }>(`/api/conversations/${id}`, { method: "DELETE" }),
  getMessages: (id: string) =>
    apiFetch<{ conversation: Conversation; messages: any[] }>(`/api/conversations/${id}/messages`),

  uploadAttachment: async (file: File): Promise<ChatAttachment> => {
    const fd = new FormData();
    fd.append("file", file);
    return apiFetch<ChatAttachment>("/api/upload", { method: "POST", body: fd });
  },

  stopTask: (taskId: string) =>
    apiFetch<{ ok: boolean }>(`/api/tasks/${taskId}/stop`, { method: "POST" }),

  resolveApproval: (approvalId: string, approved: boolean, note = "") =>
    apiFetch<{ ok: boolean }>(`/api/approvals/${approvalId}`, {
      method: "POST",
      body: JSON.stringify({ approved, note }),
    }),

  getModels: () => apiFetch<ModelsOverview>("/api/models"),
  startOllama: () => apiFetch<{ started: boolean; reason?: string }>("/api/models/ollama/start", { method: "POST" }),
  unloadOllamaModel: (model: string) =>
    apiFetch<{ ok: boolean }>("/api/models/ollama/unload", {
      method: "POST",
      body: JSON.stringify({ model }),
    }),
  deleteOllamaModel: (model: string) =>
    apiFetch<{ ok: boolean }>(`/api/models/ollama/${encodeURIComponent(model)}`, { method: "DELETE" }),
  testCloudConnection: () =>
    apiFetch<{ ok: boolean; reason?: string; status_code?: number }>("/api/models/cloud/test", { method: "POST" }),

  getTools: () =>
    apiFetch<{ tools: ToolInfo[]; permissions: Record<string, boolean | string>; logs: any[] }>("/api/tools"),
  getTasks: () => apiFetch<{ tasks: any[]; tool_logs: any[] }>("/api/tasks"),
  executeTool: (tool_name: string, args: Record<string, unknown>, approved = false) =>
    apiFetch<any>("/api/tools/execute", {
      method: "POST",
      body: JSON.stringify({ tool_name, arguments: args, approved }),
    }),

  getSettings: () => apiFetch<{ settings: any; secrets_status: any }>("/api/settings"),
  updateSettings: (settings: Record<string, unknown>, env_updates: Record<string, string> = {}) =>
    apiFetch<{ ok: boolean; settings: any }>("/api/settings", {
      method: "PUT",
      body: JSON.stringify({ settings, env_updates }),
    }),

  getMemory: () => apiFetch<{ memories: MemoryItem[] }>("/api/memory"),
  upsertMemory: (category: string, key: string, value: string) =>
    apiFetch<{ memory: MemoryItem }>("/api/memory", {
      method: "POST",
      body: JSON.stringify({ category, key, value }),
    }),
  deleteMemory: (id: string) => apiFetch<{ ok: boolean }>(`/api/memory/${id}`, { method: "DELETE" }),

  getTelegram: () => apiFetch<{ status: any; logs: any[] }>("/api/telegram"),
  startTelegram: () => apiFetch<{ ok: boolean; status: any }>("/api/telegram/start", { method: "POST" }),
  stopTelegram: () => apiFetch<{ ok: boolean; status: any }>("/api/telegram/stop", { method: "POST" }),
  testTelegram: (message: string) =>
    apiFetch<{ ok: boolean; error?: string }>("/api/telegram/test", {
      method: "POST",
      body: JSON.stringify({ message }),
    }),

  getBackups: () => apiFetch<{ backups: any[] }>("/api/backups"),
  createBackup: () => apiFetch<{ backup: any }>("/api/backups/create", { method: "POST" }),
  restoreBackup: async (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return apiFetch<{ restored: boolean }>("/api/backups/restore", { method: "POST", body: fd });
  },

  adminLogin: (username: string, password: string) =>
    apiFetch<{ token: string; expires_at: number; username: string }>("/api/admin/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  adminVerify: () => apiFetch<{ authenticated: boolean; username: string }>("/api/admin/verify"),
  adminOverview: () => apiFetch<any>("/api/admin/overview"),
  adminUserAction: (userId: string, action: "approve" | "reject" | "block") =>
    apiFetch<{ ok: boolean; user: any }>(`/api/admin/telegram/users/${encodeURIComponent(userId)}/action`, {
      method: "POST",
      body: JSON.stringify({ action }),
    }),
  adminBroadcast: (message: string) =>
    apiFetch<{ ok: boolean; sent_count: number }>("/api/admin/telegram/broadcast", {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
};

export async function streamChat(
  payload: {
    conversation_id?: string | null;
    message: string;
    mode?: string;
    model?: string;
    attachments?: ChatAttachment[];
    allow_cloud_files?: boolean;
  },
  onEvent: (event: any) => void,
  signal?: AbortSignal
): Promise<void> {
  const base = getApiBase();
  const token = getAdminToken();
  const res = await fetch(`${base}/api/chat/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok || !res.body) {
    throw new Error(`Stream error: HTTP ${res.status}`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() || "";
    for (const part of parts) {
      for (const line of part.split("\n")) {
        if (line.startsWith("data: ")) {
          try {
            const parsed = JSON.parse(line.slice(6));
            onEvent(parsed);
          } catch {
            // ignore malformed chunk
          }
        }
      }
    }
  }
}

export async function streamPullOllamaModel(
  model: string,
  onProgress: (ev: { status: string; percent?: number | null; error?: string }) => void
): Promise<void> {
  const base = getApiBase();
  const token = getAdminToken();
  const res = await fetch(`${base}/api/models/ollama/pull`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ model }),
  });
  if (!res.ok || !res.body) {
    throw new Error(`Pull failed: HTTP ${res.status}`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() || "";
    for (const part of parts) {
      if (part.startsWith("data: ")) {
        try {
          onProgress(JSON.parse(part.slice(6)));
        } catch {
          // ignore
        }
      }
    }
  }
}
