import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Bot,
  Check,
  FileText,
  Paperclip,
  Send,
  ShieldAlert,
  Square,
  Terminal,
  X,
} from "lucide-react";
import { MarkdownMessage } from "../components/MarkdownMessage";
import { t, type LangCode } from "../i18n/translations";
import { api, streamChat } from "../services/api";
import { loadCachedMessages, saveCachedMessages } from "../services/cache";
import type {
  ApprovalRequest,
  ChatAttachment,
  ChatMessage,
  ModelsOverview,
  SystemStatus,
} from "../types";

interface ChatPageProps {
  lang: LangCode;
  conversationId: string | null;
  onConversationCreated: (id: string) => void;
  onRefreshConversations: () => void;
  status: SystemStatus | null;
}

const QUICK_PROMPTS = [
  {
    title: "System Diagnostics",
    subtitle: "Check CPU, RAM, disk, and GPU status",
    prompt: "Run system diagnostics and summarize my computer hardware status.",
  },
  {
    title: "Create Desktop Folder",
    subtitle: "Autonomous folder creation",
    prompt: "Create a folder named My Projects on the desktop.",
  },
  {
    title: "Find Python Files",
    subtitle: "Search project and user files",
    prompt: "Find all Python files on my computer.",
  },
  {
    title: "Programming Help",
    subtitle: "Debug, build APIs, or inspect logs",
    prompt: "Write a clean FastAPI health-check endpoint with async error handling and explain it briefly.",
  },
];

export const ChatPage: React.FC<ChatPageProps> = ({
  lang,
  conversationId,
  onConversationCreated,
  onRefreshConversations,
  status,
}) => {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [attachments, setAttachments] = useState<ChatAttachment[]>([]);
  const [allowCloudFiles, setAllowCloudFiles] = useState(false);
  const [selectedMode, setSelectedMode] = useState<"auto" | "local" | "cloud">("auto");
  const [selectedModel, setSelectedModel] = useState<string>("");
  const [modelsOverview, setModelsOverview] = useState<ModelsOverview | null>(null);
  const [isStreaming, setIsStreaming] = useState(false);
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [liveStatus, setLiveStatus] = useState<string>("");

  const abortRef = useRef<AbortController | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    api.getModels().then((m) => {
      setModelsOverview(m);
      setSelectedMode(m.ai_mode);
    }).catch(() => {});
  }, []);

  useEffect(() => {
    if (!conversationId) {
      setMessages([]);
      return;
    }
    const cached = loadCachedMessages(conversationId);
    if (cached.length > 0) {
      setMessages(cached);
    }
    api
      .getMessages(conversationId)
      .then((res) => {
        setMessages(res.messages);
        saveCachedMessages(conversationId, res.messages);
      })
      .catch(() => {
        if (cached.length === 0) setMessages([]);
      });
  }, [conversationId]);

  useEffect(() => {
    if (conversationId && messages.length > 0 && !isStreaming) {
      saveCachedMessages(conversationId, messages);
    }
  }, [conversationId, messages, isStreaming]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, liveStatus]);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files) return;
    for (const file of Array.from(files)) {
      try {
        const uploaded = await api.uploadAttachment(file);
        setAttachments((prev) => [...prev, uploaded]);
      } catch (err: any) {
        alert(`Upload failed: ${err.message}`);
      }
    }
    e.target.value = "";
  };

  const handleStop = async () => {
    if (activeTaskId) {
      await api.stopTask(activeTaskId).catch(() => {});
    }
    abortRef.current?.abort();
    setIsStreaming(false);
    setLiveStatus("");
    setActiveTaskId(null);
  };

  const handleApproval = async (msgId: string, approval: ApprovalRequest, approved: boolean) => {
    try {
      await api.resolveApproval(approval.approval_id, approved);
      setMessages((prev) =>
        prev.map((m) =>
          m.id === msgId
            ? {
                ...m,
                approvals: m.approvals?.map((a) =>
                  a.approval_id === approval.approval_id ? { ...a, resolved: true, approved } : a
                ),
              }
            : m
        )
      );
    } catch (err: any) {
      alert(`Approval error: ${err.message}`);
    }
  };

  const sendMessage = async (textOverride?: string) => {
    const content = (textOverride ?? input).trim();
    if (!content || isStreaming) return;

    let convId = conversationId;
    if (!convId) {
      const created = await api.createConversation(content.slice(0, 48));
      convId = created.conversation.id;
      onConversationCreated(convId);
    }

    const userMsg: ChatMessage = {
      id: `local-user-${Date.now()}`,
      conversation_id: convId,
      role: "user",
      content,
      metadata: { attachments: attachments.map((a) => a.name) },
      created_at: new Date().toISOString(),
    };

    const assistantId = `local-assistant-${Date.now()}`;
    const assistantMsg: ChatMessage = {
      id: assistantId,
      conversation_id: convId,
      role: "assistant",
      content: "",
      created_at: new Date().toISOString(),
      toolEvents: [],
      approvals: [],
    };

    setMessages((prev) => [...prev, userMsg, assistantMsg]);
    if (!textOverride) setInput("");
    const currentAttachments = [...attachments];
    setAttachments([]);
    setIsStreaming(true);
    setLiveStatus("Connecting to AI engine...");

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamChat(
        {
          conversation_id: convId,
          message: content,
          mode: selectedMode,
          model: selectedModel || undefined,
          attachments: currentAttachments,
          allow_cloud_files: allowCloudFiles,
        },
        (ev) => {
          if (ev.type === "task_started") {
            setActiveTaskId(ev.task_id);
          } else if (ev.type === "status") {
            setLiveStatus(ev.message);
          } else if (ev.type === "route") {
            setLiveStatus(`Using ${ev.provider.toUpperCase()} (${ev.model})`);
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, metadata: { ...m.metadata, provider: ev.provider, model: ev.model } }
                  : m
              )
            );
          } else if (ev.type === "plan") {
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, plan: ev.plan } : m))
            );
          } else if (ev.type === "approval_required") {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, approvals: [...(m.approvals || []), ev as ApprovalRequest] }
                  : m
              )
            );
          } else if (ev.type === "tool_running") {
            setLiveStatus(`Executing tool: ${ev.tool}...`);
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      toolEvents: [
                        ...(m.toolEvents || []),
                        { step: ev.step, tool: ev.tool, status: "running", arguments: ev.arguments },
                      ],
                    }
                  : m
              )
            );
          } else if (ev.type === "tool_result") {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      toolEvents: (m.toolEvents || []).some((t) => t.step === ev.step)
                        ? (m.toolEvents || []).map((t) =>
                            t.step === ev.step
                              ? { ...t, status: ev.result?.ok ? "done" : "error", result: ev.result }
                              : t
                          )
                        : [
                            ...(m.toolEvents || []),
                            {
                              step: ev.step,
                              tool: ev.tool,
                              status: ev.result?.ok ? "done" : "error",
                              result: ev.result,
                            },
                          ],
                    }
                  : m
              )
            );
          } else if (ev.type === "token") {
            setLiveStatus("");
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, content: m.content + (ev.content || "") } : m
              )
            );
          } else if (ev.type === "error") {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, content: ev.message, metadata: { ...m.metadata, error: true } }
                  : m
              )
            );
          } else if (ev.type === "done") {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      metadata: {
                        ...m.metadata,
                        provider: ev.provider || m.metadata?.provider,
                        model: ev.model || m.metadata?.model,
                      },
                    }
                  : m
              )
            );
          }
        },
        controller.signal
      );
      onRefreshConversations();
    } catch (err: any) {
      if (err.name !== "AbortError") {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? { ...m, content: m.content || `Error: ${err.message}`, metadata: { error: true } }
              : m
          )
        );
      }
    } finally {
      setIsStreaming(false);
      setLiveStatus("");
      setActiveTaskId(null);
      abortRef.current = null;
    }
  };

  return (
    <div className="chat-wrapper">
      <div className="chat-messages">
        {messages.length === 0 ? (
          <div className="welcome-screen">
            <div className="welcome-badge">
              <Bot size={14} />
              <span>ARGON AGENT · {status?.connectivity.online ? t(lang, "onlineMode") : t(lang, "offlineMode")}</span>
            </div>
            <h1>{t(lang, "welcomeTitle")}</h1>
            <p>{t(lang, "welcomeDesc")}</p>
            <div className="quick-grid">
              {[
                { title: t(lang, "qDiagTitle"), subtitle: t(lang, "qDiagSub"), prompt: QUICK_PROMPTS[0].prompt },
                { title: t(lang, "qFolderTitle"), subtitle: t(lang, "qFolderSub"), prompt: QUICK_PROMPTS[1].prompt },
                { title: t(lang, "qFindPyTitle"), subtitle: t(lang, "qFindPySub"), prompt: QUICK_PROMPTS[2].prompt },
                { title: t(lang, "qCodeTitle"), subtitle: t(lang, "qCodeSub"), prompt: QUICK_PROMPTS[3].prompt },
              ].map((q) => (
                <button
                  key={q.title}
                  className="quick-card"
                  onClick={() => sendMessage(q.prompt)}
                >
                  <div className="quick-card-title">{q.title}</div>
                  <div className="quick-card-sub">{q.subtitle}</div>
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) => (
            <div key={msg.id} className={`msg-row ${msg.role}`}>
              <div className="msg-bubble">
                {msg.plan?.steps && msg.plan.steps.length > 0 && (
                  <div className="tool-card" style={{ marginBottom: 10 }}>
                    <div className="tool-card-head">
                      <span>Execution Plan</span>
                      <span className="badge badge-green">{msg.plan.steps.length} step(s)</span>
                    </div>
                    {msg.plan.steps.map((s, idx) => (
                      <div key={idx} style={{ color: "var(--text-muted)", fontSize: 12 }}>
                        {idx + 1}. <strong>{s.tool}</strong> — {s.description}
                      </div>
                    ))}
                  </div>
                )}

                {msg.approvals?.map((app) => (
                  <div key={app.approval_id} className="approval-card" style={{ marginBottom: 10 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600 }}>
                      <ShieldAlert size={16} color="#F59E0B" />
                      <span>Confirmation Required ({app.risk_level.toUpperCase()})</span>
                    </div>
                    <div style={{ fontSize: 12.5 }}>
                      Tool: <code>{app.tool}</code> — {app.reason}
                    </div>
                    <pre
                      style={{
                        fontSize: 11.5,
                        background: "rgba(0,0,0,0.3)",
                        padding: 8,
                        borderRadius: 6,
                        overflowX: "auto",
                      }}
                    >
                      {JSON.stringify(app.arguments, null, 2)}
                    </pre>
                    {!app.resolved ? (
                      <div className="approval-actions">
                        <button
                          className="btn btn-primary"
                          onClick={() => handleApproval(msg.id, app, true)}
                        >
                          <Check size={14} /> Approve & Execute
                        </button>
                        <button
                          className="btn btn-danger"
                          onClick={() => handleApproval(msg.id, app, false)}
                        >
                          <X size={14} /> Reject
                        </button>
                      </div>
                    ) : (
                      <div style={{ fontSize: 12, color: app.approved ? "var(--accent-green)" : "var(--danger)" }}>
                        {app.approved ? "Approved by user" : "Rejected by user"}
                      </div>
                    )}
                  </div>
                ))}

                {msg.toolEvents && msg.toolEvents.length > 0 && (
                  <div className="tool-card" style={{ marginBottom: 10 }}>
                    <div className="tool-card-head">
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                        <Terminal size={13} /> Tool Activity
                      </span>
                    </div>
                    {msg.toolEvents.map((t) => (
                      <div key={t.step} style={{ marginBottom: 6 }}>
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <span>#{t.step}</span>
                          <strong>{t.tool}</strong>
                          <span
                            className={`badge ${
                              t.status === "done"
                                ? "badge-green"
                                : t.status === "error"
                                ? "badge-warn"
                                : ""
                            }`}
                          >
                            {t.status}
                          </span>
                        </div>
                        {t.result && (
                          <pre
                            style={{
                              marginTop: 4,
                              fontSize: 11,
                              color: "var(--text-muted)",
                              maxHeight: 140,
                              overflow: "auto",
                              background: "#0D0F10",
                              padding: 6,
                              borderRadius: 6,
                            }}
                          >
                            {JSON.stringify(t.result, null, 2)}
                          </pre>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {msg.content ? (
                  msg.role === "assistant" ? (
                    <MarkdownMessage content={msg.content} />
                  ) : (
                    <div style={{ whiteSpace: "pre-wrap" }}>{msg.content}</div>
                  )
                ) : (
                  isStreaming && (
                    <div className="typing-dots">
                      <span />
                      <span />
                      <span />
                    </div>
                  )
                )}
              </div>

              <div className="msg-meta">
                {msg.metadata?.attachments && msg.metadata.attachments.length > 0 && (
                  <span>Files: {msg.metadata.attachments.join(", ")}</span>
                )}
                {msg.metadata?.model && (
                  <span>
                    {msg.metadata.provider?.toUpperCase()} · {msg.metadata.model}
                  </span>
                )}
              </div>
            </div>
          ))
        )}

        {liveStatus && (
          <div className="msg-row assistant">
            <div className="msg-meta" style={{ color: "var(--accent-green)" }}>
              {liveStatus}
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <div className="input-dock">
        <div className="input-box-container">
          {attachments.length > 0 && (
            <div className="attachment-strip">
              {attachments.map((att, idx) => (
                <div key={idx} className="attachment-chip">
                  <FileText size={13} color="var(--accent-green)" />
                  <span>{att.name}</span>
                  <button
                    className="btn-icon"
                    style={{ border: "none", padding: 2 }}
                    onClick={() => setAttachments((prev) => prev.filter((_, i) => i !== idx))}
                  >
                    <X size={12} />
                  </button>
                </div>
              ))}
              <label
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 5,
                  fontSize: 11.5,
                  color: "var(--text-muted)",
                  cursor: "pointer",
                  marginLeft: 6,
                }}
              >
                <input
                  type="checkbox"
                  checked={allowCloudFiles}
                  onChange={(e) => setAllowCloudFiles(e.target.checked)}
                />
                <AlertTriangle size={12} color="#F59E0B" />
                <span>Authorize sending attached file text to Cloud AI</span>
              </label>
            </div>
          )}

          <textarea
            className="input-textarea"
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                sendMessage();
              }
            }}
            placeholder={t(lang, "inputPlaceholder")}
          />

          <div className="input-toolbar">
            <div className="input-left-tools">
              <input
                ref={fileInputRef}
                type="file"
                multiple
                style={{ display: "none" }}
                onChange={handleUpload}
              />
              <button
                className="btn-icon"
                type="button"
                title="Attach file"
                onClick={() => fileInputRef.current?.click()}
              >
                <Paperclip size={15} />
              </button>

              <select
                className="select-clean"
                value={selectedMode}
                onChange={(e) => setSelectedMode(e.target.value as "auto" | "local" | "cloud")}
                title="AI Operating Mode"
              >
                <option value="auto">{t(lang, "modeAuto")}</option>
                <option value="local">{t(lang, "modeLocal")}</option>
                <option value="cloud">{t(lang, "modeCloud")}</option>
              </select>

              <select
                className="select-clean"
                value={selectedModel}
                onChange={(e) => setSelectedModel(e.target.value)}
                title="Model Selector"
              >
                <option value="">{t(lang, "defaultModel")}</option>
                {modelsOverview?.installed_models.map((m) => (
                  <option key={m.name} value={m.name}>
                    Local: {m.name} ({m.size_gb} GB)
                  </option>
                ))}
                {modelsOverview?.cloud.enabled && (
                  <option value={modelsOverview.cloud.active_model}>
                    Cloud: {modelsOverview.cloud.active_model}
                  </option>
                )}
              </select>
            </div>

            <div className="input-right-tools">
              {isStreaming ? (
                <button className="btn btn-danger" type="button" onClick={handleStop}>
                  <Square size={14} />
                  <span>{t(lang, "stop")}</span>
                </button>
              ) : (
                <button
                  className="btn btn-primary"
                  type="button"
                  disabled={!input.trim()}
                  onClick={() => sendMessage()}
                >
                  <Send size={14} />
                  <span>{t(lang, "send")}</span>
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
