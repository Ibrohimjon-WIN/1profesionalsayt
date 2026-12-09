import React, { useCallback, useEffect, useState } from "react";
import { AdminModal } from "./components/AdminModal";
import { Sidebar } from "./components/Sidebar";
import { StatusBar } from "./components/StatusBar";
import { loadSavedLang, saveLang, type LangCode } from "./i18n/translations";
import { ChatPage } from "./pages/ChatPage";
import { ModelsPage } from "./pages/ModelsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TelegramPage } from "./pages/TelegramPage";
import { ToolsPage } from "./pages/ToolsPage";
import { api } from "./services/api";
import {
  loadCachedConversations,
  removeCachedConversation,
  saveCachedConversations,
} from "./services/cache";
import type { Conversation, NavPage, SystemStatus } from "./types";

export const App: React.FC = () => {
  const [lang, setLang] = useState<LangCode>(() => loadSavedLang());
  const [activePage, setActivePage] = useState<NavPage>("chat");
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>(() => loadCachedConversations());
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [adminOpen, setAdminOpen] = useState(false);

  const handleChangeLang = (newLang: LangCode) => {
    setLang(newLang);
    saveLang(newLang);
  };

  const refreshStatus = useCallback(async () => {
    try {
      const s = await api.getStatus();
      setStatus(s);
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
      // keep client-side cached conversations if backend is unreachable
    }
  }, [searchQuery]);

  useEffect(() => {
    refreshStatus();
    const timer = setInterval(refreshStatus, 6000);
    return () => clearInterval(timer);
  }, [refreshStatus]);

  useEffect(() => {
    refreshConversations();
  }, [refreshConversations]);

  const handleNewChat = async () => {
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

  return (
    <div className="app-shell">
      <Sidebar
        lang={lang}
        activePage={activePage}
        onSelectPage={setActivePage}
        conversations={conversations}
        activeConversationId={activeConversationId}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        onNewChat={handleNewChat}
        onSelectConversation={setActiveConversationId}
        onDeleteConversation={handleDeleteConversation}
        onLogoClick={() => {
          setAdminOpen(true);
          setMobileMenuOpen(false);
        }}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <main className="main-column">
        <StatusBar
          lang={lang}
          onChangeLang={handleChangeLang}
          status={status}
          onRefreshConnectivity={handleRefreshConnectivity}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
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
        {activePage === "models" && <ModelsPage lang={lang} onStatusRefresh={refreshStatus} />}
        {activePage === "tools" && <ToolsPage lang={lang} />}
        {activePage === "telegram" && <TelegramPage lang={lang} />}
        {activePage === "settings" && <SettingsPage lang={lang} onStatusRefresh={refreshStatus} />}
      </main>

      <AdminModal open={adminOpen} onClose={() => setAdminOpen(false)} lang={lang} />
    </div>
  );
};

export default App;
