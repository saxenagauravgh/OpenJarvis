import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiFetch = vi.fn();
const saveCloudKey = vi.fn();
const getCloudKeyStatus = vi.fn();
vi.mock('../lib/api', () => ({
  apiFetch: (...a: unknown[]) => apiFetch(...a),
  saveCloudKey: (...a: unknown[]) => saveCloudKey(...a),
  getCloudKeyStatus: () => getCloudKeyStatus(),
  isTauri: () => true,
}));
vi.mock('../lib/store', () => ({ useAppStore: vi.fn() }));

import { GeminiKeyDialogView } from './GeminiKeyDialog';
import { hasGeminiKey, saveAndCheckGeminiKey } from '../lib/gemini-key';

const reply = (body: unknown, ok = true) => ({ ok, json: async () => body });
const view = (props: Partial<Parameters<typeof GeminiKeyDialogView>[0]> = {}) =>
  renderToStaticMarkup(
    <GeminiKeyDialogView
      hasKey={false}
      value=""
      busy={false}
      result={null}
      onChange={() => {}}
      onSubmit={() => {}}
      onClose={() => {}}
      {...props}
    />,
  );

beforeEach(() => {
  vi.resetAllMocks();
  vi.stubGlobal('window', { dispatchEvent: vi.fn() });
});

describe('the key window', () => {
  it('says where to get a key and hides what is typed', () => {
    const html = view();
    expect(html).toContain('aistudio.google.com/apikey');
    expect(html).toContain('type="password"');
    expect(html).toContain('Save and test');
  });

  it('can test a key that is already saved', () => {
    expect(view({ hasKey: true })).toContain('Test the saved key');
  });

  it('shows why a key failed, and when it works', () => {
    expect(view({ result: { ok: false, message: 'Copy it again' } })).toContain('Copy it again');
    expect(view({ result: { ok: true, message: '' } })).toContain('Your key works');
  });
});

describe('saving a key', () => {
  it('saves the trimmed key, then asks Google', async () => {
    apiFetch.mockResolvedValue(reply({ ok: true }));
    expect(await saveAndCheckGeminiKey('  abc123 \n')).toEqual({ ok: true, message: '' });
    expect(saveCloudKey).toHaveBeenCalledWith('GEMINI_API_KEY', 'abc123');
    // The key goes to secure storage only, never in this request.
    expect(JSON.stringify(apiFetch.mock.calls)).not.toContain('abc123');
  });

  it('refuses something that cannot be a key without saving it', async () => {
    expect((await saveAndCheckGeminiKey('two words')).ok).toBe(false);
    expect(saveCloudKey).not.toHaveBeenCalled();
  });

  it('explains a refused key in plain words', async () => {
    apiFetch.mockResolvedValue(reply({ ok: false, code: 'bad_key', message: 'x' }));
    expect((await saveAndCheckGeminiKey('')).message).toContain('did not accept this key');
    expect(saveCloudKey).not.toHaveBeenCalled();
  });

  it('does not nag when the key status cannot be read', async () => {
    getCloudKeyStatus.mockRejectedValue(new Error('locked'));
    expect(await hasGeminiKey()).toBe(true);
    getCloudKeyStatus.mockResolvedValue({ GEMINI_API_KEY: false });
    expect(await hasGeminiKey()).toBe(false);
  });
});
