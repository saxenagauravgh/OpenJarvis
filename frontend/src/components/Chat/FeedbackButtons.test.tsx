import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const sendFeedback = vi.fn();
const patchMessage = vi.fn();
const toastError = vi.fn();

vi.mock('../../lib/api', () => ({ sendFeedback: (...a: unknown[]) => sendFeedback(...a) }));
vi.mock('../../lib/store', () => ({
  useAppStore: { getState: () => ({ patchMessage, activeId: 'c1' }) },
}));
vi.mock('sonner', () => ({ toast: { error: (...a: unknown[]) => toastError(...a) } }));

import { FeedbackButtons, canRate, chooseRating } from './FeedbackButtons';
import type { ChatMessage } from '../../types';

const msg = (extra: Partial<ChatMessage> = {}) =>
  ({
    id: 'm1',
    role: 'assistant',
    content: 'Answer',
    timestamp: 0,
    traceId: 't1',
    ...extra,
  }) as ChatMessage;
const html = (m: ChatMessage) => renderToStaticMarkup(<FeedbackButtons message={m} />);

beforeEach(() => {
  sendFeedback.mockReset();
  patchMessage.mockReset();
  toastError.mockReset();
});

describe('FeedbackButtons rendering', () => {
  it('shows labelled, unpressed buttons for a finished answer', () => {
    const out = html(msg());
    expect(out).toContain('aria-label="This answer was helpful"');
    expect(out).toContain('aria-label="This answer was not helpful"');
    expect(out).toContain('aria-pressed="false"');
    expect(out).toContain('type="button"');
  });

  it('shows them for a Talk answer that was kept', () => {
    expect(html(msg({ live: true }))).toContain('This answer was not helpful');
    // Speaking over an answer is the usual way on to the next question.
    expect(canRate(msg({ live: true, stopped: true }))).toBe(true);
  });

  it('marks the chosen rating as pressed', () => {
    const out = html(msg({ rating: 'down' }));
    expect(out.match(/aria-pressed="true"/g)).toHaveLength(1);
    expect(out.indexOf('aria-pressed="true"')).toBeGreaterThan(out.indexOf('was helpful'));
  });

  it.each([
    ['no trace id', { traceId: undefined }],
    ['Talk before the answer is kept', { live: true, traceId: undefined }],
    ['failed reply', { error: { code: 'x', message: 'y', retryable: true } }],
    ['stopped reply', { stopped: true }],
    ['empty reply', { content: '' }],
    ['user message', { role: 'user' as const }],
  ])('renders nothing for %s', (_n, extra) => {
    const m = msg(extra as Partial<ChatMessage>);
    expect(canRate(m)).toBe(false);
    expect(html(m)).toBe('');
  });

  it('is hidden from print output', () => {
    expect(html(msg())).toContain('data-no-print');
  });
});

describe('chooseRating', () => {
  it('sends 1 for up and 0 for down and shows the choice at once', async () => {
    sendFeedback.mockResolvedValue(undefined);
    await chooseRating('c1', 'm1', 't1', 'up');
    expect(sendFeedback).toHaveBeenLastCalledWith('t1', 1);
    expect(patchMessage).toHaveBeenCalledWith('c1', 'm1', { rating: 'up' });
    await chooseRating('c1', 'm1', 't1', 'down', 'up');
    expect(sendFeedback).toHaveBeenLastCalledWith('t1', 0);
  });

  it('does nothing when the same rating is chosen again', async () => {
    await chooseRating('c1', 'm1', 't1', 'up', 'up');
    expect(sendFeedback).not.toHaveBeenCalled();
    expect(patchMessage).not.toHaveBeenCalled();
  });

  it('puts the previous rating back and says so when the server refuses', async () => {
    sendFeedback.mockRejectedValue(new Error('nope'));
    await chooseRating('c1', 'm1', 't1', 'down', 'up');
    expect(patchMessage).toHaveBeenNthCalledWith(1, 'c1', 'm1', { rating: 'down' });
    expect(patchMessage).toHaveBeenNthCalledWith(2, 'c1', 'm1', { rating: 'up' });
    expect(toastError).toHaveBeenCalledOnce();
  });
});
