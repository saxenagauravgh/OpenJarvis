import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

// Regression: every call in connectors-api.ts must go through apiFetch()
// (not a bare fetch()) so the Bearer auth header is attached when
// OPENJARVIS_API_KEY is set. Direct fetch() calls silently 401 against an
// authenticated server -- the same bug class #266 fixed in api.ts, which
// this file was missed by. Confirmed live: with a real server + API key
// configured, /v1/connectors 401'd from the browser while every other
// endpoint (which already went through apiFetch) worked.

const SETTINGS_KEY = 'openjarvis-settings';
const fetchMock = vi.fn<typeof fetch>();

// Minimal in-memory localStorage stub so the helpers can run under node
// (no jsdom dependency) -- mirrors api.auth.test.ts.
class MemoryStorage {
  private store = new Map<string, string>();
  getItem(k: string): string | null {
    return this.store.has(k) ? (this.store.get(k) as string) : null;
  }
  setItem(k: string, v: string): void {
    this.store.set(k, String(v));
  }
  removeItem(k: string): void {
    this.store.delete(k);
  }
  clear(): void {
    this.store.clear();
  }
}

beforeEach(() => {
  vi.resetModules();
  vi.stubEnv('VITE_SUPABASE_ANON_KEY', 'test-anon-key');
  fetchMock.mockReset();
  globalThis.fetch = fetchMock;
  (globalThis as unknown as { localStorage: MemoryStorage }).localStorage =
    new MemoryStorage();
  localStorage.setItem(
    SETTINGS_KEY,
    JSON.stringify({ apiKey: 'sk-local-123' }),
  );
});

afterEach(() => {
  vi.unstubAllEnvs();
  (globalThis as unknown as { localStorage?: MemoryStorage }).localStorage =
    undefined;
});

async function freshConnectorsApi() {
  // Re-import to pick up the current localStorage stub.
  return await import('./connectors-api');
}

function okJson(body: unknown = {}): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  });
}

function authHeaderSent(): string | undefined {
  const [, init] = fetchMock.mock.calls[0] as [string, RequestInit?];
  const headers = init?.headers as Record<string, string> | undefined;
  return headers?.Authorization;
}

describe('connectors-api sends the Bearer auth header', () => {
  it('listConnectors', async () => {
    fetchMock.mockResolvedValue(okJson({ connectors: [] }));
    const { listConnectors } = await freshConnectorsApi();
    await listConnectors();
    expect(authHeaderSent()).toBe('Bearer sk-local-123');
  });

  it('getConnector', async () => {
    fetchMock.mockResolvedValue(okJson({}));
    const { getConnector } = await freshConnectorsApi();
    await getConnector('gmail');
    expect(authHeaderSent()).toBe('Bearer sk-local-123');
  });

  it('connectSource', async () => {
    fetchMock.mockResolvedValue(okJson({}));
    const { connectSource } = await freshConnectorsApi();
    await connectSource('gmail', {});
    expect(authHeaderSent()).toBe('Bearer sk-local-123');
  });

  it('disconnectSource', async () => {
    fetchMock.mockResolvedValue(okJson({}));
    const { disconnectSource } = await freshConnectorsApi();
    await disconnectSource('gmail');
    expect(authHeaderSent()).toBe('Bearer sk-local-123');
  });

  it('disconnectSource surfaces a 409 with its actionable backend detail', async () => {
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: "Sync for 'gmail' is still stopping; indexed content was not purged",
        }),
        {
          status: 409,
          headers: { 'Content-Type': 'application/json' },
        },
      ),
    );
    const { ConnectorApiError, disconnectSource } = await freshConnectorsApi();

    await expect(disconnectSource('gmail')).rejects.toEqual(
      expect.objectContaining({
        name: ConnectorApiError.name,
        status: 409,
        message: expect.stringContaining('still stopping'),
      }),
    );
  });

  it('keeps a pending disconnect active and retries until cleanup succeeds', async () => {
    fetchMock
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: 'Sync is still stopping' }), {
          status: 409,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(okJson({ status: 'disconnected' }));
    const onPending = vi.fn();
    const { disconnectSourceUntilComplete } = await freshConnectorsApi();

    await disconnectSourceUntilComplete('gmail', {
      retryDelayMs: 0,
      onPending,
    });

    expect(onPending).toHaveBeenCalledOnce();
    expect(onPending).toHaveBeenCalledWith('Sync is still stopping');
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('getSyncStatus', async () => {
    fetchMock.mockResolvedValue(okJson({}));
    const { getSyncStatus } = await freshConnectorsApi();
    await getSyncStatus('gmail');
    expect(authHeaderSent()).toBe('Bearer sk-local-123');
  });

  it('triggerSync', async () => {
    fetchMock.mockResolvedValue(okJson({}));
    const { triggerSync } = await freshConnectorsApi();
    await triggerSync('gmail');
    expect(authHeaderSent()).toBe('Bearer sk-local-123');
  });

  it('OAuth asks the server for the sign-in address (authenticated) and opens it', async () => {
    vi.useFakeTimers();
    const open = vi.fn();
    vi.stubGlobal('window', { open });
    try {
      fetchMock
        .mockResolvedValueOnce(okJson({ url: 'https://accounts.example.com/auth?x=1' }))
        .mockResolvedValueOnce(okJson({ connected: false }))
        .mockResolvedValueOnce(okJson({ connected: true }));
      const { startServerOAuth } = await freshConnectorsApi();

      let resolved = false;
      const flow = startServerOAuth('spotify').then(() => {
        resolved = true;
      });
      await vi.advanceTimersByTimeAsync(2000);
      expect(resolved).toBe(false);
      await vi.advanceTimersByTimeAsync(2000);
      await flow;

      expect(resolved).toBe(true);
      const [beginUrl, beginInit] = fetchMock.mock.calls[0];
      expect(String(beginUrl)).toContain('/v1/connectors/spotify/oauth/begin');
      expect((beginInit as RequestInit).method).toBe('POST');
      expect(((beginInit as RequestInit).headers as Record<string, string>).Authorization).toBe(
        'Bearer sk-local-123',
      );
      expect(open).toHaveBeenCalledOnce();
      expect(open.mock.calls[0][0]).toBe('https://accounts.example.com/auth?x=1');
    } finally {
      vi.useRealTimers();
      vi.unstubAllGlobals();
    }
  });

  it('OAuth rejects http:// URLs and opens nothing', async () => {
    const open = vi.fn();
    vi.stubGlobal('window', { open });
    try {
      fetchMock.mockResolvedValueOnce(okJson({ url: 'http://example.com/auth' }));
      const { startServerOAuth } = await freshConnectorsApi();
      await expect(startServerOAuth('spotify')).rejects.toThrow('Could not start sign-in');
      expect(open).not.toHaveBeenCalled();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('OAuth shows a plain error and opens nothing when begin fails', async () => {
    const open = vi.fn();
    vi.stubGlobal('window', { open });
    try {
      fetchMock.mockResolvedValueOnce(new Response('no', { status: 500 }));
      const { startServerOAuth } = await freshConnectorsApi();
      await expect(startServerOAuth('spotify')).rejects.toThrow('Could not start sign-in');
      expect(open).not.toHaveBeenCalled();
      fetchMock.mockResolvedValueOnce(okJson({ url: 'javascript:alert(1)' }));
      await expect(startServerOAuth('spotify')).rejects.toThrow('Could not start sign-in');
      expect(open).not.toHaveBeenCalled();
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
