import { beforeEach, expect, it, vi } from 'vitest';
import type { ChatMessage } from '../types';

let full = false;
const saved = new Map<string, string>();
const message = (content: string) =>
  ({ id: content, role: 'user', content, timestamp: 0 }) as ChatMessage;

beforeEach(() => {
  vi.resetModules();
  full = false;
  saved.clear();
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => saved.get(key) ?? null,
    setItem: (key: string, value: string) => {
      if (full) throw new Error('QuotaExceededError');
      saved.set(key, value);
    },
  });
});

it('brings a deleted chat back, and never replaces one that exists', async () => {
  const { useAppStore } = await import('./store');
  const store = () => useAppStore.getState();
  const id = store().createConversation();
  store().addMessage(id, message('What is torque?'));
  const [chat] = store().conversations;
  store().deleteConversation(id);
  expect(store().conversations).toHaveLength(0);

  expect(store().restoreConversations([chat])).toBe(1);
  expect(store().conversations[0].messages[0].content).toBe('What is torque?');
  store().addMessage(id, message('And its unit?'));
  expect(store().restoreConversations([chat])).toBe(0);
  expect(store().conversations[0].messages).toHaveLength(2);
});

it('keeps what was typed when storage is full, and says so once', async () => {
  const { setStorageFullListener, useAppStore } = await import('./store');
  const warned = vi.fn();
  setStorageFullListener(warned);
  const store = () => useAppStore.getState();
  const id = store().createConversation();
  full = true;
  store().addMessage(id, message('one'));
  store().addMessage(id, message('two'));
  expect(store().messages.map((m) => m.content)).toEqual(['one', 'two']);
  expect(warned).toHaveBeenCalledTimes(1);

  // Once there is room again, everything is saved.
  full = false;
  store().addMessage(id, message('three'));
  const stored = JSON.parse(saved.get('openjarvis-conversations')!);
  expect(stored.conversations[id].messages).toHaveLength(3);
});

it('names a photo question by when it was asked', async () => {
  const { useAppStore } = await import('./store');
  const id = useAppStore.getState().createConversation();
  useAppStore
    .getState()
    .addMessage(id, message('Please help me with the question in this image.'));
  expect(useAppStore.getState().conversations[0].title).toMatch(/^Photo question, /);
});
