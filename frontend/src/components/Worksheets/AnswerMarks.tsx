import type { ReactNode } from 'react';
import { lostOf, REASONS, tapped, withReason, type Marks } from '../../lib/worksheets';

const TEXT = { color: 'var(--color-text)' };
const SOFT = { color: 'var(--color-text-secondary)' };
const LOOKS = {
  right: {
    color: 'var(--color-text)',
    border: '1px solid var(--color-border)',
  },
  wrong: {
    color: 'var(--color-error)',
    border: '1px solid var(--color-error)',
    fontWeight: 600,
    textDecoration: 'line-through',
  },
  skipped: {
    color: 'var(--color-text-tertiary)',
    border: '1px dashed var(--color-text-tertiary)',
  },
};

/** The teacher taps the questions that were lost, and says why. */
export function AnswerMarks({
  numbers,
  marks,
  busy,
  onChange,
  about,
}: {
  numbers: number[];
  marks: Marks;
  busy: boolean;
  onChange: (marks: Marks) => void;
  /** What to show beside a lost question, such as its chapter. */
  about: (number: number) => ReactNode;
}) {
  const state = (n: number) =>
    marks.wrong.includes(n) ? 'wrong' : marks.skipped.includes(n) ? 'skipped' : 'right';
  const lost = lostOf(marks);
  return (
    <>
      <p className="mt-1 text-sm" style={SOFT}>
        Tap a number once if the answer is <span style={LOOKS.wrong}>wrong</span>, twice if it was{' '}
        <span style={{ ...LOOKS.skipped, padding: '0 4px' }}>skipped</span>. The others count as
        right.
      </p>
      <div role="group" aria-label="Questions" className="mt-3 flex flex-wrap gap-2">
        {numbers.map((number) => (
          <button
            key={number}
            aria-label={`Question ${number}: ${state(number)}`}
            disabled={busy}
            onClick={() => onChange(tapped(marks, number))}
            className="h-9 w-9 rounded-lg text-sm cursor-pointer"
            style={LOOKS[state(number)]}
          >
            {number}
          </button>
        ))}
      </div>
      {lost.length > 0 && (
        <ul className="mt-4 text-sm" aria-label="Lost questions" style={TEXT}>
          {lost.map((number) => (
            <li
              key={number}
              className="flex flex-wrap items-center gap-x-3 gap-y-2 py-2"
              style={{ borderTop: '1px solid var(--color-border)' }}
            >
              <span className="w-24 shrink-0">
                {number} {state(number)}
              </span>
              <span className="min-w-40 flex-1 text-xs" style={SOFT}>
                {about(number)}
              </span>
              <span
                role="group"
                aria-label={`Why question ${number} was lost`}
                className="flex flex-wrap gap-1"
              >
                {REASONS.map(({ id, name }) => {
                  const chosen = marks.reasons[number] === id;
                  return (
                    <button
                      key={id}
                      aria-pressed={chosen}
                      disabled={busy}
                      onClick={() => onChange(withReason(marks, number, id))}
                      className="px-2 py-1 rounded-full text-xs cursor-pointer"
                      style={{
                        background: chosen ? 'var(--color-accent-subtle)' : 'transparent',
                        border: `1px solid ${chosen ? 'var(--color-accent)' : 'var(--color-border)'}`,
                        color: chosen ? 'var(--color-accent)' : 'var(--color-text-secondary)',
                      }}
                    >
                      {name}
                    </button>
                  );
                })}
              </span>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
