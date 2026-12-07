import React, { useCallback, useEffect, useState } from "react";
import { AdminLoginModal } from "./components/AdminLoginModal";
import { Sidebar } from "./components/Sidebar";
import { StatusBar } from "./components/StatusBar";
import { loadSavedLang, saveLang, type Lang } from "./i18n/translations";
import { AdminPanelPage } from "./pages/AdminPanelPage";
import { ChatPage } from "./pages/ChatPage";
import { ModelsPage } from "./pages/ModelsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TelegramPage } from "./pages/TelegramPage";
import { ToolsPage } from "./pages/ToolsPage";
import { api, getAdminToken, setAdminToken } from "./services/api";
import {
  loadCachedConversations,
  removeCachedConversation,
  saveCachedConversations,
} from "./services/cache";
import type { Conversation, NavPage, SystemStatus } from "./types";

export const App: React.FC = () => {
  const [lang, setLang] = useState<Lang>(() => loadSavedLang());
  const [activePage, setActivePage] = useState<NavPage>("chat");
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>(() => loadCachedConversations());
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [adminModalOpen, setAdminModalOpen] = useState(false);
  const [isAdmin, setIsAdmin] = useState<boolean>(false);

  const handleChangeLang = (next: Lang) => {
    setLang(next);
    saveLang(next);
  };

  const refreshStatus = useCallback(async () => {
    try {
      const s = await api.getStatus();
      setStatus(s);
      setIsAdmin(Boolean(s.is_admin));
    } catch {
      // backend still starting
    }
  }, []);

  const refreshConversations = useCallback(async () => {
    try {
      const res = await api.listConversations(searchQuery);
      setConversations(res.conversations);
      if (!searchQuery.trim()) {
        saveCachedConversations(res.conversations);
      }
    } catch {
      // keep cached conversations
    }
  }, [searchQuery]);

  useEffect(() => {
    if (getAdminToken()) {
      api
        .adminVerify()
        .then(() => setIsAdmin(true))
        .catch(() => {
          setAdminToken("");
          setIsAdmin(false);
        });
    }
    refreshStatus();
    const timer = setInterval(refreshStatus, 6000);
    return () => clearInterval(timer);
  }, [refreshStatus]);

  useEffect(() => {
    refreshConversations();
  }, [refreshConversations]);

  const handleNewChat = () => {
    setActiveConversationId(null);
    setActivePage("chat");
  };

  const handleDeleteConversation = async (id: string) => {
    await api.deleteConversation(id);
    removeCachedConversation(id);
    if (activeConversationId === id) {
      setActiveConversationId(null);
    }
    refreshConversations();
  };

  const handleRefreshConnectivity = async () => {
    await api.checkConnectivity();
    refreshStatus();
  };

  const handleLogoClick = () => {
    if (isAdmin && !status?.admin_auth_required) {
      setActivePage("admin");
      return;
    }
    if (isAdmin && getAdminToken()) {
      setActivePage("admin");
      return;
    }
    setAdminModalOpen(true);
  };

  const handleAdminAuthenticated = () => {
    setIsAdmin(true);
    setAdminModalOpen(false);
    setActivePage("admin");
    refreshStatus();
  };

  const handleAdminLogout = () => {
    setAdminToken("");
    setIsAdmin(false);
    setActivePage("chat");
    refreshStatus();
  };

  return (
    <div className="app-shell">
      <Sidebar
        lang={lang}
        isAdmin={isAdmin}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
        onLogoClick={handleLogoClick}
        activePage={activePage}
        onSelectPage={setActivePage}
        conversations={conversations}
        activeConversationId={activeConversationId}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        onNewChat={handleNewChat}
        onSelectConversation={setActiveConversationId}
        onDeleteConversation={handleDeleteConversation}
      />

      <main className="main-column">
        <StatusBar
          lang={lang}
          onChangeLang={handleChangeLang}
          onOpenMobileMenu={() => setMobileOpen(true)}
          status={status}
          onRefreshConnectivity={handleRefreshConnectivity}
        />

        {activePage === "chat" && (
          <ChatPage
            lang={lang}
            conversationId={activeConversationId}
            onConversationCreated={(id) => {
              setActiveConversationId(id);
              refreshConversations();
            }}
            onRefreshConversations={refreshConversations}
            status={status}
          />
        )}
        {activePage === "models" && (
          <ModelsPage lang={lang} isAdmin={isAdmin} onStatusRefresh={refreshStatus} />
        )}
        {activePage === "tools" && isAdmin && <ToolsPage />}
        {activePage === "telegram" && isAdmin && <TelegramPage />}
        {activePage === "settings" && isAdmin && <SettingsPage onStatusRefresh={refreshStatus} />}
        {activePage === "admin" && isAdmin && (
          <AdminPanelPage lang={lang} onLogout={handleAdminLogout} />
        )}
      </main>

      <AdminLoginModal
        open={adminModalOpen}
        lang={lang}
        onClose={() => setAdminModalOpen(false)}
        onAuthenticated={handleAdminAuthenticated}
      />
    </div>
  );
};

export default App;
