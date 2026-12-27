import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';

vi.mock('../../lib/api', () => ({ apiFetch: vi.fn() }));
import {
  askForQuestions,
  byChapter,
  howToTeach,
  lostByChapter,
  mainMarks,
  NO_MARKS,
  sameMarks,
  score,
  tapped,
  withReason,
  type Chapter,
  type Marks,
  type WeakChapter,
  type Worksheet,
  type WorksheetQuestion,
} from '../../lib/worksheets';
import { between } from '../QuestionBank/PageCutter';
import { replaced, type Bank, type BankQuestion, type FileView } from '../../lib/question-bank';
import { ChapterPicker, type ChapterToPick } from './ChapterPicker';
import { Marking } from './Marking';
import { chaptersInBank } from './NewSheet';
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
  tables: false,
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
  minutes: null,
  madeFor: 'A',
  student: 'A',
  students: ['A'],
  marks: null,
  markedFor: [],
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
  for (const text of ['Student code:', 'Find range 1.', 'A) zero', 'Answer: ____']) {
    expect(html).toContain(text);
  }
  // No room for a name: a photo of the paper may reach an AI.
  expect(html).not.toMatch(/SECRET|STEP|Name:|Time:/);
});

const paper = (more: Partial<Worksheet>) =>
  renderToStaticMarkup(<QuestionPaper sheet={{ ...SHEET, ...more }} />);

it('allows a calculator only where JEE Main would not ask such a question', () => {
  expect(paper({})).toContain('No calculator, as in JEE Main.');
  const html = paper({ questions: [question(1), question(2, { tables: true })] });
  expect(html).toContain('except where a question says so');
  expect(html).toMatch(/Find range 2\. \(You may use a calculator/);
  expect(html).not.toMatch(/Find range 1\. \(You may/);
  // A paper that was printed by an older version still says what it said.
  const older = paper({ questions: [question(1, { tables: undefined })] });
  expect(older).toContain('You may use a calculator or tables.');
});

it('prints the time when the sheet is to be done against the clock', () => {
  expect(paper({ minutes: 25 })).toContain('Time: 25 minutes');
});

it('puts answers and steps on the key, under the same number', () => {
  const html = renderToStaticMarkup(<AnswerKey sheet={SHEET} />);
  expect(html).toContain('Answer key for worksheet 7');
  for (const n of [1, 2, 3]) expect(html).toMatch(new RegExp(`SECRET${n}.*STEP${n}`, 's'));
  // One heading for each subject.
  expect(html.match(/<h2/g)).toHaveLength(2);
});

const PICTURE = { src: 'data:image/png;base64,QUESTION', width: 240 };
const SOLUTION = { src: 'data:image/png;base64,SOLUTION', width: 300 };
const cut = (number: number, more: Partial<WorksheetQuestion> = {}) =>
  question(number, {
    id: `bank.${number}`,
    prompt: '',
    steps: [],
    asksFor: 'choice',
    unit: '',
    pictures: [PICTURE],
    solution: [SOLUTION],
    ...more,
  });

it('prints questions from the bank as pictures, in their own size', () => {
  const sheet = { ...SHEET, questions: [cut(1), cut(2, { asksFor: 'written', answer: '' })] };
  const html = renderToStaticMarkup(<QuestionPaper sheet={sheet} />);
  expect(html.match(/base64,QUESTION/g)).toHaveLength(2);
  expect(html).toContain('width:240pt');
  // Never the solution, and no rules for number answers that are not asked for.
  expect(html).not.toMatch(/SOLUTION|SECRET|significant figures/);
  expect(html).toContain('No calculator, as in JEE Main.');
  expect(html).toContain('sheet-space--long');
  const key = renderToStaticMarkup(<AnswerKey sheet={sheet} />);
  expect(key.match(/base64,SOLUTION/g)).toHaveLength(2);
  expect(key).toMatch(/SECRET1.*see the solution/s);
  expect(key).not.toMatch(/QUESTION|significant figures/);
});

it('offers the chapters of the bank with what is ready', () => {
  const bank: Bank = {
    files: [],
    ready: 3,
    chapters: { optics: { main: 2, advanced: 1 }, waves: { board: 1 } },
    working: null,
  };
  const all = ['optics', 'waves', 'vectors'].map((id) => ({
    id,
    name: id,
    subject: 'Physics',
    advancedOnly: false,
    hasQuestions: true,
  }));
  const [optics, waves, ...others] = chaptersInBank(bank, all);
  expect(others).toEqual([]);
  expect(optics.levels.map(({ id }) => id)).toEqual(['main', 'advanced']);
  expect([optics.note, waves.note]).toEqual(['3 questions', '1 question']);
});

it('keeps count while questions of a file are checked', () => {
  const asked = { id: 5, state: 'new', lacks: 'answer' } as BankQuestion;
  const file = { ready: 2, new: 3, lacking: 1, questions: [asked] } as FileView;
  const answered = replaced(file, { ...asked, lacks: '' });
  expect(answered).toMatchObject({ ready: 2, new: 3, lacking: 0 });
  const allowed = replaced(answered, { ...asked, lacks: '', state: 'ready' });
  expect(allowed).toMatchObject({ ready: 3, new: 2, lacking: 0 });
  expect(allowed.questions[0].state).toBe('ready');
});

it('takes a frame from whichever corner it is drawn', () => {
  expect(between(2, [0.6, 0.5], [0.1, 0.7])).toEqual({
    page: 2,
    left: 0.1,
    top: 0.5,
    right: 0.6,
    bottom: 0.7,
  });
});

const lost = (wrong: number[], skipped: number[] = [], reasons: Marks['reasons'] = {}): Marks => ({
  wrong,
  skipped,
  reasons,
});
const marking = (sheet: Worksheet, marks: Marks) =>
  renderToStaticMarkup(
    <Marking
      sheet={sheet}
      marks={marks}
      busy={false}
      onChange={nothing}
      onStudent={nothing}
      onSave={nothing}
      onFollowUp={nothing}
    />,
  );

it('goes from right to wrong to skipped and back at each tap', () => {
  const wrong = tapped(lost([5]), 2);
  expect(wrong).toEqual(lost([2, 5]));
  const why = withReason(wrong, 2, 'time');
  const skipped = tapped(why, 2);
  expect(skipped).toEqual(lost([5], [2], { 2: 'time' }));
  expect(tapped(skipped, 2)).toEqual(lost([5]));
});

it('gives a reason and takes it away again', () => {
  const marks = withReason(lost([1]), 1, 'concept');
  expect(marks.reasons).toEqual({ 1: 'concept' });
  expect(withReason(marks, 1, 'misread').reasons).toEqual({ 1: 'misread' });
  expect(withReason(marks, 1, 'concept').reasons).toEqual({});
});

it('asks to save the marks before it offers the next sheet', () => {
  expect(marking(SHEET, NO_MARKS)).toContain('Save: all right');
  expect(marking(SHEET, lost([2], [3]))).toContain('Save: 2 lost');
  const marked = { ...SHEET, marks: lost([2], [3]) };
  const saved = marking(marked, lost([2], [3]));
  expect(saved).toContain('1 of 3 right, 1 skipped');
  expect(saved).toContain('3 of 12 marks');
  expect(saved).toContain('Make the next sheet');
  // Changed again, but not saved yet: also when it is only a reason.
  for (const next of [lost([2, 3]), lost([2], [3], { 2: 'time' })]) {
    const html = marking(marked, next);
    expect(html).not.toContain('Make the next sheet');
    expect(html).toContain('Undo');
  }
  expect(marking({ ...SHEET, marks: NO_MARKS }, NO_MARKS)).not.toContain('Make the next');
});

it('asks why for the lost questions only', () => {
  const html = marking(SHEET, lost([2], [3]));
  expect(html).toContain('Why question 2 was lost');
  expect(html).toContain('Why question 3 was lost');
  expect(html).not.toContain('Why question 1 was lost');
  expect(html).toContain('Question 3: skipped');
});

it('names the students only when there are several', () => {
  expect(marking(SHEET, NO_MARKS)).not.toContain('Student A');
  const two = { ...SHEET, students: ['A', 'B'], student: 'B' };
  expect(marking(two, NO_MARKS)).toContain('After Student B has done it');
  // Unsaved marks must not end up with another student.
  expect(marking(two, NO_MARKS)).not.toContain('before you choose another');
  expect(marking(two, lost([1]))).toContain('before you choose another');
});

it('shows the weakest chapter first', () => {
  const marked = { ...SHEET, marks: lost([], [3]) };
  expect(score(SHEET)).toBe('');
  expect(score(marked)).toBe('2 of 3 right, 1 skipped');
  expect(byChapter(marked).map((c) => c.chapter)).toEqual(['Vectors', 'Motion']);
});

it('counts marks as in JEE Main', () => {
  expect(mainMarks(75, NO_MARKS)).toBe('300 of 300 marks');
  expect(mainMarks(75, lost([1, 2, 3], [4, 5]))).toBe('277 of 300 marks');
  expect(mainMarks(2, lost([1, 2]))).toBe('-2 of 8 marks');
});

it('knows when nothing was changed', () => {
  expect(sameMarks(null, NO_MARKS)).toBe(false);
  expect(sameMarks(lost([1], [], { 1: 'time' }), lost([1], [], { 1: 'time' }))).toBe(true);
  expect(sameMarks(lost([1], [], { 1: 'time' }), lost([1]))).toBe(false);
});

it('counts what a test lost in each chapter', () => {
  const chapter = (id: string): Chapter => ({
    id,
    name: id,
    subject: 'Physics',
    advancedOnly: false,
    hasQuestions: true,
  });
  const test = {
    student: 'A',
    name: 'Mock',
    exam: 'main' as const,
    count: 75,
    marks: lost([1, 2], [3, 4]),
    // Question 9 was right after all.
    chapters: { 1: 'waves', 2: 'optics', 3: 'optics', 4: '', 9: 'waves' },
  };
  const found = lostByChapter(test, ['waves', 'gravitation', 'optics'].map(chapter));
  expect(found.map((c) => [c.id, c.lost])).toEqual([
    ['optics', 2],
    ['waves', 1],
  ]);
});

it('greys out a chapter that has nothing at the chosen level', () => {
  const chapter = (topic: string, level: string): ChapterToPick => ({
    topic,
    name: topic,
    subject: 'Physics',
    levels: [{ id: level }],
    note: 'Class 11',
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
  chapter: 'optics',
  name: 'Ray and wave optics',
  right: 1,
  answered: 4,
  lostInTests: 0,
  hasQuestions: true,
  example: 'Find the image.',
};
const teachNext = (weak: WeakChapter[], why = {}, student = '') =>
  renderToStaticMarkup(
    <TeachNext
      student={student}
      weak={weak}
      why={why}
      busy={false}
      onWorksheet={nothing}
      onAsk={nothing}
      onAskQuestions={nothing}
      onTaught={nothing}
    />,
  );

it('says what to teach next only when something is weak', () => {
  expect(teachNext([])).toBe('');
  const html = teachNext([WEAK]);
  for (const text of ['Ray and wave optics', '1 of 4 right', 'Went wrong: Find the image.']) {
    expect(html).toContain(text);
  }
  expect(html).not.toMatch(/Ask for questions|lost in tests|Student/);
  expect(teachNext([WEAK], {}, 'B')).toContain('What to teach Student B next');
});

it('leaves chapters without questions of its own to the AI, with a warning', () => {
  const html = teachNext([
    { ...WEAK, name: 'Gravitation', answered: 0, right: 0, lostInTests: 3, hasQuestions: false, example: '' },
  ]);
  expect(html).toContain('3 lost in tests');
  expect(html).toContain('Ask for questions');
  expect(html).toContain('its answers can be wrong');
  expect(html).not.toMatch(/Make the next sheet|Went wrong|0 of 0/);
});

it('says why answers were lost, and what helps with the commonest reason', () => {
  const html = teachNext([], { time: 2, calculation: 5 });
  expect(html).toContain('calculation slip 5×, no time 2×');
  expect(html).toContain('every step on paper');
  expect(html).not.toContain('against the clock');
});

it('asks Jarvis about the chapter without the student or the marks', () => {
  const asked = howToTeach(WEAK);
  expect(asked).toContain('Ray and wave optics');
  expect(asked).toContain('Find the image.');
  expect(howToTeach({ ...WEAK, example: '' })).toMatch(/one worked JEE question\.$/);
  for (const text of [asked, askForQuestions('Gravitation'), askForQuestions('Waves', 'advanced')]) {
    expect(text).not.toMatch(/1 of 4|right|marks|Student [A-Z]/);
  }
  expect(askForQuestions('Waves', 'advanced')).toContain('JEE Advanced');
});
