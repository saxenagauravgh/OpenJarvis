import { useState } from 'react';
import { Link } from 'react-router';
import { LEVELS as BANK_LEVELS, type Bank } from '../../lib/question-bank';
import type { PracticeChapter } from '../../lib/practice';
import type { Chapter, Source } from '../../lib/worksheets';
import { ChapterPicker, type ChapterToPick } from './ChapterPicker';

const LEVELS: Record<Source, { id: string; name: string }[]> = {
  jarvis: [
    { id: '', name: 'Any level' },
    { id: 'easy', name: 'Easy' },
    { id: 'medium', name: 'Medium' },
    { id: 'hard', name: 'Harder (easy JEE Main)' },
  ],
  bank: [{ id: '', name: 'Any level' }, ...BANK_LEVELS],
};
const SOURCES: { id: Source; name: string }[] = [
  { id: 'jarvis', name: 'Jarvis\u2019s own' },
  { id: 'bank', name: 'My question bank' },
];
const COUNTS = [5, 10, 15, 20, 30, 40];
const FIELD = {
  background: 'var(--color-input-bg)',
  border: '1px solid var(--color-input-border)',
  color: 'var(--color-text)',
};
const SOFT = { color: 'var(--color-text-secondary)' };

/** The chapters of which the bank has questions, with how many. */
export function chaptersInBank(bank: Bank, all: Chapter[]): ChapterToPick[] {
  return all
    .filter(({ id }) => bank.chapters[id])
    .map(({ id, name, subject }) => {
      const counts = bank.chapters[id];
      const total = Object.values(counts).reduce((sum, n) => sum + n, 0);
      return {
        topic: id,
        name,
        subject,
        levels: BANK_LEVELS.filter((level) => counts[level.id]),
        note: `${total} question${total === 1 ? '' : 's'}`,
      };
    });
}

/** Chooses what a new worksheet is made of. */
export function NewSheet({
  own,
  bank,
  all,
  busy,
  forStudent,
  onMake,
}: {
  /** The chapters of Jarvis's own questions. */
  own: PracticeChapter[];
  bank: Bank | null;
  /** Every chapter of the syllabus. */
  all: Chapter[];
  busy: boolean;
  /** The letter of the student, if there are several. */
  forStudent: string;
  onMake: (topics: string[], level: string, count: number, source: Source) => void;
}) {
  const [picked, setPicked] = useState<Source>('jarvis');
  const [chosen, setChosen] = useState<string[]>([]);
  const [level, setLevel] = useState('');
  const [count, setCount] = useState(10);
  const source = bank?.ready ? picked : 'jarvis';
  const chapters =
    source === 'bank' && bank
      ? chaptersInBank(bank, all)
      : own.map((c) => ({ ...c, note: `Class ${c.class}` }));
  // Chapters without questions of this level stay ticked, but do not count.
  const topics = chapters
    .filter((c) => chosen.includes(c.topic) && (!level || c.levels.some((l) => l.id === level)))
    .map((c) => c.topic);

  return (
    <section aria-label="A new worksheet">
      <h2 className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>
        A new worksheet
      </h2>
      {bank && bank.ready > 0 && (
        <div role="group" aria-label="Questions from" className="mt-2 flex flex-wrap items-center gap-2">
          <span className="text-sm" style={SOFT}>
            Questions from
          </span>
          {SOURCES.map(({ id, name }) => (
            <button
              key={id}
              aria-pressed={source === id}
              onClick={() => {
                setPicked(id);
                setLevel(''); // the two have levels of their own
              }}
              className="px-3 py-1 rounded-full text-xs cursor-pointer"
              style={{
                background: source === id ? 'var(--color-accent-subtle)' : 'transparent',
                border: `1px solid ${source === id ? 'var(--color-accent)' : 'var(--color-border)'}`,
                color: source === id ? 'var(--color-accent)' : 'var(--color-text-secondary)',
              }}
            >
              {name}
            </button>
          ))}
        </div>
      )}
      <p className="mt-2 mb-4 text-sm" style={SOFT}>
        {source === 'bank' ? (
          <>
            Questions that this student has not had yet come first.{' '}
            <Link to="/worksheets/bank" className="underline">
              Add more files
            </Link>
          </>
        ) : (
          <>
            Choose chapters to get a question paper and an answer key with worked steps. They suit
            Class 11&ndash;12 and easier JEE Main. For harder questions, or other chapters, add your
            own papers to{' '}
            <Link to="/worksheets/bank" className="underline">
              My question bank
            </Link>
            . Or ask Jarvis in Chat or Talk for a worksheet, then press Save under the answer.
          </>
        )}
      </p>
      <ChapterPicker chapters={chapters} level={level} chosen={chosen} onChange={setChosen} />
      <div className="flex flex-wrap items-center gap-3 text-sm" style={SOFT}>
        <label>
          Level{' '}
          <select
            value={level}
            onChange={(event) => setLevel(event.target.value)}
            className="rounded-lg px-2 py-1.5"
            style={FIELD}
          >
            {LEVELS[source].map(({ id, name }) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Questions{' '}
          <select
            value={count}
            onChange={(event) => setCount(Number(event.target.value))}
            className="rounded-lg px-2 py-1.5"
            style={FIELD}
          >
            {COUNTS.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        <button
          className="ml-auto px-4 py-2 rounded-lg font-medium cursor-pointer disabled:opacity-50 disabled:cursor-default"
          style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}
          disabled={busy || !topics.length}
          onClick={() => onMake(topics, level, count, source)}
        >
          {!topics.length
            ? 'Choose a chapter first'
            : forStudent
              ? `Make it for Student ${forStudent}`
              : 'Make the worksheet'}
        </button>
      </div>
    </section>
  );
}
