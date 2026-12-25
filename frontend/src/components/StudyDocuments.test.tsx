import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';

vi.mock('../lib/api', () => ({ apiFetch: vi.fn(), isTauri: () => false }));
vi.mock('../lib/store', () => ({ useAppStore: vi.fn() }));
import { StudySourceList } from './Chat/WebProgress';
import type { StudyDocument } from '../lib/study-material';
import { StudyDocumentRow } from './StudyDocuments';
import { DraftWarning, NoteView } from './Study/ResearchTopic';
import { FolderSummary, isReading } from './Study/StudyFolder';
import { SuggestionRow } from './Study/Suggestions';

const nothing = () => {};
const book: StudyDocument = {
  id: '1',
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
const row = (props: Partial<Parameters<typeof StudyDocumentRow>[0]> = {}) =>
  renderToStaticMarkup(
    <StudyDocumentRow
      document={book}
      onRead={nothing}
      onMore={nothing}
      onReplace={nothing}
      onAskDelete={nothing}
      onDelete={nothing}
      onKeep={nothing}
      onUpdate={nothing}
      onUndo={nothing}
      {...props}
    />,
  );

it('lists a book with what can be done with it', () => {
  const html = row();
  for (const text of ['HC Verma.pdf', '212 pages', 'See what Jarvis read', 'Replace', 'Delete']) {
    expect(html).toContain(text);
  }
  expect(html).not.toContain('Remove this');
});

it('asks before removing', () => {
  const html = row({ confirming: true });
  expect(html).toContain('Your own copy of the file is not touched');
  expect(html).toContain('Keep it');
});

it('shows each page number once', () => {
  const passages = [
    { page: 4, text: 'one' },
    { page: 4, text: 'two' },
    { page: 5, text: 'three' },
  ];
  const html = row({ text: { passages, total: 9 } });
  expect(html.match(/Page 4/g)).toHaveLength(1);
  expect(html).toContain('Page 5');
  expect(html).toContain('Show more');
});

it('names the book and pages under an answer', () => {
  const html = renderToStaticMarkup(
    <StudySourceList sources={[{ title: 'HC Verma', pages: [212, 213] }]} />,
  );
  expect(html).toContain('HC Verma, pp. 212-213');
  expect(renderToStaticMarkup(<StudySourceList sources={[]} />)).toBe('');
});

it('offers what fits where a document is from', () => {
  const folder = row({ document: { ...book, origin: 'folder', pages: null } });
  expect(folder).not.toContain('Replace');
  const note = { ...book, origin: 'note' as const, note: 'n', versions: 1 };
  expect(row({ document: note })).toContain('Look for newer facts');
  expect(row({ document: note })).not.toContain('Undo');
  expect(row({ document: { ...note, versions: 2 } })).toContain('Undo last change');
  expect(row({ document: note, confirming: true })).toContain('cannot be undone');
});

it('lets the learner correct the subject, where there are subjects', () => {
  expect(row()).not.toContain('<select');
  expect(row({ onSubject: nothing })).toContain('<option value="physics" selected="">Physics');
});

const folder = { path: '/Users/me/JEE', files: 1, checked: '2026-12-25T10:00:00Z' };

it('says how the folder is going', () => {
  expect(isReading({ path: '' })).toBe(false);
  expect(isReading({ ...folder, checked: '' })).toBe(true);
  expect(isReading({ ...folder, checked: '', problem: 'gone' })).toBe(false);
  const reading = renderToStaticMarkup(<FolderSummary folder={{ ...folder, checking: true }} />);
  expect(reading).toContain('Reading the folder. 1 file so far');
  const done = renderToStaticMarkup(
    <FolderSummary
      folder={{
        ...folder,
        leftOut: 7,
        limit: 500,
        unread: [{ name: 'scan.png', why: 'It is a scan.' }],
      }}
    />,
  );
  for (const text of ['1 file, checked', '7 were left out', '1 file could not', 'It is a scan.']) {
    expect(done).toContain(text);
  }
});

it('shows a draft with its sources, and numbers to check', () => {
  const draft = {
    topic: 'zog',
    title: 'The zog effect',
    text: 'It needs $3$ K [1].',
    sources: [{ title: 'NCERT', url: 'https://ncert.nic.in/x' }],
    unconfirmed: ['999'],
  };
  const html = renderToStaticMarkup(<NoteView note={draft} heading="New draft" />);
  for (const text of ['The zog effect', 'New draft', 'katex', 'NCERT']) {
    expect(html).toContain(text);
  }
  expect(renderToStaticMarkup(<DraftWarning draft={draft} />)).toContain('999');
  expect(renderToStaticMarkup(<DraftWarning draft={{ ...draft, unconfirmed: [] }} />)).toBe('');
});

it('says why something is suggested', () => {
  const show = (item: Parameters<typeof SuggestionRow>[0]['item']) =>
    renderToStaticMarkup(
      <SuggestionRow item={item} busy={false} onResearch={nothing} onClose={nothing} />,
    );
  expect(show({ id: 'a', kind: 'answer', title: 'Why?' })).toContain('not helpful');
  const chapter = show({ id: 'c', kind: 'chapter', title: 'Optics', answered: 7, correct: 2 });
  expect(chapter).toContain('2 of 7 right in Practice');
  expect(chapter).toContain('Write a revision note');
});
