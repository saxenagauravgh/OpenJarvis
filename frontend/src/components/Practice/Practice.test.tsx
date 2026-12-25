import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';

vi.mock('../../lib/api', () => ({ apiFetch: vi.fn() }));
import type { PracticeQuestion, PracticeResult } from '../../lib/practice';
import { ChapterList } from './ChapterList';
import { MistakeBook } from './MistakeBook';
import { QuestionCard } from './QuestionCard';

const nothing = () => {};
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
const DONE: PracticeResult = {
  correct: false,
  readable: true,
  message: 'Not quite.',
  finished: true,
  answer: '35 m',
  steps: ['$R = \\frac{u^2}{g}$'],
  due: '2099-01-02',
};

const card = (props: Partial<Parameters<typeof QuestionCard>[0]> = {}) =>
  renderToStaticMarkup(
    <QuestionCard
      question={QUESTION}
      typed=""
      hint=""
      result={null}
      busy={false}
      onType={nothing}
      onCheck={nothing}
      onHint={nothing}
      onSteps={nothing}
      onNext={nothing}
      onSimilar={nothing}
      onAsk={nothing}
      {...props}
    />,
  );

it('asks with the unit beside the box', () => {
  const html = card();
  for (const text of ['Find the range.', 'Your answer in m', 'Check', 'Hint', 'Show the working']) {
    expect(html).toContain(text);
  }
  expect(html).not.toContain('Next question');
});

it('shows the options of a choice', () => {
  const html = card({
    question: { ...QUESTION, asksFor: 'choice', unit: '', options: [{ letter: 'A', text: '4 N' }] },
    typed: 'A',
  });
  expect(html).toContain('type="radio"');
  expect(html).toContain('4 N');
});

it('offers another try after the first wrong answer', () => {
  const html = card({ result: { ...DONE, finished: false, answer: undefined, steps: undefined } });
  expect(html).toContain('Try once more');
  expect(html).not.toContain('Answer:');
});

it('does not say "try once more" when the answer could not be read', () => {
  const html = card({ result: { ...DONE, readable: false, finished: false, message: 'Type a number.' } });
  expect(html).toContain('Type a number.');
  expect(html).not.toContain('Try once more');
});

it('shows the worked steps as maths and when it comes back', () => {
  const html = card({ result: DONE });
  for (const text of ['35 m', 'class="katex"', 'comes back on 2 Jan', 'Next question', 'Ask Jarvis']) {
    expect(html).toContain(text);
  }
  expect(html).not.toContain('Show the working');
});

it('lists chapters by subject, with only the wanted level', () => {
  const chapter = (name: string, level: string, subject = 'Physics') => ({
    topic: name,
    name,
    class: 11,
    subject,
    levels: [{ id: level, name: level }],
    answered: 4,
    correct: 3,
    due: 0,
  });
  const html = renderToStaticMarkup(
    <ChapterList
      chapters={[
        chapter('Motion', 'easy'),
        chapter('Optics', 'hard'),
        chapter('Integrals', 'hard', 'Maths'),
        chapter('Gases', 'easy', 'Chemistry'),
      ]}
      level="hard"
      busy={false}
      onChoose={nothing}
    />,
  );
  for (const text of ['Optics', 'Maths', 'Integrals']) expect(html).toContain(text);
  expect(html).toContain('3 of 4 right');
  expect(html).not.toContain('Motion');
  expect(html).not.toContain('Chemistry');
});

it('explains the mistake book when it is empty', () => {
  const html = renderToStaticMarkup(
    <MistakeBook mistakes={[]} busy={false} onPractise={nothing} onRemove={nothing} />,
  );
  expect(html).toContain('Questions you get wrong are kept here');
});
