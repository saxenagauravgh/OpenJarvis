import { expect, it } from 'vitest';
import { chatsIn } from './chat-backup';

const chat = { id: 'a', title: 'Optics', messages: [], createdAt: 1, updatedAt: 1, model: 'm' };

it('reads a file made by Export and a daily copy', () => {
  const exported = { version: 1, conversations: { a: chat }, activeId: 'a' };
  expect(chatsIn(JSON.stringify(exported))).toEqual([chat]);
  expect(chatsIn(JSON.stringify({ version: 1, chats: [chat] }))).toEqual([chat]);
});

it.each(['', '{', '[]', 'null', '{"version":1}', '{"chats":[{"id":"a"}]}', '{"chats":{"a":1}}'])(
  'refuses a file without chats: %s',
  (text) => {
    expect(() => chatsIn(text)).toThrow('no Jarvis chats');
  },
);
