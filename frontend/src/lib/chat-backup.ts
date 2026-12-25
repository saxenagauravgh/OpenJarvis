/** Copies of the chats, kept by the app's server outside the browser storage. */
import { apiFetch } from './api';
import { useAppStore } from './store';
import type { Conversation } from '../types';

const EVERY_MS = 10 * 60 * 1000;

export interface ChatBackup {
  date: string;
  chats: number;
}

let lastSaved = '';

/** Save today's copy if anything changed. Never replaces a copy with nothing. */
export async function backUpChats(): Promise<void> {
  const chats = useAppStore.getState().conversations;
  if (!chats.length) return;
  const body = JSON.stringify({ chats });
  if (body === lastSaved) return;
  const response = await apiFetch('/v1/chat-backups', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body,
  });
  if (response.ok) lastSaved = body;
}

/** Back up now and every ten minutes; returns a function that stops it. */
export function startChatBackups(): () => void {
  const run = () => void backUpChats().catch(() => {});
  run();
  const timer = setInterval(run, EVERY_MS);
  return () => clearInterval(timer);
}

/** The chats in a file made by Export, or in one of the daily copies. */
export function chatsIn(text: string): Conversation[] {
  let data: { chats?: unknown; conversations?: unknown } | null;
  try {
    data = JSON.parse(text);
  } catch {
    data = null;
  }
  const found = data?.chats ?? Object.values(data?.conversations ?? {});
  const chats = (Array.isArray(found) ? found : []).filter(
    (chat): chat is Conversation =>
      typeof chat?.id === 'string' && typeof chat.title === 'string' && Array.isArray(chat.messages),
  );
  if (!chats.length) throw new Error('There are no Jarvis chats in this file.');
  return chats;
}

export async function listChatBackups(): Promise<ChatBackup[]> {
  const response = await apiFetch('/v1/chat-backups');
  if (!response.ok) throw new Error('The backups could not be read.');
  return (await response.json()).backups;
}

/** Bring back chats that are missing now. Returns how many came back. */
export async function restoreChatBackup(date: string): Promise<number> {
  const response = await apiFetch(`/v1/chat-backups/${encodeURIComponent(date)}`);
  if (!response.ok) throw new Error('This backup could not be read.');
  const { chats } = (await response.json()) as { chats: Conversation[] };
  return useAppStore.getState().restoreConversations(chats);
}
