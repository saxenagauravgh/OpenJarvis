import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router';
import { ArrowLeft } from 'lucide-react';
import { AnswerMarks } from '../components/Worksheets/AnswerMarks';
import { useAppStore } from '../lib/store';
import {
  askForQuestions,
  getChapters,
  getTest,
  lastStudent,
  lostByChapter,
  lostOf,
  mainMarks,
  makeSheetAfterTest,
  NO_MARKS,
  saveTest,
  score,
  type Chapter,
  type Exam,
  type Marks,
  type TestEntry,
} from '../lib/worksheets';

const EXAMS: { id: Exam; name: string }[] = [
  { id: 'main', name: 'JEE Main' },
  { id: 'advanced', name: 'JEE Advanced' },
  { id: 'other', name: 'Another test' },
];
const MOST = 200;
const FIELD = {
  background: 'var(--color-input-bg)',
  border: '1px solid var(--color-input-border)',
  color: 'var(--color-text)',
};
const TEXT = { color: 'var(--color-text)' };
const SOFT = { color: 'var(--color-text-secondary)' };

const empty = (): TestEntry => ({
  student: lastStudent(),
  name: '',
  exam: 'main',
  count: 75,
  marks: NO_MARKS,
  chapters: {},
});

/** Without the questions that a shorter test no longer has. */
const upTo = (marks: Marks, count: number): Marks => ({
  ...marks,
  wrong: marks.wrong.filter((n) => n <= count),
  skipped: marks.skipped.filter((n) => n <= count),
});

/** The results of a test from elsewhere: which questions were lost, in which chapter, and why. */
export function TestPage() {
  const { number } = useParams();
  const known = Number(number) || 0; // "new" is a test that is not saved yet
  const [test, setTest] = useState<TestEntry | null>(null);
  const [saved, setSaved] = useState(false);
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const navigate = useNavigate();
  const setComposerDraft = useAppStore((state) => state.setComposerDraft);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError('');
    try {
      await work();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : 'That did not work.');
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    void run(async () => {
      setChapters(await getChapters());
      setTest(known ? await getTest(known) : empty());
      setSaved(known > 0);
    });
  }, [known]);

  const change = (part: Partial<TestEntry>) => {
    setTest((now) => now && { ...now, ...part });
    setSaved(false);
  };

  const save = (entry: TestEntry) =>
    void run(async () => {
      const kept = await saveTest(entry, known);
      setTest(kept);
      setSaved(true);
      if (!known) navigate(`/worksheets/tests/${kept.number}`, { replace: true });
    });

  const used = Object.values(test?.chapters ?? {});
  const shown = chapters.filter(
    (c) => test?.exam !== 'main' || !c.advancedOnly || used.includes(c.id),
  );
  const subjects = [...new Set(shown.map((c) => c.subject))];
  const choice = (n: number, entry: TestEntry) => (
    <select
      aria-label={`Chapter of question ${n}`}
      value={entry.chapters[n] ?? ''}
      disabled={busy}
      onChange={(event) =>
        change({ chapters: { ...entry.chapters, [n]: event.target.value } })
      }
      className="w-full rounded-lg px-2 py-1.5 text-xs"
      style={FIELD}
    >
      <option value="">Which chapter?</option>
      {subjects.map((subject) => (
        <optgroup key={subject} label={subject}>
          {shown
            .filter((c) => c.subject === subject)
            .map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
        </optgroup>
      ))}
    </select>
  );

  const lost = test ? lostOf(test.marks) : [];
  const without = lost.filter((n) => !test?.chapters[n]).length;
  const inChapters = test ? lostByChapter(test, chapters) : [];
  return (
    <div className="flex-1 overflow-y-auto px-6 py-10">
      <div className="max-w-2xl mx-auto">
        <button className="oj-btn mb-4" onClick={() => navigate('/worksheets')}>
          <ArrowLeft size={14} aria-hidden /> All worksheets
        </button>
        {error && (
          <p role="alert" className="mb-4 text-sm" style={{ color: 'var(--color-error)' }}>
            {error}
          </p>
        )}
        {test && (
          <>
            <h1 className="text-lg font-semibold" style={TEXT}>
              Results of a test: Student {test.student}
            </h1>
            <p className="mt-1 text-sm" style={SOFT}>
              For a test that was not made here, such as an official mock test. The results stay on
              this computer.
            </p>
            <div className="mt-5 flex flex-wrap items-end gap-3 text-xs" style={SOFT}>
              <label className="min-w-52 flex-1">
                Name of the test, not of the student
                <input
                  value={test.name}
                  maxLength={80}
                  placeholder="Mock test 3"
                  onChange={(event) => change({ name: event.target.value })}
                  className="mt-1 w-full rounded-lg px-3 py-2 text-sm"
                  style={FIELD}
                />
              </label>
              <label>
                Exam
                <select
                  value={test.exam}
                  onChange={(event) => change({ exam: event.target.value as Exam })}
                  className="mt-1 block rounded-lg px-2 py-2 text-sm"
                  style={FIELD}
                >
                  {EXAMS.map(({ id, name }) => (
                    <option key={id} value={id}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Questions
                <input
                  type="number"
                  min={1}
                  max={MOST}
                  value={test.count || ''}
                  onChange={(event) => {
                    const count = Math.min(MOST, Math.max(0, Number(event.target.value) || 0));
                    change({ count });
                  }}
                  onBlur={() => {
                    const count = test.count || 1;
                    change({ count, marks: upTo(test.marks, count) });
                  }}
                  className="mt-1 block w-24 rounded-lg px-3 py-2 text-sm"
                  style={FIELD}
                />
              </label>
            </div>
            <section
              aria-label="Marking"
              className="mt-6 rounded-xl p-5"
              style={{
                background: 'var(--color-bg-secondary)',
                border: '1px solid var(--color-border)',
              }}
            >
              <h2 className="text-sm font-semibold" style={TEXT}>
                Which questions were lost?
              </h2>
              <AnswerMarks
                numbers={Array.from({ length: test.count }, (_, index) => index + 1)}
                marks={test.marks}
                busy={busy}
                onChange={(marks) => change({ marks })}
                about={(n) => choice(n, test)}
              />
              {saved ? (
                <div role="status" className="mt-4 text-sm" style={TEXT}>
                  <p className="font-medium">{score(test)}</p>
                  {test.exam === 'main' && (
                    <p style={SOFT}>
                      With +4 for right and &minus;1 for wrong: {mainMarks(test.count, test.marks)}
                    </p>
                  )}
                  <ul className="mt-2" style={SOFT}>
                    {inChapters.map((c) => (
                      <li key={c.id} className="flex flex-wrap items-center gap-2 py-1">
                        <span>
                          {c.name}: {c.lost} lost
                        </span>
                        {!c.hasQuestions && (
                          <button
                            className="oj-btn"
                            onClick={() => {
                              setComposerDraft(askForQuestions(c.name, test.exam));
                              navigate('/');
                            }}
                          >
                            Ask for questions
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                  {inChapters.some((c) => c.hasQuestions) && (
                    <button
                      className="oj-btn mt-3"
                      disabled={busy}
                      onClick={() =>
                        void run(async () => {
                          const next = await makeSheetAfterTest(known);
                          navigate(`/worksheets/${next.number}`);
                        })
                      }
                    >
                      Make the next sheet
                    </button>
                  )}
                  {inChapters.some((c) => !c.hasQuestions) && (
                    <p className="mt-2 text-xs" style={SOFT}>
                      There are no questions yet where you see &ldquo;Ask for questions&rdquo;. The AI writes some,
          but its answers can be wrong: solve each question before you print it. Or add your own
          papers to My question bank.
                    </p>
                  )}
                </div>
              ) : (
                <div className="mt-4">
                  <button
                    className="oj-btn"
                    disabled={busy || !test.name.trim() || !test.count}
                    onClick={() => save({ ...test, marks: upTo(test.marks, test.count) })}
                  >
                    {lost.length ? `Save: ${lost.length} lost` : 'Save: all right'}
                  </button>
                  {!test.name.trim() && (
                    <p className="mt-1 text-xs" style={SOFT}>
                      Give the test a name first.
                    </p>
                  )}
                </div>
              )}
              {without > 0 && (
                <p className="mt-2 text-xs" style={SOFT}>
                  {without} of the lost questions {without === 1 ? 'has' : 'have'} no chapter yet.
                  Only those with a chapter count for what to teach next.
                </p>
              )}
            </section>
          </>
        )}
      </div>
    </div>
  );
}
