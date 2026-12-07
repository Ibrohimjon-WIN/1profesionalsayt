import type { ChatMessage, Conversation } from "../types";

const CONV_CACHE_KEY = "argon_cache_conversations_v1";
const MSG_CACHE_PREFIX = "argon_cache_messages_v1_";
const MAX_CACHED_CONVS = 30;

export function loadCachedConversations(): Conversation[] {
  try {
    const raw = localStorage.getItem(CONV_CACHE_KEY);
    return raw ? (JSON.parse(raw) as Conversation[]) : [];
  } catch {
    return [];
  }
}

export function saveCachedConversations(conversations: Conversation[]): void {
  try {
    localStorage.setItem(CONV_CACHE_KEY, JSON.stringify(conversations.slice(0, MAX_CACHED_CONVS)));
  } catch {
    // ignore quota errors
  }
}

export function loadCachedMessages(conversationId: string): ChatMessage[] {
  try {
    const raw = localStorage.getItem(`${MSG_CACHE_PREFIX}${conversationId}`);
    return raw ? (JSON.parse(raw) as ChatMessage[]) : [];
  } catch {
    return [];
  }
}

export function saveCachedMessages(conversationId: string, messages: ChatMessage[]): void {
  try {
    localStorage.setItem(`${MSG_CACHE_PREFIX}${conversationId}`, JSON.stringify(messages.slice(-100)));
  } catch {
    // ignore quota errors
  }
}

export function removeCachedConversation(conversationId: string): void {
  try {
    localStorage.removeItem(`${MSG_CACHE_PREFIX}${conversationId}`);
    const list = loadCachedConversations().filter((c) => c.id !== conversationId);
    saveCachedConversations(list);
  } catch {
    // ignore
  }
}
