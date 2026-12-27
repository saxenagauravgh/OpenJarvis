import { useEffect, useRef, useState, type PointerEvent } from 'react';
import { ChevronLeft, ChevronRight, X } from 'lucide-react';
import { cutOut, getPage, type BankQuestion, type Frame, type PageView } from '../../lib/question-bank';
import { FIELD } from './ChapterSelect';

const SOFT = { color: 'var(--color-text-secondary)' };
/** A frame smaller than this share of the page is a slip of the hand. */
const LEAST = 0.01;
const MOST_FRAMES = 6;

const percent = (share: number) => `${100 * share}%`;

/** The frame between two corners, in whichever order they were drawn. */
export const between = (page: number, a: [number, number], b: [number, number]): Frame => ({
  page,
  left: Math.min(a[0], b[0]),
  top: Math.min(a[1], b[1]),
  right: Math.max(a[0], b[0]),
  bottom: Math.max(a[1], b[1]),
});

/** Shows the pages of a file, to draw a frame around a question. */
export function PageCutter({
  file,
  question,
  solution = false,
  onDone,
  onClose,
}: {
  file: number;
  /** The question that gets a new picture. Without one a new question is made. */
  question?: BankQuestion;
  /** The frame is around the solution of *question*. */
  solution?: boolean;
  onDone: (question: BankQuestion) => void;
  onClose: () => void;
}) {
  const [number, setNumber] = useState(question?.page ?? 1);
  const [page, setPage] = useState<PageView | null>(null);
  const [frames, setFrames] = useState<Frame[]>([]);
  const [start, setStart] = useState<[number, number] | null>(null);
  const [drawn, setDrawn] = useState<Frame | null>(null);
  const [printed, setPrinted] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const place = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let current = true;
    setPage(null);
    getPage(file, number)
      .then((found) => current && setPage(found))
      .catch((problem: Error) => current && setError(problem.message));
    return () => {
      current = false;
    };
  }, [file, number]);

  const at = (event: PointerEvent): [number, number] => {
    const box = place.current!.getBoundingClientRect();
    const share = (value: number) => Math.min(1, Math.max(0, value));
    return [
      share((event.clientX - box.left) / box.width),
      share((event.clientY - box.top) / box.height),
    ];
  };
  const finish = (event: PointerEvent) => {
    // From where the pointer is now: *drawn* lags behind a quick hand.
    const frame = start && between(number, start, at(event));
    if (frame && frame.right - frame.left > LEAST && frame.bottom - frame.top > LEAST) {
      setFrames([...frames, frame].slice(-MOST_FRAMES));
    }
    stop();
  };
  const stop = () => {
    setStart(null);
    setDrawn(null);
  };
  const save = async () => {
    setBusy(true);
    setError('');
    try {
      onDone(
        await cutOut(file, {
          frames,
          ...(question ? { question: question.id, solution } : { number: Number(printed) || 1 }),
        }),
      );
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : 'That did not work.');
      setBusy(false);
    }
  };

  const what = !question
    ? 'a question'
    : solution
      ? `the solution of question ${question.number}`
      : `question ${question.number}`;
  return (
    <section
      aria-label={`Cut out ${what}`}
      className="mb-6 rounded-xl p-4"
      style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-accent)' }}
    >
      <div className="flex items-start gap-3">
        <p className="flex-1 text-sm" style={{ color: 'var(--color-text)' }}>
          Draw a frame around {what}, without its number.
          <span className="block text-xs" style={SOFT}>
            Does it go on in the next column or page? Draw a second frame there.
          </span>
        </p>
        <button className="oj-btn" aria-label="Close" onClick={onClose}>
          <X size={14} aria-hidden />
        </button>
      </div>
      <div className="my-3 flex flex-wrap items-center gap-2 text-sm" style={SOFT}>
        <button
          className="oj-btn"
          aria-label="Page before"
          disabled={number <= 1}
          onClick={() => setNumber(number - 1)}
        >
          <ChevronLeft size={14} aria-hidden />
        </button>
        Page {number}
        {page && ` of ${page.pages}`}
        <button
          className="oj-btn"
          aria-label="Next page"
          disabled={!page || number >= page.pages}
          onClick={() => setNumber(number + 1)}
        >
          <ChevronRight size={14} aria-hidden />
        </button>
        {!question && (
          <label className="ml-auto">
            Its number{' '}
            <input
              inputMode="numeric"
              value={printed}
              onChange={(event) => setPrinted(event.target.value.replace(/\D/g, '').slice(0, 3))}
              className="w-14 rounded-lg px-2 py-1"
              style={FIELD}
            />
          </label>
        )}
        <button
          className={`oj-btn ${question ? 'ml-auto' : ''}`}
          disabled={!frames.length}
          onClick={() => setFrames(frames.slice(0, -1))}
        >
          Undo frame
        </button>
        <button className="oj-btn" disabled={busy || !frames.length} onClick={() => void save()}>
          {frames.length > 1 ? `Cut out ${frames.length} parts` : 'Cut it out'}
        </button>
      </div>
      {error && (
        <p role="alert" className="mb-2 text-sm" style={{ color: 'var(--color-error)' }}>
          {error}
        </p>
      )}
      {!page && !error && (
        <p className="text-sm" style={SOFT}>
          Opening the page&hellip;
        </p>
      )}
      {page && (
        <div
          ref={place}
          className="relative cursor-crosshair touch-none select-none"
          onPointerDown={(event) => {
            event.currentTarget.setPointerCapture(event.pointerId);
            setStart(at(event));
          }}
          onPointerMove={(event) => start && setDrawn(between(number, start, at(event)))}
          onPointerUp={finish}
          onPointerCancel={stop}
        >
          <img
            src={page.src}
            alt={`Page ${number}`}
            draggable={false}
            className="block w-full bg-white"
          />
          {[...frames.filter((frame) => frame.page === number), ...(drawn ? [drawn] : [])].map(
            (frame, index) => (
              <div
                key={index}
                className="pointer-events-none absolute"
                style={{
                  left: percent(frame.left),
                  top: percent(frame.top),
                  width: percent(frame.right - frame.left),
                  height: percent(frame.bottom - frame.top),
                  border: '2px solid var(--color-accent)',
                  background: 'var(--color-accent-subtle)',
                }}
              />
            ),
          )}
        </div>
      )}
    </section>
  );
}
