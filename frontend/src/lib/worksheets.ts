/** Worksheets to print. The server on this computer makes them, without any AI. */
import { apiFetch } from './api';
import { jsonAnswer } from './json-answer';
import type { PracticeQuestion } from './practice';

export interface WorksheetLine {
  /** Printed on the paper and on its key, so that the two can be matched. */
  number: number;
  /** "2026-12-25" */
  made: string;
  title: string;
  count: number;
  /** The worksheet whose wrong answers this one practises. */
  follows: number | null;
  /** Numbers of the wrong answers; null until it is marked. */
  wrong: number[] | null;
}

export interface WorksheetQuestion extends PracticeQuestion {
  number: number;
  subject: string;
  answer: string;
  steps: string[];
}

export interface Worksheet extends WorksheetLine {
  questions: WorksheetQuestion[];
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

export const listWorksheets = async (): Promise<WorksheetLine[]> =>
  (await send<{ worksheets: WorksheetLine[] }>('')).worksheets;

export const makeWorksheet = (topics: string[], level: string, count: number) =>
  send<Worksheet>('', 'POST', { topics, level, count });

export const getWorksheet = (number: number) => send<Worksheet>(`/${number}`);

export const markWorksheet = (number: number, wrong: number[]) =>
  send<Worksheet>(`/${number}/marks`, 'POST', { wrong });

export const makeFollowUp = (number: number) =>
  send<Worksheet>(`/${number}/follow-up`, 'POST');

export const removeWorksheet = (number: number) =>
  send<{ removed: boolean }>(`/${number}`, 'DELETE');

/** "7 of 10 right", or nothing before it is marked. */
export const score = ({ count, wrong }: WorksheetLine): string =>
  wrong ? `${count - wrong.length} of ${count} right` : '';

/** How each chapter went, the weakest first. */
export function byChapter({ questions, wrong }: Worksheet) {
  const chapters = new Map<string, { chapter: string; right: number; of: number }>();
  for (const { chapter, number } of questions) {
    const entry = chapters.get(chapter) ?? { chapter, right: 0, of: 0 };
    entry.of += 1;
    if (!wrong?.includes(number)) entry.right += 1;
    chapters.set(chapter, entry);
  }
  return [...chapters.values()].sort((a, b) => a.right / a.of - b.right / b.of);
}
