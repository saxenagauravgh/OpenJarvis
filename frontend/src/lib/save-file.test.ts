import { afterEach, describe, expect, it, vi } from 'vitest';
import type { ChatMessage } from '../types';
import { answerBefore, answersOf, canSaveFiles, titleFor } from './save-file';

const message = (id: string, role: ChatMessage['role'], content: string): ChatMessage => ({
  id,
  role,
  content,
  timestamp: 0,
});
const LONG = 'Force is mass times acceleration. '.repeat(10);

describe('titleFor', () => {
  const title = (asked: string, answer: string) =>
    titleFor([message('q', 'user', asked), message('a', 'assistant', answer)], 'a');

  it('is the first heading of the answer', () => {
    expect(title('make a handout', 'Here:\n\n## **Laws of motion**\nText')).toBe('Laws of motion');
  });
  it('is the question when there is no heading', () => {
    expect(title('What is  $F = ma$?', 'A law.')).toBe('What is F = ma?');
  });
  it('is never empty', () => {
    expect(title('$$', 'x')).toBe('Notes from Jarvis');
    expect(titleFor([], 'a')).toBe('Notes from Jarvis');
  });
});

describe('answersOf', () => {
  it('has every answer with its question, but not the talk about saving', () => {
    const offer = message('4', 'assistant', 'Press Save as Word to keep my last answer.');
    offer.actions = [
      { setting: 'save_answer', value: 'previous', status: 'applied', path: '/x', label: 'x' },
    ];
    const handout = message('6', 'assistant', LONG);
    handout.actions = [{ ...offer.actions[0], value: 'this' } as never];
    const chat = [
      message('1', 'user', 'What is force?'),
      message('2', 'assistant', LONG),
      message('3', 'user', 'save it'),
      offer,
      message('5', 'user', 'now a handout on it'),
      handout,
    ];
    expect(answersOf(chat)).toEqual([
      { messageId: '2', question: 'What is force?' },
      { messageId: '6', question: 'now a handout on it' },
    ]);
  });
});

describe('answerBefore', () => {
  it('skips short replies between the answer and the request', () => {
    const chat = [
      message('1', 'assistant', LONG),
      message('2', 'user', 'thanks'),
      message('3', 'assistant', 'You are welcome.'),
      message('4', 'user', 'save it'),
      message('5', 'assistant', 'Press Save.'),
    ];
    expect(answerBefore(chat, '5')).toBe('1');
  });
  it('takes a short formula, and never the message that made another offer', () => {
    const offer = { ...message('4', 'assistant', 'Press Save to keep my last answer as a PDF, please.') };
    offer.actions = [
      { setting: 'save_answer', value: 'previous', status: 'proposed', path: '/x', label: 'x' },
    ];
    const chat = [
      message('1', 'assistant', LONG),
      message('2', 'user', 'and energy?'),
      message('3', 'assistant', '$E = mc^2$'),
      offer,
      message('5', 'assistant', 'Press Save.'),
    ];
    expect(answerBefore(chat, '5')).toBe('3');
  });
  it('takes a short answer when there is nothing else, and never a later one', () => {
    const chat = [
      message('1', 'assistant', 'The newton.'),
      message('2', 'assistant', 'Press Save.'),
      message('3', 'assistant', LONG),
    ];
    expect(answerBefore(chat, '2')).toBe('1');
    expect(answerBefore(chat, '1')).toBeUndefined();
  });
});

describe('canSaveFiles', () => {
  afterEach(() => vi.unstubAllGlobals());
  it.each([
    [true, 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)', true],
    [true, 'Mozilla/5.0 (Windows NT 10.0)', false],
    [false, 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)', false],
  ])('app %s, %s: %s', (app, userAgent, expected) => {
    vi.stubGlobal('window', app ? { __TAURI_INTERNALS__: {} } : {});
    vi.stubGlobal('navigator', { userAgent });
    expect(canSaveFiles()).toBe(expected);
  });
});
