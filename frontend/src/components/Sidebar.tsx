import React from "react";
import {
  Bot,
  Cpu,
  MessageSquare,
  Plus,
  Search,
  Send,
  Settings,
  Trash2,
  Wrench,
} from "lucide-react";
import type { Conversation, NavPage } from "../types";

interface SidebarProps {
  activePage: NavPage;
  onSelectPage: (page: NavPage) => void;
  conversations: Conversation[];
  activeConversationId: string | null;
  searchQuery: string;
  onSearchChange: (q: string) => void;
  onNewChat: () => void;
  onSelectConversation: (id: string) => void;
  onDeleteConversation: (id: string) => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  activePage,
  onSelectPage,
  conversations,
  activeConversationId,
  searchQuery,
  onSearchChange,
  onNewChat,
  onSelectConversation,
  onDeleteConversation,
}) => {
  const navItems: Array<{ id: NavPage; label: string; icon: React.ReactNode }> = [
    { id: "chat", label: "Chat", icon: <MessageSquare size={16} /> },
    { id: "models", label: "AI Models", icon: <Cpu size={16} /> },
    { id: "tools", label: "Tools", icon: <Wrench size={16} /> },
    { id: "telegram", label: "Telegram Integration", icon: <Send size={16} /> },
    { id: "settings", label: "Settings", icon: <Settings size={16} /> },
  ];

  return (
    <aside className="sidebar">
      <div className="sidebar-header">
        <div className="brand">
          <div className="brand-mark">
            <Bot size={18} />
          </div>
          <div>
            <div className="brand-title">ARGON AGENT</div>
            <div className="brand-sub">AUTONOMOUS ASSISTANT</div>
          </div>
        </div>
      </div>

      <div className="sidebar-actions">
        <button className="btn-new-chat" onClick={onNewChat}>
          <Plus size={16} />
          <span>New Chat</span>
        </button>
      </div>

      <nav className="sidebar-nav">
        {navItems.map((item) => (
          <button
            key={item.id}
            className={`nav-item ${activePage === item.id ? "active" : ""}`}
            onClick={() => onSelectPage(item.id)}
          >
            {item.icon}
            <span>{item.label}</span>
          </button>
        ))}
      </nav>

      <div className="history-section">
        <div className="history-header">Chat History</div>
        <div className="search-box">
          <Search size={13} color="#929B95" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search conversations..."
          />
        </div>

        <div className="history-list">
          {conversations.length === 0 ? (
            <div style={{ fontSize: 12, color: "var(--text-muted)", padding: "8px 6px" }}>
              No conversations yet.
            </div>
          ) : (
            conversations.map((conv) => (
              <div
                key={conv.id}
                className={`history-item ${
                  activePage === "chat" && activeConversationId === conv.id ? "active" : ""
                }`}
                onClick={() => {
                  onSelectConversation(conv.id);
                  onSelectPage("chat");
                }}
              >
                <span className="history-item-title" title={conv.title}>
                  {conv.title || "Untitled"}
                </span>
                <button
                  className="history-delete"
                  title="Delete conversation"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDeleteConversation(conv.id);
                  }}
                >
                  <Trash2 size={13} />
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </aside>
  );
};
