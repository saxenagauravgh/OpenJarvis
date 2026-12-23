import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const invoke = vi.fn();
vi.mock('@tauri-apps/api/core', () => ({ invoke: (...a: unknown[]) => invoke(...a) }));

const LOCKED = 'The app could not unlock its local server. Quit and reopen OpenJarvis.';

class MemoryStorage {
  private m = new Map<string, string>();
  getItem(k: string) { return this.m.get(k) ?? null; }
  setItem(k: string, v: string) { this.m.set(k, String(v)); }
  removeItem(k: string) { this.m.delete(k); }
}

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } });

describe('local-key', () => {
  beforeEach(() => {
    vi.resetModules();
    invoke.mockReset();
    vi.stubGlobal('localStorage', new MemoryStorage());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('does nothing outside Tauri', async () => {
    vi.stubGlobal('window', {});
    const { initLocalApiKey } = await import('./local-key');
    expect(await initLocalApiKey()).toBeNull();
    expect(invoke).not.toHaveBeenCalled();
  });

  it('keeps the key in memory and never writes the settings blob', async () => {
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    localStorage.setItem('openjarvis-settings', JSON.stringify({ theme: 'light' }));
    invoke.mockResolvedValue('abc123');
    const { initLocalApiKey } = await import('./local-key');
    const { authHeaders } = await import('./api');
    expect(await initLocalApiKey()).toBeNull();
    expect(invoke).toHaveBeenCalledWith('get_local_api_key');
    expect(authHeaders()).toEqual({ Authorization: 'Bearer abc123' });
    expect(JSON.parse(localStorage.getItem('openjarvis-settings')!)).toEqual({ theme: 'light' });
  });

  it('survives a settings change made after the key was stored', async () => {
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    invoke.mockResolvedValue('abc123');
    const { useAppStore } = await import('./store');
    const { initLocalApiKey } = await import('./local-key');
    const { authHeaders } = await import('./api');
    await initLocalApiKey();
    useAppStore.getState().updateSettings({ theme: 'light', webAlways: true });
    useAppStore.getState().updateSettings({ voiceAutoplay: true });
    expect(authHeaders()).toEqual({ Authorization: 'Bearer abc123' });
  });

  it('ignores a stale key left in localStorage by an older version', async () => {
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    localStorage.setItem('openjarvis-settings', JSON.stringify({ apiKey: 'old-stale' }));
    invoke.mockResolvedValue('fresh');
    const { initLocalApiKey } = await import('./local-key');
    const { authHeaders } = await import('./api');
    await initLocalApiKey();
    expect(authHeaders()).toEqual({ Authorization: 'Bearer fresh' });
  });

  it('does not send the stale key either when unlocking failed', async () => {
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    localStorage.setItem('openjarvis-settings', JSON.stringify({ apiKey: 'old-stale' }));
    invoke.mockRejectedValue(new Error('no such command'));
    const { initLocalApiKey } = await import('./local-key');
    const { authHeaders } = await import('./api');
    expect(await initLocalApiKey()).toBe(LOCKED);
    expect(authHeaders()).toEqual({});
  });

  it('still uses a key from Settings for a remote server', async () => {
    vi.stubGlobal('window', {});
    localStorage.setItem(
      'openjarvis-settings',
      JSON.stringify({ apiUrl: 'https://remote.example', apiKey: 'remote-key' }),
    );
    const { setLocalApiKey, authHeaders } = await import('./api');
    expect(authHeaders()).toEqual({ Authorization: 'Bearer remote-key' });
    setLocalApiKey('local-key');
    // The per-launch key is never sent to another computer.
    expect(authHeaders()).toEqual({ Authorization: 'Bearer remote-key' });
  });

  it('reports a failure to unlock', async () => {
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    invoke.mockRejectedValue(new Error('no such command'));
    const { initLocalApiKey } = await import('./local-key');
    expect(await initLocalApiKey()).toBe(LOCKED);
  });

  it('reports a timeout', async () => {
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    invoke.mockReturnValue(new Promise(() => {}));
    const { initLocalApiKey } = await import('./local-key');
    expect(await initLocalApiKey(10)).toBe(LOCKED);
  });

  it('turns a 401 from the local server into the plain message and the banner', async () => {
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    invoke.mockResolvedValue('k');
    const store = await import('./store');
    const { initLocalApiKey } = await import('./local-key');
    await initLocalApiKey();
    vi.stubGlobal('fetch', vi.fn(async () => json({ detail: 'Unauthorized' }, 401)));

    const { listAssistants, describeAssistantError } = await import('./assistants');
    const err = await listAssistants().catch((e) => e);
    expect(describeAssistantError(err).message).toBe(LOCKED);
    expect(store.useAppStore.getState().serverLockedMessage).toBe(LOCKED);

    const { streamTutorChat } = await import('./sse');
    const events = [];
    for await (const e of streamTutorChat({
      model: 'm', messages: [], adultConfirmed: true, webSearch: 'auto', team: false,
    })) events.push(e);
    expect(events).toEqual([{ type: 'error', code: 'locked', message: LOCKED, retryable: false }]);
  });
});
