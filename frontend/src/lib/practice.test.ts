import { beforeEach, expect, it, vi } from 'vitest';

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock('./api', () => ({ apiFetch }));
import {
  askAbout,
  dueToday,
  usePractice,
  whenDue,
  type PracticeQuestion,
  type PracticeResult,
} from './practice';

const QUESTION: PracticeQuestion = {
  id: 'p_proj.7',
  type: 'p_proj',
  chapter: 'Motion',
  level: 'Medium',
  prompt: 'Find the range.',
  asksFor: 'number',
  unit: 'm',
  options: [],
  review: false,
};

/** What the server says to each path, and what it was asked. */
let replies: Record<string, unknown>;
let asked: { path: string; method: string; body: unknown }[];

beforeEach(() => {
  replies = {
    chapters: { chapters: [], due: 0 },
    mistakes: { mistakes: [] },
    next: QUESTION,
  };
  asked = [];
  apiFetch.mockReset().mockImplementation(async (url: string, init?: RequestInit) => {
    const path = url.replace('/v1/practice/', '');
    asked.push({
      path,
      method: init?.method ?? 'GET',
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
    });
    const reply = replies[path];
    if (reply instanceof Error) return Response.json({ detail: reply.message }, { status: 404 });
    return Response.json(reply ?? {});
  });
  usePractice.setState(usePractice.getInitialState(), true);
});

const practice = () => usePractice.getState();

it('gives a question, marks it and moves on in the same chapter', async () => {
  await practice().start({ topic: 'kinematics', level: 'medium' });
  expect(practice().question).toEqual(QUESTION);
  practice().setTyped('12');
  replies.answer = { correct: false, readable: true, message: 'Not quite.', finished: false };
  await practice().check();
  expect(asked[asked.length - 1]?.body).toEqual({ question: 'p_proj.7', answer: '12' });
  expect(practice().result?.finished).toBe(false);
  expect(practice().typed).toBe('12');
  await practice().start(practice().choice);
  expect(asked[asked.length - 1]?.body).toEqual({ topic: 'kinematics', level: 'medium' });
  expect(practice()).toMatchObject({ typed: '', hint: '', result: null, busy: false });
});

it('does not mark the same answer twice', async () => {
  await practice().start({});
  practice().setTyped('12');
  replies.answer = { correct: false, readable: true, message: 'Not quite.', finished: false };
  await practice().check();
  await practice().check();
  expect(asked.filter(({ path }) => path === 'answer')).toHaveLength(1);
  practice().setTyped('13');
  await practice().check();
  expect(asked.filter(({ path }) => path === 'answer')).toHaveLength(2);
});

it('shows a hint and the working', async () => {
  await practice().start({});
  replies.hint = { hint: 'Use sin 2θ.' };
  replies.steps = { answer: '35 m', steps: ['one', 'two'] };
  await practice().askHint();
  expect(practice().hint).toBe('Use sin 2θ.');
  await practice().showSteps();
  expect(practice().result).toMatchObject({ finished: true, answer: '35 m', steps: ['one', 'two'] });
});

it('ends a review when nothing is due any more', async () => {
  replies.chapters = { chapters: [], due: 1 };
  await practice().start({ due: true });
  expect(practice().question).toEqual(QUESTION);
  replies.chapters = { chapters: [], due: 0 };
  await practice().start({ due: true });
  expect(practice().question).toBeNull();
  expect(practice().notice).toContain('Nothing is left to review');
});

it('says why something failed and keeps the question', async () => {
  await practice().start({});
  practice().setTyped('5');
  replies.answer = new Error('There is no such question.');
  await practice().check();
  expect(practice()).toMatchObject({
    error: 'There is no such question.',
    question: QUESTION,
    typed: '5',
    busy: false,
  });
});

it('does one thing at a time', async () => {
  await Promise.all([practice().start({}), practice().start({})]);
  expect(asked.filter(({ path }) => path === 'next')).toHaveLength(1);
});

it('counts nothing as due when the server cannot say', async () => {
  replies.due = { due: 3 };
  expect(await dueToday()).toBe(3);
  apiFetch.mockRejectedValue(new Error('offline'));
  expect(await dueToday()).toBe(0);
});

it('names the day a question comes back', () => {
  const now = new Date(2026, 11, 30, 23, 50);
  expect(whenDue('2026-12-29', now)).toBe('today');
  expect(whenDue('2026-12-30', now)).toBe('today');
  expect(whenDue('2026-12-31', now)).toBe('tomorrow');
  expect(whenDue('2027-01-06', now)).toMatch(/^on 6 Jan/);
});

it('writes the question out for the tutor', () => {
  const result: PracticeResult = {
    correct: false,
    readable: true,
    message: '',
    finished: true,
    answer: 'B) 4 N',
    steps: [],
  };
  const text = askAbout(
    { ...QUESTION, asksFor: 'choice', options: [{ letter: 'B', text: '4 N' }] },
    'A',
    result,
  );
  for (const part of ['Find the range.', 'B) 4 N', 'My answer: A', 'Right answer: B) 4 N']) {
    expect(text).toContain(part);
  }
  expect(askAbout(QUESTION, ' ', result)).not.toContain('My answer');
});
