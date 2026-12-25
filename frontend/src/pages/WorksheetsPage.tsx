import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { Trash2 } from 'lucide-react';
import { ChapterPicker } from '../components/Worksheets/ChapterPicker';
import { TeachNext } from '../components/Worksheets/TeachNext';
import { usePractice } from '../lib/practice';
import { useAppStore } from '../lib/store';
import {
  howToTeach,
  listWorksheets,
  makeWeakWorksheet,
  makeWorksheet,
  removeWorksheet,
  score,
  type WeakChapter,
  type Worksheet,
  type WorksheetLine,
} from '../lib/worksheets';

const LEVELS = [
  { id: '', name: 'Any level' },
  { id: 'easy', name: 'Easy' },
  { id: 'medium', name: 'Medium' },
  { id: 'hard', name: 'Harder' },
];
const COUNTS = [5, 10, 15, 20, 30, 40];
const FIELD = {
  background: 'var(--color-input-bg)',
  border: '1px solid var(--color-input-border)',
  color: 'var(--color-text)',
};
const SOFT = { color: 'var(--color-text-secondary)' };

export function WorksheetsPage() {
  const { chapters, error: loadError, loadChapters } = usePractice();
  const [chosen, setChosen] = useState<string[]>([]);
  const [level, setLevel] = useState('');
  const [count, setCount] = useState(10);
  const [earlier, setEarlier] = useState<WorksheetLine[]>([]);
  const [weak, setWeak] = useState<WeakChapter[]>([]);
  /** Asked once more, as the answer key of a printed paper goes with it. */
  const [removing, setRemoving] = useState(0);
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

  const refresh = async () => {
    const found = await listWorksheets();
    setEarlier(found.worksheets);
    setWeak(found.weak);
  };
  const open = (making: Promise<Worksheet>) =>
    void run(async () => navigate(`/worksheets/${(await making).number}`));

  useEffect(() => {
    void loadChapters();
    void run(refresh);
  }, [loadChapters]);

  // Chapters without questions of this level stay ticked, but do not count.
  const topics = (chapters ?? [])
    .filter((c) => chosen.includes(c.topic) && (!level || c.levels.some((l) => l.id === level)))
    .map((c) => c.topic);

  return (
    <div className="flex-1 overflow-y-auto px-6 py-10">
      <div className="max-w-2xl mx-auto">
        <header className="mb-6">
          <h1 className="text-lg font-semibold" style={{ color: 'var(--color-text)' }}>
            Worksheets
          </h1>
          <p className="text-sm mt-1" style={SOFT}>
            Choose chapters to get a question paper for the student and an answer key with worked
            steps for you, to print or save as PDF. They are made on this computer; nothing goes to
            Google. Each chapter has 2 to 4 types of question, so a long worksheet on one chapter
            repeats them with new numbers. They suit Class 11&ndash;12 and easier JEE Main.
          </p>
          <p className="text-sm mt-2" style={SOFT}>
            Another chapter, Class 10, Hindi, or questions from your own book? Ask Jarvis in Chat or
            Talk for a worksheet, then press Save under the answer.
          </p>
        </header>

        {(error || loadError) && (
          <p role="alert" className="mb-4 text-sm" style={{ color: 'var(--color-error)' }}>
            {error || loadError}
          </p>
        )}

        <TeachNext
          weak={weak}
          busy={busy}
          onWorksheet={() => open(makeWeakWorksheet())}
          onAsk={(chapter) => {
            setComposerDraft(howToTeach(chapter));
            navigate('/');
          }}
        />

        {chapters && (
          <>
            <ChapterPicker
              chapters={chapters}
              level={level}
              chosen={chosen}
              onChange={setChosen}
            />
            <div className="flex flex-wrap items-center gap-3 text-sm" style={SOFT}>
              <label>
                Level{' '}
                <select
                  value={level}
                  onChange={(event) => setLevel(event.target.value)}
                  className="rounded-lg px-2 py-1.5"
                  style={FIELD}
                >
                  {LEVELS.map(({ id, name }) => (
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
                onClick={() => open(makeWorksheet(topics, level, count))}
              >
                {topics.length ? 'Make the worksheet' : 'Choose a chapter first'}
              </button>
            </div>
          </>
        )}

        {earlier.length > 0 && (
          <section className="mt-10" aria-label="Earlier worksheets">
            <h2 className="text-sm font-semibold mb-2" style={{ color: 'var(--color-text)' }}>
              Earlier worksheets
            </h2>
            <ul className="flex flex-col gap-2">
              {earlier.map((sheet) => (
                <li
                  key={sheet.number}
                  className="flex items-center gap-3 rounded-lg px-3 py-2 text-sm"
                  style={{
                    background: 'var(--color-bg-secondary)',
                    border: '1px solid var(--color-border)',
                  }}
                >
                  <Link
                    to={`/worksheets/${sheet.number}`}
                    className="min-w-0 flex-1"
                    style={{ color: 'var(--color-text)' }}
                  >
                    {sheet.number}. {sheet.title}
                    <span className="block text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                      {new Date(`${sheet.made}T12:00`).toLocaleDateString()} &middot; {sheet.count}{' '}
                      questions
                      {sheet.follows && ` \u00b7 after worksheet ${sheet.follows}`}
                      {score(sheet) && ` \u00b7 ${score(sheet)}`}
                    </span>
                  </Link>
                  <button
                    className="oj-btn"
                    disabled={busy}
                    aria-label={`Remove worksheet ${sheet.number}`}
                    title="Remove"
                    onBlur={() => setRemoving(0)}
                    onClick={() =>
                      removing === sheet.number
                        ? void run(async () => {
                            await removeWorksheet(sheet.number);
                            await refresh();
                          })
                        : setRemoving(sheet.number)
                    }
                  >
                    <Trash2 size={14} aria-hidden />
                    {removing === sheet.number && 'Remove with its answers?'}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}
