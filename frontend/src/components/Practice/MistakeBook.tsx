import { whenDue, type PracticeMistake } from '../../lib/practice';

const MUTED = { color: 'var(--color-text-tertiary)' };

/** The kinds of question that went wrong, and when each comes back. */
export function MistakeBook({
  mistakes,
  busy,
  onPractise,
  onRemove,
}: {
  mistakes: PracticeMistake[];
  busy: boolean;
  onPractise: (type: string) => void;
  onRemove: (type: string) => void;
}) {
  return (
    <section className="mt-8" aria-label="Mistake book">
      <h2 className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>
        Mistake book
      </h2>
      <p className="text-xs mt-1 mb-2" style={MUTED}>
        {mistakes.length
          ? 'Each kind of question comes back with new numbers after 1, 3, 7 and 14 days, until you have got it right every time.'
          : 'Questions you get wrong are kept here and come back with new numbers after 1, 3, 7 and 14 days.'}
      </p>
      <ul>
        {mistakes.map((mistake) => (
          <li
            key={mistake.type}
            className="py-3 flex items-start gap-3"
            style={{ borderTop: '1px solid var(--color-border)' }}
          >
            <div className="min-w-0 flex-1">
              <p className="text-sm line-clamp-2" style={{ color: 'var(--color-text)' }}>
                {mistake.example}
              </p>
              <p className="text-xs mt-1" style={MUTED}>
                {mistake.chapter} &middot; comes back {whenDue(mistake.due)}
                {mistake.passed > 0 && ` \u00b7 right ${mistake.passed} of ${mistake.of} times`}
              </p>
            </div>
            <button className="oj-btn" disabled={busy} onClick={() => onPractise(mistake.type)}>
              Practise
            </button>
            <button className="oj-btn" disabled={busy} onClick={() => onRemove(mistake.type)}>
              Remove
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
