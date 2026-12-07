import React, { useCallback, useEffect, useState } from "react";
import { Sidebar } from "./components/Sidebar";
import { StatusBar } from "./components/StatusBar";
import { ChatPage } from "./pages/ChatPage";
import { ModelsPage } from "./pages/ModelsPage";
import { ToolsPage } from "./pages/ToolsPage";
import { TelegramPage } from "./pages/TelegramPage";
import { SettingsPage } from "./pages/SettingsPage";
import { api } from "./services/api";
import {
  loadCachedConversations,
  removeCachedConversation,
  saveCachedConversations,
} from "./services/cache";
import type { Conversation, NavPage, SystemStatus } from "./types";

export const App: React.FC = () => {
  const [activePage, setActivePage] = useState<NavPage>("chat");
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>(() => loadCachedConversations());
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");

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
        <StatusBar status={status} onRefreshConnectivity={handleRefreshConnectivity} />

        {activePage === "chat" && (
          <ChatPage
            conversationId={activeConversationId}
            onConversationCreated={(id) => {
              setActiveConversationId(id);
              refreshConversations();
            }}
            onRefreshConversations={refreshConversations}
            status={status}
          />
        )}
        {activePage === "models" && <ModelsPage onStatusRefresh={refreshStatus} />}
        {activePage === "tools" && <ToolsPage />}
        {activePage === "telegram" && <TelegramPage />}
        {activePage === "settings" && <SettingsPage onStatusRefresh={refreshStatus} />}
      </main>
    </div>
  );
};

export default App;
