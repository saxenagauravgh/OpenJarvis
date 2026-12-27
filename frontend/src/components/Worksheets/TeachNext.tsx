import { REASONS, type Overview, type WeakChapter } from '../../lib/worksheets';

const TEXT = { color: 'var(--color-text)' };
const SOFT = { color: 'var(--color-text-secondary)' };

const howItWent = ({ right, answered, lostInTests }: WeakChapter) =>
  [answered && `${right} of ${answered} right`, lostInTests && `${lostInTests} lost in tests`]
    .filter(Boolean)
    .join(', ');

/** The chapters that go badly on the marked papers, and why. Nothing when there are none. */
export function TeachNext({
  student,
  weak,
  why,
  busy,
  onWorksheet,
  onAsk,
  onAskQuestions,
  onTaught,
}: {
  /** Named only when there are several. */
  student: string;
  weak: WeakChapter[];
  why: Overview['why'];
  busy: boolean;
  onWorksheet: () => void;
  onAsk: (chapter: WeakChapter) => void;
  onAskQuestions: (chapter: WeakChapter) => void;
  onTaught: (chapter: WeakChapter) => void;
}) {
  const reasons = REASONS.filter(({ id }) => why[id]).sort(
    (a, b) => (why[b.id] ?? 0) - (why[a.id] ?? 0),
  );
  if (!weak.length && !reasons.length) return null;
  return (
    <section
      className="mb-8 rounded-xl p-5"
      style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-border)' }}
      aria-label="What to teach next"
    >
      <h2 className="text-sm font-semibold" style={TEXT}>
        What to teach {student ? `Student ${student} ` : ''}next
      </h2>
      <p className="mt-1 text-xs" style={SOFT}>
        From the newest marked papers. The marks stay on this computer.
      </p>
      {reasons.length > 0 && (
        <p className="mt-3 text-sm" style={TEXT}>
          Why answers were lost:{' '}
          {reasons.map(({ id, name }) => `${name.toLowerCase()} ${why[id]}\u00d7`).join(', ')}.{' '}
          <span style={SOFT}>{reasons[0].helps}</span>
        </p>
      )}
      {!weak.length && (
        <p className="mt-3 text-sm" style={SOFT}>
          No chapter stands out as weak right now.
        </p>
      )}
      <ul className="mt-3">
        {weak.map((item) => (
          <li
            key={item.chapter}
            className="py-3"
            style={{ borderTop: '1px solid var(--color-border)' }}
          >
            <div className="flex flex-wrap items-center gap-2">
              <div className="min-w-40 flex-1 text-sm" style={TEXT}>
                {item.name}
                <span className="block text-xs" style={SOFT}>
                  {howItWent(item)}
                </span>
              </div>
              <button className="oj-btn shrink-0" onClick={() => onAsk(item)}>
                Ask how to teach it
              </button>
              {!item.hasQuestions && (
                <button className="oj-btn shrink-0" onClick={() => onAskQuestions(item)}>
                  Ask for questions
                </button>
              )}
              <button
                className="oj-btn shrink-0"
                disabled={busy}
                title="Take it off this list until it goes badly again"
                onClick={() => onTaught(item)}
              >
                Taught
              </button>
            </div>
            {item.example && (
              <p className="mt-1 line-clamp-2 text-xs" style={SOFT}>
                Went wrong: {item.example}
              </p>
            )}
          </li>
        ))}
      </ul>
      {weak.some(({ hasQuestions }) => hasQuestions) && (
        <button className="oj-btn mt-2" disabled={busy} onClick={onWorksheet}>
          Make the next sheet
        </button>
      )}
      {weak.some(({ hasQuestions }) => !hasQuestions) && (
        <p className="mt-2 text-xs" style={SOFT}>
          There are no questions yet where you see &ldquo;Ask for questions&rdquo;. The AI writes some,
          but its answers can be wrong: solve each question before you print it. Or add your own
          papers to My question bank.
        </p>
      )}
    </section>
  );
}
