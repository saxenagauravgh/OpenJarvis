/** Worksheets to print, and the marks on them. The server on this computer makes them, without any AI. */
import { apiFetch } from './api';
import { jsonAnswer } from './json-answer';
import type { PracticeQuestion } from './practice';
import type { AsksFor, Picture } from './question-bank';

export type Reason = 'concept' | 'calculation' | 'misread' | 'time';

/** Why an answer was lost, and what helps when it is the usual reason. */
export const REASONS: { id: Reason; name: string; helps: string }[] = [
  {
    id: 'concept',
    name: 'Did not know how',
    helps: 'Teach the method again before more practice.',
  },
  {
    id: 'calculation',
    name: 'Calculation slip',
    helps: 'Ask for every step on paper, and a quick check of the answer at the end.',
  },
  {
    id: 'misread',
    name: 'Misread',
    helps: 'Let the student underline what is given and what is asked before starting.',
  },
  {
    id: 'time',
    name: 'No time',
    helps: 'Practise against the clock, and leave long questions for the end.',
  },
];

/** How one student did on one paper. A question in neither list was right. */
export interface Marks {
  wrong: number[];
  skipped: number[];
  /** Why, by the number of the question. */
  reasons: Record<string, Reason>;
}

export const NO_MARKS: Marks = { wrong: [], skipped: [], reasons: {} };

export interface WorksheetLine {
  /** Printed on the paper and on its key, so that the two can be matched. */
  number: number;
  /** "2026-12-25" */
  made: string;
  title: string;
  count: number;
  /** The worksheet whose lost questions this one practises. */
  follows: number | null;
  /** Time to print on the paper, if it is to be done against the clock. */
  minutes: number | null;
  /** The letter of the student it was made for; '' if that one was removed. */
  madeFor: string;
  /** The letter of the student whose *marks* these are. */
  student: string;
  /** null until it is marked. */
  marks: Marks | null;
  /** Everyone who has marks on it. */
  markedFor: string[];
}

export interface WorksheetQuestion extends Omit<PracticeQuestion, 'asksFor'> {
  asksFor: PracticeQuestion['asksFor'] | AsksFor;
  number: number;
  subject: string;
  answer: string;
  steps: string[];
  /** Needs a calculator or tables. Not known for papers made before version 1.4. */
  tables?: boolean;
  /** Of a question from the teacher's own files, which has no *prompt*. */
  pictures?: Picture[];
  solution?: Picture[];
}

export interface Worksheet extends WorksheetLine {
  /** The letters of all students. */
  students: string[];
  questions: WorksheetQuestion[];
}

export type Exam = 'main' | 'advanced' | 'other';

/** What the teacher enters of a test from elsewhere, such as an official mock test. */
export interface TestEntry {
  student: string;
  name: string;
  exam: Exam;
  count: number;
  marks: Marks;
  /** The chapter of each lost question, by its number. */
  chapters: Record<string, string>;
}

export interface TestLine extends TestEntry {
  number: number;
  /** "2026-12-25" */
  made: string;
}

export interface Chapter {
  id: string;
  name: string;
  subject: string;
  /** In the syllabus of JEE Advanced, but not of JEE Main. */
  advancedOnly: boolean;
  /** Jarvis has questions of its own on it, or the question bank has. */
  hasQuestions: boolean;
}

/** A chapter that goes badly on the marked papers. */
export interface WeakChapter {
  chapter: string;
  name: string;
  /** On worksheets. */
  right: number;
  answered: number;
  lostInTests: number;
  hasQuestions: boolean;
  /** The newest question that went wrong; '' if all were in tests from elsewhere. */
  example: string;
}

export interface Overview {
  students: string[];
  /** Whose marks these are. */
  student: string;
  worksheets: WorksheetLine[];
  tests: TestLine[];
  weak: WeakChapter[];
  /** How often each reason was given lately, the commonest first. */
  why: Partial<Record<Reason, number>>;
}

const BASE = '/v1/worksheets';

const send = async <T>(path: string, method = 'GET', body?: object): Promise<T> =>
  jsonAnswer(
    await apiFetch(`${BASE}${path}`, {
      method,
      ...(body && {
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    }),
  );

const STUDENT = 'jarvis-worksheet-student';

/** The student that was chosen last. */
export const lastStudent = (): string => localStorage.getItem(STUDENT) || 'A';
export const rememberStudent = (student: string) => localStorage.setItem(STUDENT, student);

/** Everything about one student: the papers, and what to teach next. */
export const getOverview = (student: string) => send<Overview>(`?student=${student}`);

/** Where the questions of a worksheet come from. */
export type Source = 'jarvis' | 'bank';

export const makeWorksheet = (
  topics: string[],
  level: string,
  count: number,
  student: string,
  source: Source = 'jarvis',
) => send<Worksheet>('', 'POST', { topics, level, count, student, source });

export const getWorksheet = (number: number, student: string) =>
  send<Worksheet>(`/${number}?student=${student}`);

export const markWorksheet = (number: number, student: string, marks: Marks) =>
  send<Worksheet>(`/${number}/marks`, 'POST', { student, ...marks });

export const makeFollowUp = (number: number, student: string) =>
  send<Worksheet>(`/${number}/follow-up`, 'POST', { student });

/** A worksheet on what was lost in the weak chapters. */
export const makeWeakWorksheet = (student: string) =>
  send<Worksheet>('/weak', 'POST', { student });

export const removeWorksheet = (number: number) =>
  send<{ removed: boolean }>(`/${number}`, 'DELETE');

/** The chapter was taught again, so that earlier marks no longer count. */
export const setTaught = (student: string, chapter: string, taught = true) =>
  send<{ taught: boolean }>('/taught', 'POST', { student, chapter, taught });

export const addStudent = async () =>
  (await send<{ student: string }>('/students', 'POST')).student;

export const removeStudent = (student: string) =>
  send<{ removed: boolean }>(`/students/${student}`, 'DELETE');

export const getChapters = () => send<Chapter[]>('/chapters');

export const getTest = (number: number) => send<TestLine>(`/tests/${number}`);

/** Adds the test, or changes the one of that *number*. */
export const saveTest = ({ marks, ...test }: TestEntry, number = 0) =>
  send<TestLine>(number ? `/tests/${number}` : '/tests', number ? 'PUT' : 'POST', {
    ...test,
    ...marks,
  });

export const makeSheetAfterTest = (number: number) =>
  send<Worksheet>(`/tests/${number}/follow-up`, 'POST');

export const removeTest = (number: number) =>
  send<{ removed: boolean }>(`/tests/${number}`, 'DELETE');

/** A question for Jarvis. It names the chapter and one question, never the student or the marks. */
export const howToTeach = ({ name, example }: WeakChapter): string =>
  `How should I teach "${name}" to a student who finds it hard? Give the key ideas in a good ` +
  `order, the usual mistakes, and ` +
  (example ? `the full solution of this question:\n\n${example}` : 'one worked JEE question.');

/** Asks Jarvis for questions on a chapter for which it has none of its own. */
export const askForQuestions = (chapter: string, exam: Exam = 'main'): string =>
  `Make a worksheet of 10 ${exam === 'advanced' ? 'JEE Advanced' : 'JEE Main'} questions on ` +
  `"${chapter}" for my student, from easier to harder: 7 with four options and 3 with a whole ` +
  'number as the answer. Give all the questions first. Then give the answer key with full ' +
  'working under a heading of its own. Work each question out twice, and tell me which ' +
  'answers you are not sure of.';

export const lostOf = ({ wrong, skipped }: Marks): number[] =>
  [...wrong, ...skipped].sort((a, b) => a - b);

/** A tap on a question: right, then wrong, then skipped, then right again. */
export function tapped({ wrong, skipped, reasons }: Marks, number: number): Marks {
  const others = (list: number[]) => list.filter((n) => n !== number);
  const add = (list: number[]) => [...others(list), number].sort((a, b) => a - b);
  if (wrong.includes(number)) return { wrong: others(wrong), skipped: add(skipped), reasons };
  if (!skipped.includes(number)) return { wrong: add(wrong), skipped, reasons };
  const { [number]: _, ...left } = reasons;
  return { wrong, skipped: others(skipped), reasons: left };
}

/** Gives a lost question its reason, or takes it away again. */
export function withReason(marks: Marks, number: number, reason: Reason): Marks {
  const { [number]: before, ...left } = marks.reasons;
  return { ...marks, reasons: before === reason ? left : { ...left, [number]: reason } };
}

/** The same marks, whatever the order in which they were entered. */
export const sameMarks = (a: Marks | null, b: Marks): boolean =>
  a !== null &&
  a.wrong.join() === b.wrong.join() &&
  a.skipped.join() === b.skipped.join() &&
  lostOf(a).every((n) => a.reasons[n] === b.reasons[n]);

/** "7 of 10 right, 1 skipped", or nothing before it is marked. */
export const score = ({ count, marks }: { count: number; marks: Marks | null }): string =>
  marks
    ? `${count - lostOf(marks).length} of ${count} right` +
      (marks.skipped.length ? `, ${marks.skipped.length} skipped` : '')
    : '';

/** With +4 for a right answer and -1 for a wrong one: "27 of 40 marks". */
export const mainMarks = (count: number, marks: Marks): string =>
  `${4 * (count - lostOf(marks).length) - marks.wrong.length} of ${4 * count} marks`;

/** How each chapter went, the weakest first. */
export function byChapter({ questions, marks }: Pick<Worksheet, 'questions' | 'marks'>) {
  const lost = marks ? lostOf(marks) : [];
  const chapters = new Map<string, { chapter: string; right: number; of: number }>();
  for (const { chapter, number } of questions) {
    const entry = chapters.get(chapter) ?? { chapter, right: 0, of: 0 };
    entry.of += 1;
    if (!lost.includes(number)) entry.right += 1;
    chapters.set(chapter, entry);
  }
  return [...chapters.values()].sort((a, b) => a.right / a.of - b.right / b.of);
}

/** How many questions of a test were lost in each chapter, the most first. */
export function lostByChapter({ marks, chapters }: TestEntry, known: Chapter[]) {
  const lost = new Map<string, number>();
  for (const n of lostOf(marks)) {
    const id = chapters[n];
    if (id) lost.set(id, (lost.get(id) ?? 0) + 1);
  }
  return known
    .filter(({ id }) => lost.has(id))
    .map((chapter) => ({ ...chapter, lost: lost.get(chapter.id) ?? 0 }))
    .sort((a, b) => b.lost - a.lost);
}
