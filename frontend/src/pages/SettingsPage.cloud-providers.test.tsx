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

describe('API keys without Developer mode', () => {
  it('offers the Gemini key first and the optional services after it', async () => {
    const html = await render(false);

    expect(html).toContain('API keys');
    const places = ['Google Gemini key', 'Change or test', 'Other services (optional)', 'OpenAI', 'Anthropic', 'OpenRouter'];
    const found = places.map((text) => html.indexOf(text));
    expect(found).not.toContain(-1);
    expect(found).toEqual([...found].sort((a, b) => a - b));
    for (const name of ['OpenAI', 'Anthropic', 'OpenRouter']) {
      const input = html.match(new RegExp(`<input[^>]*aria-label="${name} key"[^>]*>`))?.[0];
      expect(input).toContain('type="password"');
      expect(input).not.toContain('disabled');
    }
  });

  it('says whether a key is saved only when that is known', async () => {
    vi.stubGlobal('localStorage', { getItem: () => null });
    vi.stubGlobal('window', {});
    const { KeyState } = await import('./SettingsPage');
    expect(renderToStaticMarkup(<KeyState saved />)).toContain('Saved');
    expect(renderToStaticMarkup(<KeyState saved={false} />)).toContain('No key found');
    expect(renderToStaticMarkup(<KeyState saved={null} />)).toBe('');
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
