import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router';
import { ArrowLeft, FileDown, FilePen, Printer } from 'lucide-react';
import { Marking } from '../components/Worksheets/Marking';
import { AnswerKey, QuestionPaper } from '../components/Worksheets/Paper';
import { printPart } from '../lib/export-pdf';
import { announceSaved, canSaveFiles, savePart, type FileKind } from '../lib/save-file';
import {
  getWorksheet,
  lastStudent,
  makeFollowUp,
  markWorksheet,
  NO_MARKS,
  rememberStudent,
  type Marks,
  type Worksheet,
} from '../lib/worksheets';

/** The two parts, and the start of their file names. */
const PARTS = [
  { id: 'paper', name: 'Question paper', file: 'Worksheet' },
  { id: 'key', name: 'Answer key', file: 'Answer key' },
] as const;

const SAVES = [
  { kind: 'pdf', name: 'PDF', does: 'Save as a PDF', Icon: FileDown },
  { kind: 'word', name: 'Word', does: 'Save as a Word file that you can edit', Icon: FilePen },
] as const;

/** One worksheet: look at it, print it, and mark it when it comes back. */
export function WorksheetPage() {
  const number = Number(useParams().number);
  /** How many questions the teacher asked for, right after making the sheet. */
  const asked: number = useLocation().state?.asked ?? 0;
  const [sheet, setSheet] = useState<Worksheet | null>(null);
  const [marks, setMarks] = useState<Marks>(NO_MARKS);
  const [view, setView] = useState<'paper' | 'key'>('paper');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const paper = useRef<HTMLDivElement>(null);
  const key = useRef<HTMLDivElement>(null);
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
  const show = (next: Worksheet) => {
    setSheet(next);
    setMarks(next.marks ?? NO_MARKS);
  };

  useEffect(() => {
    setSheet(null);
    setView('paper');
    void run(async () => show(await getWorksheet(number, lastStudent())));
  }, [number]);

  const titled = (name: string) => `${name} ${number} ${sheet?.title ?? ''}`.trim();

  const print = (part: HTMLDivElement | null, name: string) => {
    if (part) void run(() => printPart(titled(name), part));
  };

  const save = (part: HTMLDivElement | null, name: string, kind: FileKind) => {
    if (part) void run(() => announceSaved(savePart(titled(name), part, kind)));
  };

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
        {sheet && (
          <>
            {asked > sheet.count && (
              <p role="status" className="mb-4 text-sm" style={{ color: 'var(--color-text)' }}>
                This sheet has {sheet.count} questions, not {asked}:{' '}
                {sheet.questions.every((question) => question.pictures)
                  ? 'your question bank has no more for this choice.'
                  : 'Jarvis has no more for this choice without repeating the same types too often.'}{' '}
                For more, add chapters or choose Any level.
              </p>
            )}
            <div className="mb-4 flex flex-col gap-2">
              {PARTS.map(({ id, name, file }) => (
                <div key={id} role="group" aria-label={name} className="flex flex-wrap items-center gap-2">
                  <span className="w-32 text-sm" style={{ color: 'var(--color-text)' }}>
                    {name}
                  </span>
                  {canSaveFiles() &&
                    SAVES.map(({ kind, name: format, does, Icon }) => (
                      <button
                        key={kind}
                        className="oj-btn"
                        disabled={busy}
                        title={does}
                        onClick={() => save({ paper, key }[id].current, file, kind)}
                      >
                        <Icon size={14} aria-hidden /> {format}
                      </button>
                    ))}
                  <button
                    className="oj-btn"
                    disabled={busy}
                    onClick={() => print({ paper, key }[id].current, file)}
                  >
                    <Printer size={14} aria-hidden /> Print
                  </button>
                </div>
              ))}
              {!canSaveFiles() && (
                <span className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                  For a PDF, choose PDF in the print window.
                </span>
              )}
            </div>
            <div role="group" aria-label="Show" className="mb-3 flex gap-2">
              {PARTS.map(({ id, name }) => (
                <button
                  key={id}
                  aria-pressed={view === id}
                  onClick={() => setView(id)}
                  className="px-3 py-1 rounded-full text-xs cursor-pointer"
                  style={{
                    background: view === id ? 'var(--color-accent-subtle)' : 'transparent',
                    border: `1px solid ${view === id ? 'var(--color-accent)' : 'var(--color-border)'}`,
                    color: view === id ? 'var(--color-accent)' : 'var(--color-text-secondary)',
                  }}
                >
                  {name}
                </button>
              ))}
            </div>
            <div
              className="rounded-xl p-6"
              style={{
                background: 'var(--color-bg-secondary)',
                border: '1px solid var(--color-border)',
              }}
            >
              <QuestionPaper ref={paper} sheet={sheet} hidden={view !== 'paper'} />
              <AnswerKey ref={key} sheet={sheet} hidden={view !== 'key'} />
            </div>
            <Marking
              sheet={sheet}
              marks={marks}
              busy={busy}
              onChange={setMarks}
              onStudent={(student) =>
                void run(async () => {
                  show(await getWorksheet(number, student));
                  rememberStudent(student);
                })
              }
              onSave={() =>
                void run(async () => show(await markWorksheet(number, sheet.student, marks)))
              }
              onFollowUp={() =>
                void run(async () => {
                  const next = await makeFollowUp(number, sheet.student);
                  rememberStudent(sheet.student);
                  navigate(`/worksheets/${next.number}`);
                })
              }
            />
          </>
        )}
      </div>
    </div>
  );
}
