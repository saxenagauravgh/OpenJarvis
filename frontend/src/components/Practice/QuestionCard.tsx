import { useEffect, useRef } from 'react';
import { Check, Lightbulb, X } from 'lucide-react';
import { whenDue, type PracticeQuestion, type PracticeResult } from '../../lib/practice';
import { MathText } from '../MathText';

const MUTED = { color: 'var(--color-text-tertiary)' };
const SOFT = { color: 'var(--color-text-secondary)' };
const PANEL = {
  background: 'var(--color-bg-secondary)',
  border: '1px solid var(--color-border)',
};
const MAIN_BUTTON =
  'px-4 py-2 rounded-lg text-sm font-medium cursor-pointer disabled:opacity-50 disabled:cursor-default';
const MAIN_STYLE = { background: 'var(--color-accent)', color: 'var(--color-on-accent)' };

function Outcome({ result }: { result: PracticeResult }) {
  if (!result.message) return null;
  const Icon = result.correct ? Check : X;
  const colour = result.correct
    ? 'var(--color-success)'
    : result.readable
      ? 'var(--color-error)'
      : 'var(--color-text-secondary)';
  return (
    <p className="flex items-start gap-2 text-sm" style={{ color: colour }}>
      {result.readable && <Icon size={16} className="mt-0.5 shrink-0" aria-hidden />}
      <span>
        {result.message}
        {result.readable && !result.finished && ' Try once more, or see the working.'}
      </span>
    </p>
  );
}

/** What this answer did to the mistake book. */
function reviewLine({ due, learned }: PracticeResult): string {
  if (learned) return 'You got this kind right after every gap, so it leaves your mistake book.';
  return due ? `This kind of question is in your mistake book. It comes back ${whenDue(due)}.` : '';
}

export function QuestionCard({
  question,
  typed,
  hint,
  result,
  busy,
  onType,
  onCheck,
  onHint,
  onSteps,
  onNext,
  onSimilar,
  onAsk,
}: {
  question: PracticeQuestion;
  typed: string;
  hint: string;
  result: PracticeResult | null;
  busy: boolean;
  onType: (typed: string) => void;
  onCheck: () => void;
  onHint: () => void;
  onSteps: () => void;
  onNext: () => void;
  onSimilar: () => void;
  onAsk: () => void;
}) {
  const finished = !!result?.finished;
  const box = useRef<HTMLInputElement>(null);
  const next = useRef<HTMLButtonElement>(null);
  // Enter alone is enough to go through a set of questions.
  useEffect(() => {
    (finished ? next.current : box.current)?.focus();
  }, [question.id, finished]);

  return (
    <article className="rounded-xl p-5" style={PANEL} aria-label="Practice question">
      <div className="text-xs mb-3" style={MUTED}>
        {question.review && 'Review \u00b7 '}
        {question.chapter} &middot; {question.level}
      </div>
      <p
        className="text-base leading-relaxed whitespace-pre-wrap"
        style={{ color: 'var(--color-text)', overflowWrap: 'anywhere' }}
      >
        {question.prompt}
      </p>

      <form
        className="mt-4"
        onSubmit={(event) => {
          event.preventDefault();
          if (!finished) onCheck();
        }}
      >
        {question.asksFor === 'choice' ? (
          <fieldset className="flex flex-col gap-2" disabled={finished || busy}>
            <legend className="sr-only">Options</legend>
            {question.options.map(({ letter, text }) => (
              <label
                key={letter}
                className="flex items-center gap-3 rounded-lg px-3 py-2 text-sm cursor-pointer"
                style={{
                  color: 'var(--color-text)',
                  border: `1px solid ${typed === letter ? 'var(--color-accent)' : 'var(--color-border)'}`,
                }}
              >
                <input
                  type="radio"
                  name="option"
                  value={letter}
                  checked={typed === letter}
                  onChange={() => onType(letter)}
                />
                {letter}) {text}
              </label>
            ))}
          </fieldset>
        ) : (
          <div className="flex items-center gap-2">
            <input
              ref={box}
              value={typed}
              onChange={(event) => onType(event.target.value)}
              disabled={finished}
              autoComplete="off"
              autoCorrect="off"
              spellCheck={false}
              aria-label={question.unit ? `Your answer in ${question.unit}` : 'Your answer'}
              placeholder={question.asksFor === 'expression' ? 'Like 3x^2 + 2x - 5' : 'Your answer'}
              className="w-56 rounded-lg px-3 py-2 text-sm outline-none focus:border-[var(--color-accent)]"
              style={{
                background: 'var(--color-input-bg)',
                border: '1px solid var(--color-input-border)',
                color: 'var(--color-text)',
              }}
            />
            {question.unit && (
              <span className="text-sm" style={SOFT}>
                {question.unit}
              </span>
            )}
          </div>
        )}

        {!finished && (
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <button
              type="submit"
              className={MAIN_BUTTON}
              style={MAIN_STYLE}
              disabled={busy || !typed.trim()}
            >
              Check
            </button>
            {!hint && (
              <button type="button" className="oj-btn" disabled={busy} onClick={onHint}>
                <Lightbulb size={14} aria-hidden /> Hint
              </button>
            )}
            <button
              type="button"
              className="oj-btn"
              disabled={busy}
              onClick={onSteps}
              title={result?.readable ? undefined : 'This counts as a wrong answer'}
            >
              Show the working
            </button>
          </div>
        )}
      </form>

      {hint && (
        <div className="mt-4 rounded-lg p-3 text-sm" style={{ ...SOFT, background: 'var(--color-accent-subtle)' }}>
          <MathText>{`**Hint:** ${hint}`}</MathText>
        </div>
      )}

      <div role="status" className="mt-4 flex flex-col gap-3 empty:hidden">
        {result && <Outcome result={result} />}
        {result?.finished && (
          <>
            <p className="text-sm" style={{ color: 'var(--color-text)' }}>
              Answer: <strong>{result.answer}</strong>
            </p>
            <ol className="list-decimal pl-5 flex flex-col gap-2 text-sm overflow-x-auto" style={SOFT}>
              {result.steps?.map((step, index) => (
                <li key={index}>
                  <MathText>{step}</MathText>
                </li>
              ))}
            </ol>
            {reviewLine(result) && (
              <p className="text-xs" style={MUTED}>
                {reviewLine(result)}
              </p>
            )}
          </>
        )}
      </div>

      {finished && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <button ref={next} type="button" className={MAIN_BUTTON} style={MAIN_STYLE} disabled={busy} onClick={onNext}>
            Next question
          </button>
          <button type="button" className="oj-btn" disabled={busy} onClick={onSimilar}>
            Another like this
          </button>
          <button type="button" className="oj-btn" onClick={onAsk}>
            Ask Jarvis about this
          </button>
        </div>
      )}
    </article>
  );
}
