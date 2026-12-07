import React from "react";
import {
  Bot,
  Cpu,
  MessageSquare,
  Plus,
  Search,
  Send,
  Settings,
  Shield,
  Trash2,
  Wrench,
  X,
} from "lucide-react";
import { TRANSLATIONS, type Lang } from "../i18n/translations";
import type { Conversation, NavPage } from "../types";

interface SidebarProps {
  lang: Lang;
  isAdmin: boolean;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  onLogoClick: () => void;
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
  lang,
  isAdmin,
  mobileOpen,
  onCloseMobile,
  onLogoClick,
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
  const t = TRANSLATIONS[lang];

  const navItems: Array<{ id: NavPage; label: string; icon: React.ReactNode; adminOnly?: boolean }> = [
    { id: "chat", label: t.navChat, icon: <MessageSquare size={16} /> },
    { id: "models", label: t.navModels, icon: <Cpu size={16} /> },
    { id: "tools", label: t.navTools, icon: <Wrench size={16} />, adminOnly: true },
    { id: "telegram", label: t.navTelegram, icon: <Send size={16} />, adminOnly: true },
    { id: "settings", label: t.navSettings, icon: <Settings size={16} />, adminOnly: true },
    { id: "admin", label: t.navAdmin, icon: <Shield size={16} />, adminOnly: true },
  ];

  const visibleNav = navItems.filter((item) => !item.adminOnly || isAdmin);

  return (
    <>
      {mobileOpen && <div className="sidebar-backdrop" onClick={onCloseMobile} />}
      <aside className={`sidebar ${mobileOpen ? "open" : ""}`}>
        <div className="sidebar-header">
          <div
            className="brand"
            onClick={() => {
              onLogoClick();
              onCloseMobile();
            }}
            style={{ cursor: "pointer" }}
            title="ARGON AGENT"
          >
            <div className="brand-mark">
              <Bot size={18} />
            </div>
            <div>
              <div className="brand-title">ARGON AGENT</div>
              <div className="brand-sub">{t.brandSub}</div>
            </div>
          </div>
          <button className="btn-icon mobile-only" onClick={onCloseMobile} type="button">
            <X size={16} />
          </button>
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
            <span>{t.newChat}</span>
          </button>
        </div>

        <nav className="sidebar-nav">
          {visibleNav.map((item) => (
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
          <div className="history-header">{t.chatHistory}</div>
          <div className="search-box">
            <Search size={13} color="#929B95" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder={t.searchChats}
            />
          </div>

          <div className="history-list">
            {conversations.length === 0 ? (
              <div style={{ fontSize: 12, color: "var(--text-muted)", padding: "8px 6px" }}>
                {t.noConversations}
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
                    title={t.deleteChat}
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
