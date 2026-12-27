/** The teacher's own questions, cut as pictures out of their files. All of it stays on this computer. */
import { apiFetch } from './api';
import { jsonAnswer } from './json-answer';

export type BankLevel = 'board' | 'main' | 'advanced';
export type AsksFor = 'choice' | 'several' | 'number' | 'written';

export const LEVELS: { id: BankLevel; name: string }[] = [
  { id: 'board', name: 'Board' },
  { id: 'main', name: 'JEE Main' },
  { id: 'advanced', name: 'JEE Advanced' },
];

export const ANSWERS: { id: AsksFor; name: string; example: string }[] = [
  { id: 'choice', name: 'One option', example: 'B' },
  { id: 'several', name: 'Several options', example: 'ABD' },
  { id: 'number', name: 'A number', example: '12.5' },
  { id: 'written', name: 'Written', example: 'In words' },
];

/** A piece of a page. */
export interface Picture {
  /** A data URL, so that it can be printed and saved as well. */
  src: string;
  /** On paper, in points. */
  width: number;
}

export interface BankFile {
  id: number;
  name: string;
  /** "2026-12-27" */
  added: string;
  pages: number;
  /** '' for a file of several chapters. */
  chapter: string;
  level: BankLevel;
  /** Questions that may be printed, and those to look at first. */
  ready: number;
  new: number;
  /** Of the new ones, those without an answer or a chapter. */
  lacking: number;
}

export interface BankQuestion {
  id: number;
  file: number;
  /** As printed in the file. */
  number: number;
  page: number;
  pictures: Picture[];
  solution: Picture[];
  chapter: string;
  level: BankLevel;
  asksFor: AsksFor;
  answer: string;
  state: 'new' | 'ready' | 'out';
  lacks: '' | 'answer' | 'chapter';
  /** Numbers of questions that were not found and may be in these pictures. */
  missing: number[];
}

export interface FileView extends BankFile {
  /** How many there are to show, and the place of the first one that is here. */
  count: number;
  start: number;
  questions: BankQuestion[];
}

/** So many questions of a file come at once. */
export const AT_ONCE = 20;

/** *file* with the new state of a question, which stays in its place. */
export function replaced(file: FileView, question: BankQuestion): FileView {
  const before = file.questions.find(({ id }) => id === question.id);
  const change = (counts: (q: BankQuestion) => boolean) =>
    Number(counts(question)) - Number(before !== undefined && counts(before));
  return {
    ...file,
    ready: file.ready + change((q) => q.state === 'ready'),
    new: file.new + change((q) => q.state === 'new'),
    lacking: file.lacking + change((q) => q.state === 'new' && q.lacks !== ''),
    questions: file.questions.map((q) => (q.id === question.id ? question : q)),
  };
}

/** The file that is being read, or that was read last. */
export interface Working {
  busy: boolean;
  name: string;
  page: number;
  pages: number;
  file: number | null;
  error: string;
}

export interface Bank {
  files: BankFile[];
  ready: number;
  /** How many can be printed, by chapter and level. */
  chapters: Record<string, Partial<Record<BankLevel, number>>>;
  working: Working | null;
}

/** A part of a page, in shares of its width and height. */
export interface Frame {
  page: number;
  left: number;
  top: number;
  right: number;
  bottom: number;
}

export interface PageView extends Picture {
  height: number;
  pages: number;
}

/** What to cut out: a new question, or another picture for one that is there. */
export interface Cut {
  frames: Frame[];
  question?: number;
  solution?: boolean;
  number?: number;
}

export type Change = Partial<Pick<BankQuestion, 'chapter' | 'level' | 'asksFor' | 'answer'>> & {
  ready?: boolean;
};

const BASE = '/v1/question-bank';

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

export const getBank = () => send<Bank>('');

export const getWorking = async () =>
  (await send<{ working: Working | null }>('/working')).working;

/** Starts reading *file*. It goes on by itself; see getWorking. */
export async function addFile(
  file: File,
  about: { chapter: string; subject: string; level: BankLevel },
): Promise<Working> {
  const form = new FormData();
  form.append('file', file);
  for (const [key, value] of Object.entries(about)) form.append(key, value);
  const response = await apiFetch(`${BASE}/files`, { method: 'POST', body: form });
  return (await jsonAnswer<{ working: Working }>(response)).working;
}

export const getFile = (id: number, start: number, only: '' | 'new' | 'ready') =>
  send<FileView>(`/files/${id}?start=${start}&only=${only}`);

export const removeFile = (id: number) => send<{ removed: boolean }>(`/files/${id}`, 'DELETE');

export const allowAll = (id: number) =>
  send<{ allowed: number; left: number }>(`/files/${id}/approve`, 'POST');

export const giveAnswers = async (id: number, answers: Record<number, string>) =>
  (await send<{ check: number[] }>(`/files/${id}/answers`, 'POST', { answers })).check;

export const changeQuestion = (id: number, change: Change) =>
  send<BankQuestion>(`/questions/${id}`, 'PUT', change);

export const removeQuestion = (id: number) =>
  send<{ removed: boolean }>(`/questions/${id}`, 'DELETE');

export const getPage = (file: number, page: number) =>
  send<PageView>(`/files/${file}/pages/${page}`);

export const cutOut = (file: number, cut: Cut) =>
  send<BankQuestion>(`/files/${file}/cut`, 'POST', cut);

const IN_KEY =
  /(\d{1,3})\s*(?:[.):=]|[-–](?=\s*[([]?\s*[a-d]))*\s*[([]?\s*([a-d](?:\s?[,&]?\s?[a-d])*(?![a-z])|[-−]?\d+(?:\.\d+)?)\s*[)\]]?/gi;

/** The answers in a key as a teacher types or copies it, such as "1 b, 2 (c), 3 12.5". */
export function readKey(text: string): Record<number, string> {
  const answers: Record<number, string> = {};
  for (const [, number, answer] of text.matchAll(IN_KEY)) {
    answers[Number(number)] = answer.replace(/[\s,&]/g, '').replace('−', '-').toUpperCase();
  }
  return answers;
}
