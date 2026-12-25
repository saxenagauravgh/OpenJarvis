import { beforeEach, expect, it, vi } from 'vitest';

const calls = {
  draftSuggestion: vi.fn(),
  draftWebNote: vi.fn(),
  readWebNote: vi.fn(),
  saveWebNote: vi.fn(),
};
vi.mock('./study-material', () => ({
  draftSuggestion: (...a: unknown[]) => calls.draftSuggestion(...a),
  draftWebNote: (...a: unknown[]) => calls.draftWebNote(...a),
  readWebNote: (...a: unknown[]) => calls.readWebNote(...a),
  saveWebNote: (...a: unknown[]) => calls.saveWebNote(...a),
}));

import { useResearch } from './research';

const draft = { topic: 'zog', title: 'Zog', text: 'x [1] [2]', sources: [], unconfirmed: [] };
const state = () => useResearch.getState();

beforeEach(() => {
  Object.values(calls).forEach((call) => call.mockReset());
  state().open('other');
  state().open('');
});

it('shows a draft and saves it only when asked', async () => {
  calls.draftWebNote.mockResolvedValue(draft);
  state().setTopic('zog');
  await state().search();
  expect(state().draft).toEqual(draft);
  expect(calls.saveWebNote).not.toHaveBeenCalled();
  expect(await state().save()).toBe(true);
  expect(calls.saveWebNote).toHaveBeenCalledWith('', draft, undefined, '');
  expect(state()).toMatchObject({ draft: null, topic: '' });
  expect(state().done).toContain('Zog');
});

it('keeps the draft when saving failed', async () => {
  calls.draftWebNote.mockResolvedValue(draft);
  calls.saveWebNote.mockRejectedValue(new Error('No space'));
  state().setTopic('zog');
  await state().search();
  expect(await state().save()).toBe(false);
  expect(state()).toMatchObject({ draft, error: 'No space', busy: '' });
});

it('replaces a saved note only with its own draft', async () => {
  const earlier = { ...draft, id: 'n1', versions: 1, saved: '' };
  calls.readWebNote.mockResolvedValue(earlier);
  calls.draftWebNote.mockResolvedValue(draft);
  await state().update('n1');
  expect(calls.draftWebNote).toHaveBeenCalledWith('', 'zog', 'n1');
  expect(state().earlier).toEqual(earlier);
  await state().save();
  expect(calls.saveWebNote).toHaveBeenCalledWith('', draft, 'n1', '');
});

it('ignores a draft that arrives after stopping or for another assistant', async () => {
  let arrive = (_: unknown) => {};
  calls.draftWebNote.mockImplementation(() => new Promise((resolve) => (arrive = resolve)));
  state().setTopic('zog');
  let searching = state().search();
  state().discard();
  arrive(draft);
  await searching;
  expect(state()).toMatchObject({ draft: null, busy: '', topic: 'zog' });

  searching = state().search();
  state().open('cook');
  arrive(draft);
  await searching;
  expect(state()).toMatchObject({ draft: null, busy: '', topic: '' });
});

it('proposes a note for an unhelpful answer, and offers to ask again', async () => {
  calls.draftSuggestion.mockResolvedValue({ draft, earlier: null, question: 'Why?' });
  await state().suggest('answer-1');
  expect(calls.draftSuggestion).toHaveBeenCalledWith('', 'answer-1');
  expect(state()).toMatchObject({ draft, topic: 'zog', question: 'Why?', busy: '' });
  expect(calls.saveWebNote).not.toHaveBeenCalled();
  await state().save();
  expect(calls.saveWebNote).toHaveBeenCalledWith('', draft, undefined, 'answer-1');
  expect(state()).toMatchObject({ draft: null, question: 'Why?', suggestion: '' });
  state().setTopic('next');
  expect(state().question).toBe('');
});
