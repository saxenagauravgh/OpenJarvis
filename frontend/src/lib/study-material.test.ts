import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiFetch = vi.fn();
vi.mock('./api', () => ({ apiFetch: (...a: unknown[]) => apiFetch(...a) }));
vi.mock('./store', () => ({ useAppStore: { getState: () => ({ adultConfirmed: true }) } }));

import { mergeStudySources, pageLabel, safeStudySources } from './chat/web';
import {
  bySubject,
  deleteStudyMaterial,
  describeDocument,
  draftWebNote,
  howLongAgo,
  listStudyMaterial,
  replaceStudyMaterial,
  undoWebNote,
  type StudyDocument,
} from './study-material';

const book: StudyDocument = {
  id: 'a/b',
  title: 'HC Verma.pdf',
  type: 'pdf',
  passages: 9,
  pages: 212,
  added: '2026-12-25T10:00:00Z',
  subject: 'physics',
  origin: 'upload',
  path: '',
  note: '',
  versions: 0,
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

describe('whose material, and where it is from', () => {
  it('asks for the files of one assistant', async () => {
    apiFetch.mockResolvedValue(reply({ files: [book] }));
    await listStudyMaterial();
    await listStudyMaterial('my cook');
    expect(apiFetch.mock.calls.map((call) => call[0])).toEqual([
      '/v1/connectors/upload/files',
      '/v1/connectors/upload/files?assistant=my%20cook',
    ]);
  });

  it('groups documents by subject and leaves out empty ones', () => {
    const list = [
      { ...book, id: '1', subject: '' },
      { ...book, id: '2', subject: 'mathematics' },
      { ...book, id: '3', subject: 'physics' },
    ];
    expect(bySubject(list).map((s) => [s.name, s.documents.map((d) => d.id)])).toEqual([
      ['Physics', ['3']],
      ['Maths', ['2']],
      ['Other', ['1']],
    ]);
  });

  it('says where a document is from', () => {
    expect(describeDocument({ ...book, origin: 'folder' })).toContain('from your folder');
    expect(describeDocument({ ...book, origin: 'note', pages: null })).toBe(
      'added 25 Dec 2026, from the web',
    );
  });

  it('says how long ago the folder was checked', () => {
    const now = Date.parse('2026-12-25T10:00:00Z');
    expect(howLongAgo('2026-12-25T09:59:40Z', now)).toBe('just now');
    expect(howLongAgo('2026-12-25T09:59:00Z', now)).toBe('1 minute ago');
    expect(howLongAgo('2026-12-25T07:30:00Z', now)).toBe('2 hours ago');
    expect(howLongAgo('2026-12-20T07:30:00Z', now)).toBe('on 20 Dec');
    expect(howLongAgo('', now)).toBe('');
  });

  it('confirms the age for a web draft, and knows when a note is gone', async () => {
    apiFetch.mockResolvedValue(reply({ note: null }));
    await draftWebNote('', 'optics');
    expect(JSON.parse(apiFetch.mock.calls[0][1].body)).toMatchObject({ adultConfirmed: true });
    expect(await undoWebNote('x')).toBeNull();
  });
});
