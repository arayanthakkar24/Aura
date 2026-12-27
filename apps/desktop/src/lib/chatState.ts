import type { ChatResponse, MessageRecord } from '../types';

export interface ComposerSubmitResult {
  messages: MessageRecord[];
  error: string | null;
}

export function buildUserMessage(conversationId: string, content: string): MessageRecord {
  return {
    id: `local-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    conversation_id: conversationId,
    role: 'user',
    content,
    provider: 'user',
    created_at: new Date().toISOString(),
  };
}

export function buildAssistantMessage(response: ChatResponse): MessageRecord {
  return {
    id: response.message_id,
    conversation_id: response.conversation_id,
    role: 'assistant',
    content: response.reply,
    provider: response.provider,
    created_at: new Date().toISOString(),
  };
}

export function formatTimeLabel(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

export function truncatePreview(text: string, maxLength = 120): string {
  const clean = text.replace(/\s+/g, ' ').trim();
  if (clean.length <= maxLength) return clean;
  return `${clean.slice(0, maxLength - 3).trimEnd()}...`;
}
