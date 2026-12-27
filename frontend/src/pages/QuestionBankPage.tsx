import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { ArrowLeft, FilePlus } from 'lucide-react';
import { ChapterSelect, FIELD } from '../components/QuestionBank/ChapterSelect';
import { ConfirmButton } from '../components/Worksheets/ConfirmButton';
import {
  addFile,
  getBank,
  getWorking,
  LEVELS,
  removeFile,
  type Bank,
  type BankFile,
  type BankLevel,
  type Working,
} from '../lib/question-bank';
import { getChapters, type Chapter } from '../lib/worksheets';

const TEXT = { color: 'var(--color-text)' };
const SOFT = { color: 'var(--color-text-secondary)' };
const FAINT = { color: 'var(--color-text-tertiary)' };
const TYPES = '.pdf,.docx,.doc,.png,.jpg,.jpeg,.webp,application/pdf,image/*';
/** Before the name of a subject, for a file with several of its chapters. */
const MIXED = 'mixed:';
const EVERY = 1000;

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** "24 ready, 6 to check". */
export const howFar = ({ ready, new: left }: Pick<BankFile, 'ready' | 'new'>): string =>
  [ready && `${ready} ready`, left && `${left} to check`].filter(Boolean).join(', ') ||
  'no questions yet';

/** The teacher's own files: add one, and see what is in the bank. */
export function QuestionBankPage() {
  const [bank, setBank] = useState<Bank | null>(null);
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [chapter, setChapter] = useState('');
  const [level, setLevel] = useState<BankLevel>('main');
  const [working, setWorking] = useState<Working | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const choose = useRef<HTMLInputElement>(null);
  const open = useRef(true);
  const navigate = useNavigate();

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

  /** Waits until the file is read, and then shows its questions. */
  const follow = async (now: Working | null) => {
    while (now?.busy && open.current) {
      setWorking(now);
      await wait(EVERY);
      now = await getWorking();
    }
    if (!open.current) return;
    setWorking(null);
    if (now?.error) setError(now.error);
    else if (now?.file) navigate(`/worksheets/bank/${now.file}`);
  };

  useEffect(() => {
    open.current = true;
    void run(async () => {
      const [found, all] = await Promise.all([getBank(), getChapters()]);
      setBank(found);
      setChapters(all);
      if (found.working?.busy) await follow(found.working);
    });
    return () => {
      open.current = false;
    };
  }, []);

  const add = (file: File) =>
    void run(async () => {
      const mixed = chapter.startsWith(MIXED);
      const about = {
        chapter: mixed ? '' : chapter,
        subject: mixed ? chapter.slice(MIXED.length) : '',
        level,
      };
      await follow(await addFile(file, about));
    });

  const names = Object.fromEntries(chapters.map(({ id, name }) => [id, name]));
  const levels = Object.fromEntries(LEVELS.map(({ id, name }) => [id, name]));
  const inBank = Object.entries(bank?.chapters ?? {});

  return (
    <div className="flex-1 overflow-y-auto px-6 py-10">
      <div className="max-w-2xl mx-auto">
        <button className="oj-btn mb-4" onClick={() => navigate('/worksheets')}>
          <ArrowLeft size={14} aria-hidden /> Worksheets
        </button>
        <header className="mb-6">
          <h1 className="text-lg font-semibold" style={TEXT}>
            My question bank
          </h1>
          <p className="mt-1 text-sm" style={SOFT}>
            Add your own question papers. Jarvis cuts out each question as a picture, so formulas
            and figures stay exactly as they are. You check them once, and then they can go on any
            worksheet. This happens on this computer; nothing goes to Google.
          </p>
        </header>

        {error && (
          <p role="alert" className="mb-4 text-sm" style={{ color: 'var(--color-error)' }}>
            {error}
          </p>
        )}

        <section aria-label="Add a file" className="mb-8 rounded-xl p-4" style={{
          background: 'var(--color-bg-secondary)',
          border: '1px solid var(--color-border)',
        }}>
          <div className="flex flex-wrap items-center gap-3 text-sm" style={SOFT}>
            <ChapterSelect
              label="Chapter of the file"
              className="w-64"
              chapters={chapters}
              value={chapter}
              disabled={busy}
              onChange={setChapter}
            >
              <option value="">Several chapters</option>
              {[...new Set(chapters.map((c) => c.subject))].map((subject) => (
                <option key={subject} value={`${MIXED}${subject}`}>
                  Several chapters of {subject}
                </option>
              ))}
            </ChapterSelect>
            <label>
              Level{' '}
              <select
                value={level}
                disabled={busy}
                onChange={(event) => setLevel(event.target.value as BankLevel)}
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
            <input
              ref={choose}
              type="file"
              accept={TYPES}
              hidden
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = ''; // so that the same file can be chosen again
                if (file) add(file);
              }}
            />
            <button
              className="ml-auto flex items-center gap-2 rounded-lg px-4 py-2 font-medium cursor-pointer disabled:cursor-default disabled:opacity-50"
              style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}
              disabled={busy}
              onClick={() => choose.current?.click()}
            >
              <FilePlus size={14} aria-hidden /> Add a file
            </button>
          </div>
          {working ? (
            <p role="status" className="mt-3 text-sm" style={TEXT}>
              Reading {working.name}
              {working.pages > 0 && `: page ${working.page} of ${working.pages}`}&hellip;
              <span className="block text-xs" style={SOFT}>
                A scan takes a few seconds for each page. You can leave this page meanwhile.
              </span>
            </p>
          ) : (
            <p className="mt-3 text-xs" style={FAINT}>
              A PDF, a Word file, a scan or a photo, up to 100 pages. For several chapters Jarvis
              suggests the chapter of each question. Add only papers that you may copy for your
              students, and none with a student&rsquo;s name on it.
            </p>
          )}
        </section>

        {bank && bank.files.length > 0 && (
          <section aria-label="Files" className="mb-8">
            <h2 className="mb-2 text-sm font-semibold" style={TEXT}>
              Files
            </h2>
            <ul className="flex flex-col gap-2">
              {bank.files.map((file) => (
                <li
                  key={file.id}
                  className="flex items-center gap-3 rounded-lg px-3 py-2 text-sm"
                  style={{
                    background: 'var(--color-bg-secondary)',
                    border: '1px solid var(--color-border)',
                  }}
                >
                  <Link to={`/worksheets/bank/${file.id}`} className="min-w-0 flex-1" style={TEXT}>
                    <span className="break-words">{file.name}</span>
                    <span className="block text-xs" style={FAINT}>
                      {howFar(file)} &middot; {names[file.chapter] ?? 'several chapters'} &middot;{' '}
                      {levels[file.level]}
                    </span>
                  </Link>
                  <ConfirmButton
                    label={`Remove ${file.name}`}
                    question="Remove with its questions?"
                    busy={busy}
                    onConfirm={() =>
                      void run(async () => {
                        await removeFile(file.id);
                        setBank(await getBank());
                      })
                    }
                  />
                </li>
              ))}
            </ul>
            <p className="mt-2 text-xs" style={FAINT}>
              Removing a file here does not touch your own copy of it, or worksheets that were made.
            </p>
          </section>
        )}

        {bank && inBank.length > 0 && (
          <section aria-label="Ready for worksheets">
            <h2 className="mb-2 text-sm font-semibold" style={TEXT}>
              Ready for worksheets: {bank.ready}
            </h2>
            <ul className="flex flex-col gap-1 text-sm" style={SOFT}>
              {inBank.map(([id, counts]) => (
                <li key={id}>
                  {names[id]}:{' '}
                  {LEVELS.filter((l) => counts[l.id])
                    .map((l) => `${counts[l.id]} ${l.name}`)
                    .join(', ')}
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}
