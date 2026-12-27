import { useEffect, useState } from 'react';
import { Check } from 'lucide-react';
import { ANSWERS, LEVELS, type BankQuestion, type Change } from '../../lib/question-bank';
import type { Chapter } from '../../lib/worksheets';
import { ConfirmButton } from '../Worksheets/ConfirmButton';
import { ChapterSelect, FIELD } from './ChapterSelect';
import { Pictures } from './Pictures';

const TEXT = { color: 'var(--color-text)' };
const SOFT = { color: 'var(--color-text-secondary)' };

/** One question to look at: is it whole, and is its answer right? */
export function QuestionCard({
  question,
  chapters,
  busy,
  onChange,
  onCut,
  onRemove,
}: {
  question: BankQuestion;
  chapters: Chapter[];
  busy: boolean;
  onChange: (change: Change) => void;
  /** Draw the frame again, around the question or around its solution. */
  onCut: (solution: boolean) => void;
  onRemove: () => void;
}) {
  const [answer, setAnswer] = useState(question.answer);
  useEffect(() => setAnswer(question.answer), [question.answer]);
  const ready = question.state === 'ready';
  const example = ANSWERS.find(({ id }) => id === question.asksFor)?.example;
  const typed = answer.trim() !== question.answer;
  const select = 'rounded-lg px-2 py-1.5 text-sm';
  return (
    <li
      className="rounded-xl p-4"
      style={{
        background: 'var(--color-bg-secondary)',
        border: `1px solid ${ready ? 'var(--color-accent)' : 'var(--color-border)'}`,
      }}
    >
      <div className="flex items-baseline gap-2 text-sm" style={TEXT}>
        <h2 className="font-semibold">Question {question.number}</h2>
        <span className="text-xs" style={SOFT}>
          page {question.page}
        </span>
      </div>
      {question.missing.length > 0 && (
        <p className="mt-1 text-xs" style={{ color: 'var(--color-error)' }}>
          Question {question.missing.join(', ')} was not found. It may be in this picture: then cut
          this one again, and the other one by hand.
        </p>
      )}
      <div className="mt-2 overflow-x-auto rounded-lg bg-white p-3">
        <Pictures pictures={question.pictures} label={`Question ${question.number}`} />
      </div>
      {question.solution.length > 0 && (
        <details className="mt-2 text-sm" style={SOFT}>
          <summary className="cursor-pointer">Its solution</summary>
          <div className="mt-2 overflow-x-auto rounded-lg bg-white p-3">
            <Pictures pictures={question.solution} label={`Solution ${question.number}`} />
          </div>
        </details>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm" style={SOFT}>
        <select
          aria-label="Kind of answer"
          className={select}
          style={FIELD}
          value={question.asksFor}
          disabled={busy}
          onChange={(event) => onChange({ asksFor: event.target.value as BankQuestion['asksFor'] })}
        >
          {ANSWERS.map(({ id, name }) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
        <form
          className="flex items-center gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            onChange({ answer });
          }}
        >
          <label>
            Answer{' '}
            <input
              value={answer}
              placeholder={`e.g. ${example}`}
              onChange={(event) => setAnswer(event.target.value)}
              className={`${select} w-24`}
              style={FIELD}
            />
          </label>
          {typed && (
            <button className="oj-btn" disabled={busy}>
              Save
            </button>
          )}
        </form>
        <ChapterSelect
          label="Chapter"
          className="w-60"
          chapters={chapters}
          value={question.chapter}
          disabled={busy}
          onChange={(chapter) => onChange({ chapter })}
        >
          <option value="">Choose the chapter</option>
        </ChapterSelect>
        <select
          aria-label="Level"
          className={select}
          style={FIELD}
          value={question.level}
          disabled={busy}
          onChange={(event) => onChange({ level: event.target.value as BankQuestion['level'] })}
        >
          {LEVELS.map(({ id, name }) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {ready ? (
          <>
            <span
              className="flex items-center gap-1 text-xs"
              style={{ color: 'var(--color-accent)' }}
            >
              <Check size={14} aria-hidden /> Ready for worksheets
            </span>
            <button className="oj-btn" disabled={busy} onClick={() => onChange({ ready: false })}>
              Do not use
            </button>
          </>
        ) : (
          <button
            className="oj-btn"
            disabled={busy || (!answer.trim() && question.lacks === 'answer') || !question.chapter}
            onClick={() => onChange({ ...(typed && { answer }), ready: true })}
          >
            <Check size={14} aria-hidden /> It is right, use it
          </button>
        )}
        <button className="oj-btn" disabled={busy} onClick={() => onCut(false)}>
          Cut again
        </button>
        <button className="oj-btn" disabled={busy} onClick={() => onCut(true)}>
          {question.solution.length ? 'Cut solution again' : 'Add a solution'}
        </button>
        <ConfirmButton
          label={`Remove question ${question.number}`}
          question="Remove it?"
          busy={busy}
          onConfirm={onRemove}
        />
      </div>
    </li>
  );
}
