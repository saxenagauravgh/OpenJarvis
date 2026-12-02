import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const invoke = vi.fn();
vi.mock('@tauri-apps/api/core', () => ({ invoke: (...a: unknown[]) => invoke(...a) }));

function memoryStorage() {
  const m = new Map<string, string>();
  return {
    getItem: (k: string) => (m.has(k) ? m.get(k)! : null),
    setItem: (k: string, v: string) => void m.set(k, v),
    removeItem: (k: string) => void m.delete(k),
  };
}

describe('local-key', () => {
  beforeEach(() => {
    invoke.mockReset();
    vi.stubGlobal('localStorage', memoryStorage());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('does nothing outside Tauri', async () => {
    vi.stubGlobal('window', {});
    const { initLocalApiKey } = await import('./local-key');
    await initLocalApiKey();
    expect(invoke).not.toHaveBeenCalled();
    expect(localStorage.getItem('openjarvis-settings')).toBeNull();
  });

  it('merges the key into existing settings', async () => {
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    localStorage.setItem('openjarvis-settings', JSON.stringify({ theme: 'light', apiUrl: 'http://x' }));
    invoke.mockResolvedValue('abc123');
    const { initLocalApiKey } = await import('./local-key');
    await initLocalApiKey();
    expect(invoke).toHaveBeenCalledWith('get_local_api_key');
    expect(JSON.parse(localStorage.getItem('openjarvis-settings')!)).toEqual({
      theme: 'light', apiUrl: 'http://x', apiKey: 'abc123',
    });
  });

  it('replaces corrupt settings with just the key', async () => {
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    localStorage.setItem('openjarvis-settings', '{not json');
    invoke.mockResolvedValue('k');
    const { initLocalApiKey } = await import('./local-key');
    await initLocalApiKey();
    expect(JSON.parse(localStorage.getItem('openjarvis-settings')!)).toEqual({ apiKey: 'k' });
  });

  it('resolves without throwing when the command fails', async () => {
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    invoke.mockRejectedValue(new Error('no such command'));
    const { initLocalApiKey } = await import('./local-key');
    await expect(initLocalApiKey()).resolves.toBeUndefined();
    expect(localStorage.getItem('openjarvis-settings')).toBeNull();
  });

  it('gives up after the timeout', async () => {
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    invoke.mockReturnValue(new Promise(() => {}));
    const { initLocalApiKey } = await import('./local-key');
    await expect(initLocalApiKey(10)).resolves.toBeUndefined();
  });
});
