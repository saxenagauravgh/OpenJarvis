import { expect, it } from 'vitest';
import type { ChatMessage } from '../../types';
import { followUps } from './follow-ups';

const asked = (extra: Partial<ChatMessage> = {}): ChatMessage => ({
  id: 'q',
  role: 'user',
  content: 'Solve this',
  timestamp: 0,
  ...extra,
});
const reply = (content: string, extra: Partial<ChatMessage> = {}): ChatMessage => ({
  id: 'a',
  role: 'assistant',
  content,
  timestamp: 0,
  finishReason: 'stop',
  ...extra,
});
const labels = (question: ChatMessage | undefined, answer: ChatMessage) =>
  followUps(question, answer).map((item) => item.label);

it('offers practice after a worked problem', () => {
  const both = ['Check my working', 'Give me a similar one'];
  expect(labels(asked(), reply('So $v = 3$.'))).toEqual(both);
  expect(labels(asked(), reply('\\(x\\) is 2'))).toEqual(both);
  expect(labels(asked({ files: [{ id: '1' } as never] }), reply('It is 4.'))).toEqual(both);
});

it('offers the next step after a hint', () => {
  const items = followUps(
    asked({ choices: { web: false, team: false, hint: true } }),
    reply('Which law links them?'),
  );
  expect(items.map((item) => item.label)).toEqual([
    'Another hint',
    'Check my working',
    'Show the full solution',
  ]);
  expect(items[0].hint).toBe(true);
  expect(items[2].hint).toBeUndefined();
});

it('stays quiet where it would not help', () => {
  const maths = 'So $v = 3$.';
  expect(labels(asked(), reply('Hello! What shall we do?'))).toEqual([]);
  expect(labels(undefined, reply(maths))).toEqual([]);
  expect(labels(asked(), reply(maths, { finishReason: 'length' }))).toEqual([]);
  expect(labels(asked(), reply(maths, { stopped: true }))).toEqual([]);
  const error = { code: 'busy', message: '', retryable: true };
  expect(labels(asked(), reply(maths, { error }))).toEqual([]);
});

it('never follows a helpline message with homework', () => {
  const notices = [{ code: 'support', message: 'Tele MANAS 14416' }];
  const hinted = asked({ choices: { web: false, team: false, hint: true } });
  expect(labels(hinted, reply('Please talk to someone. $x$', { notices }))).toEqual([]);
});
