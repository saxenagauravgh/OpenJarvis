import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

class MemoryStorage {
  private m = new Map<string, string>();
  getItem(k: string) { return this.m.get(k) ?? null; }
  setItem(k: string, v: string) { this.m.set(k, String(v)); }
  removeItem(k: string) { this.m.delete(k); }
}

let calls: { url: string; init: RequestInit }[];
let reply: (url: string, init: RequestInit) => Response;

beforeEach(() => {
  vi.resetModules();
  calls = [];
  vi.stubGlobal('localStorage', new MemoryStorage());
  vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return reply(url, init);
  }));
});
afterEach(() => vi.unstubAllGlobals());

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } });

describe('assistants client', () => {
  it('lists assistants through the central helper with the API key', async () => {
    localStorage.setItem('openjarvis-settings', JSON.stringify({ apiKey: 'k1' }));
    reply = () => json({ active: 'jee-tutor', items: [] });
    const { listAssistants } = await import('./assistants');
    expect(await listAssistants()).toEqual({ active: 'jee-tutor', items: [] });
    expect(calls[0].url).toBe('/v1/assistants');
    expect((calls[0].init.headers as Record<string, string>).Authorization).toBe('Bearer k1');
  });

  it('sends the age confirmation with draft, test and revise', async () => {
    reply = () => json({ draft: {}, results: [], soul: '' });
    const { draftAssistant, testAssistant, reviseAssistant } = await import('./assistants');
    await draftAssistant('help', ['en']);
    await testAssistant('a b');
    await reviseAssistant('x', 'shorter');
    expect(JSON.parse(calls[0].init.body as string)).toEqual({
      request: 'help', languages: ['en'], adultConfirmed: true,
    });
    expect(calls[1].url).toBe('/v1/assistants/a%20b/test');
    expect(JSON.parse(calls[1].init.body as string)).toEqual({ adultConfirmed: true });
    expect(JSON.parse(calls[2].init.body as string)).toEqual({ feedback: 'shorter', adultConfirmed: true });
  });

  it('turns failures into typed errors', async () => {
    const { activateAssistant, deleteAssistant } = await import('./assistants');
    reply = () => json({ detail: { code: 'age_unconfirmed', message: 'no' } }, 403);
    await expect(activateAssistant('x')).rejects.toMatchObject({ kind: 'age' });
    reply = () => json({ detail: { code: 'busy', message: 'wait' } }, 429);
    await expect(activateAssistant('x')).rejects.toMatchObject({ kind: 'busy', status: 429 });
    reply = () => json({ detail: { code: 'x', message: 'down' } }, 503);
    await expect(activateAssistant('x')).rejects.toMatchObject({ kind: 'busy' });
    reply = () => { throw new Error('offline'); };
    await expect(activateAssistant('x')).rejects.toMatchObject({ kind: 'network' });
    reply = () => new Response(null, { status: 204 });
    await expect(deleteAssistant('x')).resolves.toBeUndefined();
  });
});

describe('capabilities', () => {
  it('follows the assistant features', async () => {
    const { capabilities, TUTOR_FIXTURE, CUSTOM_FIXTURE } = await import('./assistants');
    expect(capabilities(TUTOR_FIXTURE)).toEqual({ webPills: true, expertTeam: true, studyMaterial: true });
    expect(capabilities(CUSTOM_FIXTURE)).toEqual({ webPills: false, expertTeam: false, studyMaterial: false });
    expect(capabilities(null).webPills).toBe(true);
  });
});

describe('assistant store', () => {
  it('takes the active id from the server and activates through the API', async () => {
    const { useAppStore } = await import('./store');
    const { TUTOR_FIXTURE, CUSTOM_FIXTURE } = await import('./assistants');
    reply = (url) =>
      url.endsWith('/activate') ? json({ active: 'cook' }) : json({ active: 'jee-tutor', items: [TUTOR_FIXTURE, CUSTOM_FIXTURE] });
    await useAppStore.getState().refreshAssistants();
    expect(useAppStore.getState().assistants).toHaveLength(2);
    expect(useAppStore.getState().activeAssistantId).toBe('jee-tutor');
    await useAppStore.getState().activateAssistant('cook');
    expect(useAppStore.getState().activeAssistantId).toBe('cook');
    expect(calls[calls.length - 1].url).toBe('/v1/assistants/cook/activate');
  });

  it('keeps the previous list when refreshing fails, and the old id when activation fails', async () => {
    const { useAppStore } = await import('./store');
    reply = () => json({ detail: {} }, 500);
    await useAppStore.getState().refreshAssistants();
    expect(useAppStore.getState().activeAssistantId).toBe('jee-tutor');
    await expect(useAppStore.getState().activateAssistant('cook')).rejects.toBeTruthy();
    expect(useAppStore.getState().activeAssistantId).toBe('jee-tutor');
  });
});

describe('assistants client details', () => {
  it('sends trimmed answers only when given', async () => {
    reply = () => json({ draft: {} });
    const { draftAssistant } = await import('./assistants');
    await draftAssistant('help', ['en'], { exam: '  JEE  ', weak_topics: '', hours_per_day: 'x'.repeat(400) });
    const body = JSON.parse(calls[0].init.body as string);
    expect(body.answers).toEqual({ exam: 'JEE', hours_per_day: 'x'.repeat(300) });
  });

  it('says plainly that Jarvis is busy on 429 busy', async () => {
    reply = () => json({ detail: { code: 'busy', message: 'x' } }, 429);
    const { activateAssistant, describeAssistantError } = await import('./assistants');
    const err = await activateAssistant('x').catch((e) => e);
    expect(describeAssistantError(err).message).toBe('Jarvis is busy, try again in a minute.');
  });

  it('offers undo only when history holds a replaced version', async () => {
    const { canUndoFrom } = await import('./assistants');
    expect(canUndoFrom({ history: [] })).toBe(false);
    expect(canUndoFrom({ history: [{ version: 1 }] })).toBe(true);
    expect(canUndoFrom(undefined)).toBe(false);
  });
});
