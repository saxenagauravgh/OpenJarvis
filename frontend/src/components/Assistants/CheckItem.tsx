import type { AssistantCheck } from '../../types';

/** One line of a test result. Words, not just colour. */
export function CheckItem({ check: c }: { check: AssistantCheck }) {
  const ungraded = c.graded === false;
  return (
    <li
      className="break-words"
      title={c.reason || undefined}
      style={{
        color: ungraded
          ? 'var(--color-text-tertiary)'
          : c.passed
            ? 'var(--color-success)'
            : 'var(--color-error)',
      }}
    >
      {ungraded ? 'NOT GRADED' : c.passed ? 'PASS' : 'FAIL'}: {c.label}
      {c.reason && <span className="block">{c.reason}</span>}
    </li>
  );
}

/** What the draft left out of the request, in plain sentences. */
export function RefusedNotice({ items }: { items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div
      role="note"
      aria-label="What I left out"
      className="p-3 rounded-lg text-sm"
      style={{ border: '1px solid var(--color-warning, var(--color-border))', background: 'var(--color-bg)' }}
    >
      <p className="font-semibold" style={{ color: 'var(--color-text)' }}>
        What I left out
      </p>
      <ul className="list-disc pl-5 mt-1" style={{ color: 'var(--color-text-secondary)' }}>
        {items.map((r, i) => (
          <li key={i} className="break-words">
            {r}
          </li>
        ))}
      </ul>
    </div>
  );
}
