import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';

vi.mock('../../lib/api', () => ({ apiFetch: vi.fn() }));
import type { PracticeChapter } from '../../lib/practice';
import {
  byChapter,
  howToTeach,
  score,
  type WeakChapter,
  type Worksheet,
  type WorksheetQuestion,
} from '../../lib/worksheets';
import { ChapterPicker } from './ChapterPicker';
import { Marking } from './Marking';
import { AnswerKey, QuestionPaper } from './Paper';
import { TeachNext } from './TeachNext';

const nothing = () => {};
const question = (number: number, more: Partial<WorksheetQuestion> = {}): WorksheetQuestion => ({
  number,
  id: `p_proj.${number}`,
  type: 'p_proj',
  subject: 'Physics',
  chapter: 'Motion',
  level: 'Medium',
  prompt: `Find range ${number}.`,
  asksFor: 'number',
  unit: 'm',
  options: [],
  review: false,
  answer: `SECRET${number}`,
  steps: [`STEP${number}`],
  ...more,
});
const SHEET: Worksheet = {
  number: 7,
  made: '2026-12-25',
  title: 'Motion, Vectors',
  count: 3,
  follows: null,
  wrong: null,
  questions: [
    question(1),
    question(2),
    question(3, {
      subject: 'Maths',
      chapter: 'Vectors',
      asksFor: 'choice',
      options: [{ letter: 'A', text: 'zero' }],
    }),
  ],
};

it('never prints an answer on the question paper', () => {
  const html = renderToStaticMarkup(<QuestionPaper sheet={SHEET} />);
  expect(html).toContain('Worksheet 7: Motion, Vectors');
  for (const text of ['Name:', 'Find range 1.', 'A) zero', 'Answer: ____']) {
    expect(html).toContain(text);
  }
  expect(html).not.toMatch(/SECRET|STEP/);
});

it('puts answers and steps on the key, under the same number', () => {
  const html = renderToStaticMarkup(<AnswerKey sheet={SHEET} />);
  expect(html).toContain('Answer key for worksheet 7');
  for (const n of [1, 2, 3]) expect(html).toMatch(new RegExp(`SECRET${n}.*STEP${n}`, 's'));
  // One heading for each subject.
  expect(html.match(/<h2/g)).toHaveLength(2);
});

const marking = (sheet: Worksheet, wrong: number[]) =>
  renderToStaticMarkup(
    <Marking
      sheet={sheet}
      wrong={wrong}
      busy={false}
      onToggle={nothing}
      onSave={nothing}
      onFollowUp={nothing}
    />,
  );

it('asks to save the marks before it offers a follow-up', () => {
  expect(marking(SHEET, [])).toContain('Save: all right');
  expect(marking(SHEET, [2])).toContain('Save: 1 wrong');
  const saved = marking({ ...SHEET, wrong: [2] }, [2]);
  expect(saved).toContain('2 of 3 right');
  expect(saved).toContain('Make a worksheet on the wrong answers');
  // Changed again, but not saved yet.
  expect(marking({ ...SHEET, wrong: [2] }, [2, 3])).not.toContain('Make a worksheet');
  expect(marking({ ...SHEET, wrong: [] }, [])).not.toContain('Make a worksheet');
});

it('shows the weakest chapter first', () => {
  const marked = { ...SHEET, wrong: [3] };
  expect(score(SHEET)).toBe('');
  expect(score(marked)).toBe('2 of 3 right');
  expect(byChapter(marked).map((c) => c.chapter)).toEqual(['Vectors', 'Motion']);
});

it('greys out a chapter that has nothing at the chosen level', () => {
  const chapter = (topic: string, level: string): PracticeChapter => ({
    topic,
    name: topic,
    class: 11,
    subject: 'Physics',
    levels: [{ id: level, name: level }],
    answered: 0,
    correct: 0,
    due: 0,
  });
  const html = renderToStaticMarkup(
    <ChapterPicker
      chapters={[chapter('motion', 'easy'), chapter('optics', 'hard')]}
      level="easy"
      chosen={['motion', 'optics']}
      onChange={nothing}
    />,
  );
  expect(html.match(/checked=""/g)).toHaveLength(1);
  expect(html.match(/None at this level/g)).toHaveLength(1);
});

const WEAK: WeakChapter = {
  topic: 'optics',
  chapter: 'Ray and wave optics',
  right: 1,
  answered: 4,
  example: 'Find the image.',
};
const teachNext = (weak: WeakChapter[]) =>
  renderToStaticMarkup(
    <TeachNext weak={weak} busy={false} onWorksheet={nothing} onAsk={nothing} />,
  );

it('says what to teach next only when something is weak', () => {
  expect(teachNext([])).toBe('');
  const html = teachNext([WEAK]);
  for (const text of ['Ray and wave optics', '1 of 4 right', 'Went wrong: Find the image.']) {
    expect(html).toContain(text);
  }
});

it('asks Jarvis about the chapter without the marks', () => {
  const asked = howToTeach(WEAK);
  expect(asked).toContain('Ray and wave optics');
  expect(asked).toContain('Find the image.');
  expect(asked).not.toMatch(/1 of 4|right|marks/);
});
