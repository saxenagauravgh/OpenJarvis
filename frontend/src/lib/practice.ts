/** Practice questions. They are made and marked by the server on this computer. */
import { create } from 'zustand';
import { apiFetch } from './api';
import { jsonAnswer } from './json-answer';

export interface PracticeChapter {
  topic: string;
  name: string;
  class: number;
  /** "Physics" */
  subject: string;
  levels: { id: string; name: string }[];
  answered: number;
  correct: number;
  due: number;
}

export interface PracticeQuestion {
  id: string;
  type: string;
  chapter: string;
  level: string;
  prompt: string;
  asksFor: 'number' | 'choice' | 'expression';
  unit: string;
  options: { letter: string; text: string }[];
  /** It is from the mistake book and due today. */
  review: boolean;
}

export interface PracticeMistake {
  type: string;
  chapter: string;
  example: string;
  /** "2026-12-26" */
  due: string;
  isDue: boolean;
  times: number;
  /** How many of the *of* gaps have been passed. */
  passed: number;
  of: number;
}

export interface PracticeResult {
  correct: boolean;
  /** False when the answer could not be read; it then does not count. */
  readable: boolean;
  message: string;
  /** No more tries: *answer* and *steps* are there. */
  finished: boolean;
  answer?: string;
  steps?: string[];
  due?: string | null;
  learned?: boolean;
}

/** Which questions to give; with nothing set, anything. */
export interface PracticeChoice {
  topic?: string;
  level?: string;
  like?: string;
  due?: boolean;
}

const BASE = '/v1/practice';

const get = async <T>(path: string): Promise<T> => jsonAnswer(await apiFetch(`${BASE}/${path}`));

const post = async <T>(path: string, body: object): Promise<T> =>
  jsonAnswer(
    await apiFetch(`${BASE}/${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  );

/** How many questions are waiting for review; 0 if that cannot be found out. */
export const dueToday = async (): Promise<number> =>
  get<{ due: number }>('due').then(
    ({ due }) => due,
    () => 0,
  );

interface PracticeState {
  chapters: PracticeChapter[] | null;
  mistakes: PracticeMistake[];
  due: number;

  choice: PracticeChoice;
  question: PracticeQuestion | null;
  typed: string;
  /** The answer that *result* is about. */
  checked: string;
  hint: string;
  result: PracticeResult | null;

  busy: boolean;
  error: string;
  /** Good news above the chapters, such as a finished review. */
  notice: string;

  loadChapters: () => Promise<void>;
  start: (choice: PracticeChoice) => Promise<void>;
  setTyped: (typed: string) => void;
  check: () => Promise<void>;
  askHint: () => Promise<void>;
  showSteps: () => Promise<void>;
  forget: (type: string) => Promise<void>;
  leave: () => void;
}

const NO_QUESTION = { question: null, typed: '', checked: '', hint: '', result: null };

/** Kept outside the page, so a question is still there after a look at the chat. */
export const usePractice = create<PracticeState>((set, state) => {
  /** Run one step at a time, showing why it failed instead of failing silently. */
  const step = async (work: () => Promise<Partial<PracticeState>>) => {
    if (state().busy) return;
    set({ busy: true, error: '' });
    try {
      set(await work());
    } catch (problem) {
      set({ error: problem instanceof Error ? problem.message : 'That did not work.' });
    } finally {
      set({ busy: false });
    }
  };

  const progress = async () => {
    const [{ chapters, due }, { mistakes }] = await Promise.all([
      get<{ chapters: PracticeChapter[]; due: number }>('chapters'),
      get<{ mistakes: PracticeMistake[] }>('mistakes'),
    ]);
    return { chapters, due, mistakes };
  };

  return {
    chapters: null,
    mistakes: [],
    due: 0,
    choice: {},
    ...NO_QUESTION,
    busy: false,
    error: '',
    notice: '',

    loadChapters: () => step(progress),

    start: (choice) =>
      step(async () => {
        if (choice.due) {
          const now = await progress();
          if (!now.due) {
            return {
              ...now,
              ...NO_QUESTION,
              notice: 'Nothing is left to review today. Well done.',
            };
          }
        }
        const question = await post<PracticeQuestion>('next', choice);
        return { ...NO_QUESTION, question, choice, notice: '' };
      }),

    setTyped: (typed) => set({ typed }),

    check: () =>
      step(async () => {
        const { question, typed, checked } = state();
        // Enter twice on the same wrong answer must not use up the second try.
        if (!question || !typed.trim() || typed === checked) return {};
        const result = await post<PracticeResult>('answer', {
          question: question.id,
          answer: typed,
        });
        return { result, checked: typed };
      }),

    askHint: () =>
      step(async () => {
        const { question } = state();
        if (!question) return {};
        return await post<{ hint: string }>('hint', { question: question.id });
      }),

    showSteps: () =>
      step(async () => {
        const { question } = state();
        if (!question) return {};
        const worked = await post<{ answer: string; steps: string[] }>('steps', {
          question: question.id,
        });
        return {
          result: { correct: false, readable: true, message: '', finished: true, ...worked },
        };
      }),

    forget: (type) =>
      step(async () => {
        await jsonAnswer(
          await apiFetch(`${BASE}/mistakes/${encodeURIComponent(type)}`, { method: 'DELETE' }),
        );
        return progress();
      }),

    leave: () => {
      set({ ...NO_QUESTION, error: '', notice: '' });
      void state().loadChapters();
    },
  };
});

/** "today", "tomorrow" or "on 30 Dec". */
export function whenDue(due: string, now = new Date()): string {
  const [year, month, day] = due.split('-').map(Number);
  const date = new Date(year, month - 1, day);
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const days = Math.round((date.getTime() - today.getTime()) / 86_400_000);
  if (days <= 0) return 'today';
  if (days === 1) return 'tomorrow';
  return `on ${date.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}`;
}

/** A finished question as a message to the tutor, for the learner to send. */
export function askAbout(
  question: PracticeQuestion,
  typed: string,
  result: PracticeResult,
): string {
  const options = question.options.map(({ letter, text }) => `${letter}) ${text}`);
  return [
    'Please explain this practice question to me.',
    '',
    question.prompt,
    ...options,
    '',
    ...(typed.trim() ? [`My answer: ${typed.trim()}${result.correct ? ' (correct)' : ''}`] : []),
    `Right answer: ${result.answer}`,
    '',
    'What I do not understand: ',
  ].join('\n');
}
