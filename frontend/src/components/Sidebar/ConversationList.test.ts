import { expect, it, vi } from 'vitest';

vi.mock('../../lib/store', () => ({ useAppStore: vi.fn() }));
import { matchesSearch } from './ConversationList';
import type { ChatMessage } from '../../types';

const chat = {
  title: 'Photo question, 25 Dec',
  messages: [{ content: 'A block on a rough incline' }, { content: '\u0918\u0930\u094d\u0937\u0923 = friction' }] as ChatMessage[],
};

it('finds words inside the messages, in any order and language', () => {
  expect(matchesSearch(chat, 'INCLINE block')).toBe(true);
  expect(matchesSearch(chat, '\u0918\u0930\u094d\u0937\u0923')).toBe(true);
  expect(matchesSearch(chat, 'photo friction')).toBe(true);
  expect(matchesSearch(chat, 'incline magnet')).toBe(false);
});
