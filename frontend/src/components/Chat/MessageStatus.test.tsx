import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';

vi.mock('../../lib/store', () => ({ useAppStore: { getState: () => ({}) } }));
import { MessageError, MessageNotices } from './MessageStatus';

const notice = (code: string) =>
  renderToStaticMarkup(<MessageNotices notices={[{ code, message: 'Text' }]} />);

it('offers to fix the key only when the key is the problem', () => {
  expect(notice('fallback_key')).toContain('Fix key');
  expect(notice('fallback_local')).not.toContain('Fix key');
  const error = (code: string) =>
    renderToStaticMarkup(<MessageError error={{ code, message: 'x', retryable: false }} />);
  expect(error('bad_key')).toContain('Fix key');
  expect(error('busy')).not.toContain('Fix key');
});

it('sets the helpline apart from ordinary notices', () => {
  expect(notice('support')).toContain('role="alert"');
  expect(notice('fallback_local')).toContain('role="status"');
});
