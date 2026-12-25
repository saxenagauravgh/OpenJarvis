import type { WeakChapter } from '../../lib/worksheets';

const TEXT = { color: 'var(--color-text)' };
const SOFT = { color: 'var(--color-text-secondary)' };

/** The chapters that go badly on the marked worksheets. Shows nothing when there are none. */
export function TeachNext({
  weak,
  busy,
  onWorksheet,
  onAsk,
}: {
  weak: WeakChapter[];
  busy: boolean;
  onWorksheet: () => void;
  onAsk: (chapter: WeakChapter) => void;
}) {
  if (weak.length === 0) return null;
  return (
    <section
      className="mb-8 rounded-xl p-5"
      style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-border)' }}
      aria-label="What to teach next"
    >
      <h2 className="text-sm font-semibold" style={TEXT}>
        What to teach next
      </h2>
      <p className="mt-1 text-xs" style={SOFT}>
        From the newest answers on your marked worksheets. The marks stay on this computer.
      </p>
      <ul className="mt-3">
        {weak.map((item) => (
          <li
            key={item.topic}
            className="py-3"
            style={{ borderTop: '1px solid var(--color-border)' }}
          >
            <div className="flex items-start gap-3">
              <div className="min-w-0 flex-1 text-sm" style={TEXT}>
                {item.chapter}
                <span className="ml-2 text-xs" style={SOFT}>
                  {item.right} of {item.answered} right
                </span>
              </div>
              <button className="oj-btn shrink-0" onClick={() => onAsk(item)}>
                Ask how to teach it
              </button>
            </div>
            <p className="mt-1 line-clamp-2 text-xs" style={SOFT}>
              Went wrong: {item.example}
            </p>
          </li>
        ))}
      </ul>
      <button className="oj-btn mt-2" disabled={busy} onClick={onWorksheet}>
        Make a worksheet on what went wrong
      </button>
    </section>
  );
}
