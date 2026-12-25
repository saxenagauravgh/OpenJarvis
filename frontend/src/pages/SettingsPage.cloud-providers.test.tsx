import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const render = async (developerMode: boolean) => {
  const saved = JSON.stringify({ developerMode });
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => (key === 'openjarvis-settings' ? saved : null),
  });
  vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
  const { SettingsPage } = await import('./SettingsPage');
  return renderToStaticMarkup(<SettingsPage />);
};

beforeEach(() => vi.resetModules());
afterEach(() => vi.unstubAllGlobals());

describe('desktop cloud provider settings', () => {
  it('offers Atlas Cloud key storage alongside its provider status', async () => {
    const html = await render(true);

    expect(html).toContain('Atlas Cloud');
    const atlasKeyInput = html.match(/<input[^>]*placeholder="Atlas Cloud API key"[^>]*>/)?.[0];
    expect(atlasKeyInput).toBeDefined();
    expect(atlasKeyInput).not.toContain('disabled');
  });
});

describe('settings for a student', () => {
  it('keeps what a student needs and hides the technical settings', async () => {
    const html = await render(false);
    for (const shown of ['Theme', 'AI model', 'Gemini key', 'Talk voice', 'Backups', 'Developer mode']) {
      expect(html).toContain(shown);
    }
    for (const hidden of ['API URL', 'Inference source', 'Temperature', 'Results to inject', 'Tavily', 'Auto-update', 'Atlas Cloud', 'Backend status']) {
      expect(html).not.toContain(hidden);
    }
  });
});
