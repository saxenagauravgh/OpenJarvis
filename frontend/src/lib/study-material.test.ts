import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiFetch = vi.fn();
vi.mock('./api', () => ({ apiFetch: (...a: unknown[]) => apiFetch(...a) }));
vi.mock('./store', () => ({ useAppStore: { getState: () => ({ adultConfirmed: true }) } }));

import { mergeStudySources, pageLabel, safeStudySources } from './chat/web';
import {
  deleteStudyMaterial,
  describeDocument,
  replaceStudyMaterial,
  type StudyDocument,
} from './study-material';

const book: StudyDocument = {
  id: 'a/b',
  title: 'HC Verma.pdf',
  type: 'pdf',
  passages: 9,
  pages: 212,
  added: '2026-12-25T10:00:00Z',
};
const reply = (body: unknown, ok = true) => ({ ok, json: async () => body });

beforeEach(() => apiFetch.mockReset());

describe('the books shown under an answer', () => {
  it('keeps only what can be shown', () => {
    expect(safeStudySources('x')).toEqual([]);
    expect(
      safeStudySources([
        { title: ' HC\nVerma ', pages: [3, 1, 'x', -2, 1.5, 3] },
        { title: '' },
        null,
        { title: 'Notes' },
      ]),
    ).toEqual([
      { title: 'HC Verma', pages: [1, 3] },
      { title: 'Notes', pages: [] },
    ]);
  });

  it('joins the pages of one book', () => {
    const one = [{ title: 'A', pages: [4] }];
    expect(mergeStudySources(one, [{ title: 'A', pages: [3] }])).toEqual([
      { title: 'A', pages: [3, 4] },
    ]);
  });

  it('writes pages the way a book does', () => {
    expect(pageLabel([212])).toBe('p. 212');
    expect(pageLabel([3, 4, 5, 9])).toBe('pp. 3-5, 9');
    expect(pageLabel([])).toBe('');
  });
});

describe('managing documents', () => {
  it('describes a document', () => {
    expect(describeDocument(book)).toBe('212 pages, added 25 Dec 2026');
    expect(describeDocument({ ...book, pages: null })).toBe('added 25 Dec 2026');
  });

  it('replaces one document, and says when nothing was replaced', async () => {
    const file = new File(['x'], 'new.pdf');
    apiFetch.mockResolvedValue(reply({ chunks_added: 3 }));
    expect(await replaceStudyMaterial(book, file)).toBe('');
    const form = apiFetch.mock.calls[0][1].body as FormData;
    expect(form.get('replaces')).toBe('a/b');
    expect(form.get('adultConfirmed')).toBe('true');

    apiFetch.mockResolvedValue(reply({ chunks_added: 0, warning: 'No text could be read' }));
    await expect(replaceStudyMaterial(book, file)).rejects.toThrow('No text could be read');
  });

  it('shows why a delete failed', async () => {
    apiFetch.mockResolvedValue(reply({ detail: 'That file is not here any more.' }, false));
    await expect(deleteStudyMaterial('a/b')).rejects.toThrow('not here any more');
    expect(apiFetch.mock.calls[0][0]).toContain('a%2Fb');
  });
});
