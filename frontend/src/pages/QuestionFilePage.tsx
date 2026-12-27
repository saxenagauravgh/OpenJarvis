import { useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router';
import { ArrowLeft, CheckCheck, Scissors } from 'lucide-react';
import { toast } from 'sonner';
import { KeyEntry } from '../components/QuestionBank/KeyEntry';
import { PageCutter } from '../components/QuestionBank/PageCutter';
import { QuestionCard } from '../components/QuestionBank/QuestionCard';
import {
  allowAll,
  AT_ONCE,
  changeQuestion,
  getFile,
  giveAnswers,
  removeQuestion,
  replaced,
  type BankQuestion,
  type FileView,
} from '../lib/question-bank';
import { getChapters, type Chapter } from '../lib/worksheets';
import { howFar } from './QuestionBankPage';

const TEXT = { color: 'var(--color-text)' };
const SOFT = { color: 'var(--color-text-secondary)' };
const SHOW = [
  { id: '', name: 'All' },
  { id: 'new', name: 'To check' },
  { id: 'ready', name: 'Ready' },
] as const;

/** The questions of one file, to check them before they are printed. */
export function QuestionFilePage() {
  const id = Number(useParams().file);
  const [file, setFile] = useState<FileView | null>(null);
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [only, setOnly] = useState<(typeof SHOW)[number]['id']>('');
  /** What is being cut out: something new, or a question or its solution again. */
  const [cutting, setCutting] = useState<{ question?: BankQuestion; solution?: boolean } | null>(
    null,
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const top = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError('');
    try {
      await work();
    } catch (problem) {
      const message = problem instanceof Error ? problem.message : 'That did not work.';
      setError(message);
      toast.error(message); // the top of a long page may be out of sight
    } finally {
      setBusy(false);
    }
  };
  const show = async (start = file?.start ?? 0, which = only) => {
    const found = await getFile(id, start, which);
    // The last page can be empty after its questions were removed.
    if (!found.questions.length && start > 0) return show(0, which);
    setFile(found);
  };
  const turn = (start: number) =>
    void run(async () => {
      await show(start);
      top.current?.scrollIntoView();
    });

  useEffect(() => {
    void run(async () => {
      const [, all] = await Promise.all([show(0, ''), getChapters()]);
      setChapters(all);
    });
  }, [id]);

  const complete = file ? file.new - file.lacking : 0;
  const end = file ? file.start + file.questions.length : 0;

  return (
    <div className="flex-1 overflow-y-auto px-6 py-10">
      <div ref={top} className="max-w-3xl mx-auto">
        <button className="oj-btn mb-4" onClick={() => navigate('/worksheets/bank')}>
          <ArrowLeft size={14} aria-hidden /> My question bank
        </button>
        {error && (
          <p role="alert" className="mb-4 text-sm" style={{ color: 'var(--color-error)' }}>
            {error}
          </p>
        )}
        {file && (
          <>
            <header className="mb-4">
              <h1 className="text-lg font-semibold break-words" style={TEXT}>
                {file.name}
              </h1>
              <p className="mt-1 text-sm" style={SOFT}>
                {file.ready + file.new > 0
                  ? `${howFar(file)}. Is each question whole, and is its answer right? Only what you allow is printed.`
                  : 'Jarvis found no questions by itself. You can cut them out by hand.'}
              </p>
            </header>
            <div className="mb-4 flex flex-wrap items-center gap-2">
              {complete > 0 && (
                <button
                  className="oj-btn"
                  disabled={busy}
                  title="Those with an answer and a chapter"
                  onClick={() =>
                    void run(async () => {
                      const { allowed, left } = await allowAll(id);
                      await show();
                      toast.success(
                        `${allowed} ready for worksheets.` +
                          (left ? ` ${left} still need an answer or a chapter.` : ''),
                      );
                    })
                  }
                >
                  <CheckCheck size={14} aria-hidden /> I looked: all {complete} with an answer are
                  right
                </button>
              )}
              <button className="oj-btn" disabled={busy} onClick={() => setCutting({})}>
                <Scissors size={14} aria-hidden /> Cut one out by hand
              </button>
            </div>
            {file.count + file.new > 0 && (
              <KeyEntry
                busy={busy}
                onGive={(answers) =>
                  void run(async () => {
                    const check = await giveAnswers(id, answers);
                    await show();
                    if (check.length) {
                      setError(
                        `Look at ${check.join(', ')} again: the number is not in this file or is ` +
                          'there twice, or the answer was another one before.',
                      );
                    }
                  })
                }
              />
            )}
            {cutting && !cutting.question && (
              <PageCutter
                file={id}
                onClose={() => setCutting(null)}
                onDone={() => {
                  setCutting(null);
                  void run(() => show());
                }}
              />
            )}
            <div role="group" aria-label="Show" className="mb-3 flex gap-2">
              {SHOW.map(({ id: which, name }) => (
                <button
                  key={which}
                  aria-pressed={only === which}
                  disabled={busy}
                  onClick={() => {
                    setOnly(which);
                    void run(() => show(0, which));
                  }}
                  className="px-3 py-1 rounded-full text-xs cursor-pointer"
                  style={{
                    background: only === which ? 'var(--color-accent-subtle)' : 'transparent',
                    border: `1px solid ${only === which ? 'var(--color-accent)' : 'var(--color-border)'}`,
                    color: only === which ? 'var(--color-accent)' : 'var(--color-text-secondary)',
                  }}
                >
                  {name}
                </button>
              ))}
            </div>
            <ul className="flex flex-col gap-4">
              {file.questions.map((question) =>
                cutting?.question?.id === question.id ? (
                  <li key={question.id}>
                    <PageCutter
                      file={id}
                      question={question}
                      solution={cutting.solution}
                      onClose={() => setCutting(null)}
                      onDone={() => {
                        setCutting(null);
                        void run(() => show());
                      }}
                    />
                  </li>
                ) : (
                  <QuestionCard
                    key={question.id}
                    question={question}
                    chapters={chapters}
                    busy={busy}
                    onChange={(change) =>
                      void run(async () => {
                        setFile(replaced(file, await changeQuestion(question.id, change)));
                      })
                    }
                    onCut={(solution) => setCutting({ question, solution })}
                    onRemove={() =>
                      void run(async () => {
                        await removeQuestion(question.id);
                        await show();
                      })
                    }
                  />
                ),
              )}
            </ul>
            {!file.questions.length && file.ready + file.new > 0 && (
              <p className="text-sm" style={SOFT}>
                Nothing here.
              </p>
            )}
            {file.count > file.questions.length && (
              <div className="mt-6 flex items-center gap-3 text-sm" style={SOFT}>
                <button
                  className="oj-btn"
                  disabled={busy || !file.start}
                  onClick={() => turn(Math.max(0, file.start - AT_ONCE))}
                >
                  Before
                </button>
                {file.start + 1}&ndash;{end} of {file.count}
                <button
                  className="oj-btn"
                  disabled={busy || end >= file.count}
                  onClick={() => turn(end)}
                >
                  Next
                </button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
