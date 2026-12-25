import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';

vi.mock('../lib/api', () => ({ apiFetch: vi.fn() }));
vi.mock('../lib/store', () => ({ useAppStore: vi.fn() }));
import { StudySourceList } from './Chat/WebProgress';
import { StudyDocumentRow } from './StudyDocuments';

const nothing = () => {};
const row = (props: Partial<Parameters<typeof StudyDocumentRow>[0]> = {}) =>
  renderToStaticMarkup(
    <StudyDocumentRow
      document={{
        id: '1',
        title: 'HC Verma.pdf',
        type: 'pdf',
        passages: 9,
        pages: 212,
        added: '2026-12-25T10:00:00Z',
      }}
      onRead={nothing}
      onMore={nothing}
      onReplace={nothing}
      onAskDelete={nothing}
      onDelete={nothing}
      onKeep={nothing}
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
