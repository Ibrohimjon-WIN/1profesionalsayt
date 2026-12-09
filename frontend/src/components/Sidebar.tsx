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
  X,
} from "lucide-react";
import { t, type LangCode } from "../i18n/translations";
import type { Conversation, NavPage } from "../types";

interface SidebarProps {
  lang: LangCode;
  activePage: NavPage;
  onSelectPage: (page: NavPage) => void;
  conversations: Conversation[];
  activeConversationId: string | null;
  searchQuery: string;
  onSearchChange: (q: string) => void;
  onNewChat: () => void;
  onSelectConversation: (id: string) => void;
  onDeleteConversation: (id: string) => void;
  onLogoClick: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  lang,
  activePage,
  onSelectPage,
  conversations,
  activeConversationId,
  searchQuery,
  onSearchChange,
  onNewChat,
  onSelectConversation,
  onDeleteConversation,
  onLogoClick,
  mobileOpen,
  onCloseMobile,
}) => {
  const navItems: Array<{ id: NavPage; label: string; icon: React.ReactNode }> = [
    { id: "chat", label: t(lang, "navChat"), icon: <MessageSquare size={16} /> },
    { id: "models", label: t(lang, "navModels"), icon: <Cpu size={16} /> },
    { id: "tools", label: t(lang, "navTools"), icon: <Wrench size={16} /> },
    { id: "telegram", label: t(lang, "navTelegram"), icon: <Send size={16} /> },
    { id: "settings", label: t(lang, "navSettings"), icon: <Settings size={16} /> },
  ];

  return (
    <>
      {mobileOpen && <div className="sidebar-backdrop" onClick={onCloseMobile} />}
      <aside className={`sidebar ${mobileOpen ? "mobile-open" : ""}`}>
        <div className="sidebar-header">
          <div
            className="brand"
            onClick={onLogoClick}
            style={{ cursor: "pointer" }}
            title="ARGON AGENT"
          >
            <div className="brand-mark">
              <Bot size={18} />
            </div>
            <div>
              <div className="brand-title">ARGON AGENT</div>
              <div className="brand-sub">{t(lang, "brandSub")}</div>
            </div>
          </div>
          {mobileOpen && (
            <button className="btn-icon mobile-menu-btn" onClick={onCloseMobile}>
              <X size={16} />
            </button>
          )}
        </div>

        <div className="sidebar-actions">
          <button
            className="btn-new-chat"
            onClick={() => {
              onNewChat();
              onCloseMobile();
            }}
          >
            <Plus size={16} />
            <span>{t(lang, "newChat")}</span>
          </button>
        </div>

        <nav className="sidebar-nav">
          {navItems.map((item) => (
            <button
              key={item.id}
              className={`nav-item ${activePage === item.id ? "active" : ""}`}
              onClick={() => {
                onSelectPage(item.id);
                onCloseMobile();
              }}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}
        </nav>

        <div className="history-section">
          <div className="history-header">{t(lang, "chatHistory")}</div>
          <div className="search-box">
            <Search size={13} color="#929B95" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder={t(lang, "searchChats")}
            />
          </div>

          <div className="history-list">
            {conversations.length === 0 ? (
              <div style={{ fontSize: 12, color: "var(--text-muted)", padding: "8px 6px" }}>
                {t(lang, "noChats")}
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
                    onCloseMobile();
                  }}
                >
                  <span className="history-item-title" title={conv.title}>
                    {conv.title || "Untitled"}
                  </span>
                  <button
                    className="history-delete"
                    title="Delete"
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
    </>
  );
};
