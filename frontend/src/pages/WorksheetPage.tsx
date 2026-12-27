import { useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router';
import { ArrowLeft, FileDown, FilePen, Printer } from 'lucide-react';
import { Marking } from '../components/Worksheets/Marking';
import { AnswerKey, QuestionPaper } from '../components/Worksheets/Paper';
import { printPart } from '../lib/export-pdf';
import { announceSaved, canSaveFiles, savePart, type FileKind } from '../lib/save-file';
import { getWorksheet, makeFollowUp, markWorksheet, type Worksheet } from '../lib/worksheets';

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
  const [sheet, setSheet] = useState<Worksheet | null>(null);
  const [wrong, setWrong] = useState<number[]>([]);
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
    setWrong(next.wrong ?? []);
  };

  useEffect(() => {
    setSheet(null);
    setView('paper');
    void run(async () => show(await getWorksheet(number)));
  }, [number]);

  const print = (part: HTMLDivElement | null, name: string) => {
    if (part) void run(() => printPart(`${name} ${number}`, part));
  };

  const save = (part: HTMLDivElement | null, name: string, kind: FileKind) => {
    if (part) void run(() => announceSaved(savePart(`${name} ${number}`, part, kind)));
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
              wrong={wrong}
              busy={busy}
              onToggle={(n) =>
                setWrong((now) =>
                  now.includes(n) ? now.filter((m) => m !== n) : [...now, n].sort((a, b) => a - b),
                )
              }
              onSave={() => void run(async () => show(await markWorksheet(number, wrong)))}
              onFollowUp={() =>
                void run(async () => {
                  const next = await makeFollowUp(number);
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
