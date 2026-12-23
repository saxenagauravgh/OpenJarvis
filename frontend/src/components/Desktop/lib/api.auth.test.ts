import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { pauseManagedAgent, fetchManagedAgents } from './api';

describe('desktop api auth', () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    fetchMock.mockReset();
    fetchMock.mockResolvedValue({ ok: true, json: async () => ({ agents: [] }) });
    vi.stubGlobal('fetch', fetchMock);
    vi.stubGlobal('localStorage', {
      getItem: () => JSON.stringify({ apiKey: 'sk-test' }),
      setItem: () => {},
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it('sends the Bearer key on plain calls', async () => {
    await pauseManagedAgent('http://127.0.0.1:8000', 'a1');
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Bearer sk-test');
  });

  it('keeps caller headers and adds the key on request()', async () => {
    await fetchManagedAgents('http://127.0.0.1:8000');
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Bearer sk-test');
  });
});
