import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { ClipboardList, Library } from 'lucide-react';
import { toast } from 'sonner';
import { ConfirmButton } from '../components/Worksheets/ConfirmButton';
import { NewSheet } from '../components/Worksheets/NewSheet';
import { StudentPicker } from '../components/Worksheets/StudentPicker';
import { TeachNext } from '../components/Worksheets/TeachNext';
import { usePractice } from '../lib/practice';
import { getBank, type Bank } from '../lib/question-bank';
import { useAppStore } from '../lib/store';
import {
  addStudent,
  askForQuestions,
  getChapters,
  getOverview,
  howToTeach,
  lastStudent,
  mainMarks,
  makeWeakWorksheet,
  makeWorksheet,
  rememberStudent,
  removeStudent,
  removeTest,
  removeWorksheet,
  score,
  setTaught,
  type Chapter,
  type Overview,
  type WeakChapter,
  type Worksheet,
} from '../lib/worksheets';

const ROW = {
  background: 'var(--color-bg-secondary)',
  border: '1px solid var(--color-border)',
};
const SOFT = { color: 'var(--color-text-secondary)' };
const FAINT = { color: 'var(--color-text-tertiary)' };

const day = (made: string) => new Date(`${made}T12:00`).toLocaleDateString();

export function WorksheetsPage() {
  const { chapters, error: loadError, loadChapters } = usePractice();
  const [bank, setBank] = useState<Bank | null>(null);
  const [all, setAll] = useState<Chapter[]>([]);
  const [overview, setOverview] = useState<Overview | null>(null);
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

  const show = async (code: string) => {
    const found = await getOverview(code);
    rememberStudent(found.student); // another one, if *code* was removed
    setOverview(found);
  };
  const student = overview?.student ?? lastStudent();
  const several = (overview?.students.length ?? 1) > 1;
  const open = (making: Promise<Worksheet>, asked = 0) =>
    void run(async () => navigate(`/worksheets/${(await making).number}`, { state: { asked } }));
  const ask = (draft: string) => {
    setComposerDraft(draft);
    navigate('/');
  };
  const teach = ({ chapter, name }: WeakChapter) =>
    void run(async () => {
      await setTaught(student, chapter);
      await show(student);
      toast.success(`${name} is off the list until it goes badly again.`, {
        action: {
          label: 'Undo',
          onClick: () =>
            void run(async () => {
              await setTaught(student, chapter, false);
              await show(student);
            }),
        },
      });
    });

  useEffect(() => {
    void loadChapters();
    void run(async () => {
      await show(lastStudent());
      const [found, everyChapter] = await Promise.all([getBank(), getChapters()]);
      setBank(found);
      setAll(everyChapter);
    });
  }, [loadChapters]);

  return (
    <div className="flex-1 overflow-y-auto px-6 py-10">
      <div className="max-w-2xl mx-auto">
        <header className="mb-6">
          <h1 className="text-lg font-semibold" style={{ color: 'var(--color-text)' }}>
            Worksheets
          </h1>
          <p className="text-sm mt-1" style={SOFT}>
            Give a sheet or a test, enter what was lost, and get the right next sheet. Everything
            here stays on this computer; nothing goes to Google.
          </p>
        </header>

        {(error || loadError) && (
          <p role="alert" className="mb-4 text-sm" style={{ color: 'var(--color-error)' }}>
            {error || loadError}
          </p>
        )}

        {overview && (
          <section aria-label="Students" className="mb-6">
            <StudentPicker
              students={overview.students}
              student={student}
              busy={busy}
              onChoose={(code) => void run(() => show(code))}
              onAdd={() => void run(async () => show(await addStudent()))}
              onRemove={
                several
                  ? () =>
                      void run(async () => {
                        await removeStudent(student);
                        await show('');
                      })
                  : undefined
              }
            />
            <p className="mt-2 text-xs" style={FAINT}>
              Jarvis knows students only by a letter. Keep your own list of who is who.
            </p>
          </section>
        )}

        {overview && (
          <TeachNext
            student={several ? student : ''}
            weak={overview.weak}
            why={overview.why}
            busy={busy}
            onWorksheet={() => open(makeWeakWorksheet(student))}
            onAsk={(chapter) => ask(howToTeach(chapter))}
            onAskQuestions={({ name }) => ask(askForQuestions(name))}
            onTaught={teach}
          />
        )}

        <section aria-label="A test from elsewhere" className="mb-8">
          <h2 className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>
            After a test from elsewhere
          </h2>
          <p className="mt-1 mb-2 text-sm" style={SOFT}>
            An official mock test, a past paper or a test of a coaching class: enter the questions
            that were lost.
          </p>
          <button
            className="oj-btn"
            disabled={busy || !overview}
            onClick={() => navigate('/worksheets/tests/new')}
          >
            <ClipboardList size={14} aria-hidden /> Enter test results
          </button>
        </section>

        <section aria-label="My question bank" className="mb-8">
          <h2 className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>
            My question bank
          </h2>
          <p className="mt-1 mb-2 text-sm" style={SOFT}>
            {bank?.ready
              ? `${bank.ready} questions from your own papers are ready for worksheets.`
              : 'Put your own question papers in, and make worksheets and follow-up sheets from them.'}
          </p>
          <button className="oj-btn" onClick={() => navigate('/worksheets/bank')}>
            <Library size={14} aria-hidden /> {bank?.files.length ? 'Open it' : 'Add question papers'}
          </button>
        </section>

        {chapters && (
          <NewSheet
            own={chapters}
            bank={bank}
            all={all}
            busy={busy}
            forStudent={several ? student : ''}
            onMake={(topics, level, count, source) =>
              open(makeWorksheet(topics, level, count, student, source), count)
            }
          />
        )}

        {overview && overview.tests.length > 0 && (
          <section className="mt-10" aria-label="Tests from elsewhere">
            <h2 className="text-sm font-semibold mb-2" style={{ color: 'var(--color-text)' }}>
              Tests from elsewhere{several && ` of Student ${student}`}
            </h2>
            <ul className="flex flex-col gap-2">
              {overview.tests.map((test) => (
                <li
                  key={test.number}
                  className="flex items-center gap-3 rounded-lg px-3 py-2 text-sm"
                  style={ROW}
                >
                  <Link
                    to={`/worksheets/tests/${test.number}`}
                    className="min-w-0 flex-1"
                    style={{ color: 'var(--color-text)' }}
                  >
                    {test.name}
                    <span className="block text-xs" style={FAINT}>
                      {day(test.made)} &middot; {score(test)}
                      {test.exam === 'main' && ` \u00b7 ${mainMarks(test.count, test.marks)}`}
                    </span>
                  </Link>
                  <ConfirmButton
                    label={`Remove ${test.name}`}
                    question="Remove with its marks?"
                    busy={busy}
                    onConfirm={() =>
                      void run(async () => {
                        await removeTest(test.number);
                        await show(student);
                      })
                    }
                  />
                </li>
              ))}
            </ul>
          </section>
        )}

        {overview && overview.worksheets.length > 0 && (
          <section className="mt-10" aria-label="Earlier worksheets">
            <h2 className="text-sm font-semibold mb-2" style={{ color: 'var(--color-text)' }}>
              Earlier worksheets
            </h2>
            <ul className="flex flex-col gap-2">
              {overview.worksheets.map((sheet) => (
                <li
                  key={sheet.number}
                  className="flex items-center gap-3 rounded-lg px-3 py-2 text-sm"
                  style={ROW}
                >
                  <Link
                    to={`/worksheets/${sheet.number}`}
                    className="min-w-0 flex-1"
                    style={{ color: 'var(--color-text)' }}
                  >
                    {sheet.number}. {sheet.title}
                    <span className="block text-xs" style={FAINT}>
                      {day(sheet.made)} &middot; {sheet.count} questions
                      {several && sheet.madeFor && ` \u00b7 for Student ${sheet.madeFor}`}
                      {sheet.follows && ` \u00b7 after worksheet ${sheet.follows}`}
                      {sheet.marks &&
                        ` \u00b7 ${several ? `Student ${student}: ` : ''}${score(sheet)}`}
                    </span>
                  </Link>
                  <ConfirmButton
                    label={`Remove worksheet ${sheet.number}`}
                    question={
                      sheet.markedFor.length ? 'Remove with its marks?' : 'Remove with its answers?'
                    }
                    busy={busy}
                    onConfirm={() =>
                      void run(async () => {
                        await removeWorksheet(sheet.number);
                        await show(student);
                      })
                    }
                  />
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}
