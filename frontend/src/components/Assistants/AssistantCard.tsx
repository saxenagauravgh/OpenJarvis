import { LANGUAGE_LABELS, featureLabels } from '../../lib/assistants';
import type { AssistantSummary } from '../../types';

const badge = (accent = false): React.CSSProperties => ({
  border: `1px solid ${accent ? 'var(--color-accent)' : 'var(--color-border)'}`,
  color: accent ? 'var(--color-accent)' : 'var(--color-text-secondary)',
  background: accent ? 'var(--color-accent-subtle)' : 'transparent',
});

export function AssistantCard({
  assistant,
  active,
  busy,
  onUse,
  onEdit,
  onDelete,
}: {
  assistant: AssistantSummary;
  active: boolean;
  busy: boolean;
  onUse: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const features = featureLabels(assistant.features);
  return (
    <li
      className="p-4 rounded-xl flex flex-col gap-2 min-w-0"
      style={{
        background: 'var(--color-bg-secondary)',
        border: `1px solid ${active ? 'var(--color-accent)' : 'var(--color-border)'}`,
      }}
    >
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold min-w-0 break-words" style={{ color: 'var(--color-text)' }}>
          {assistant.name}
        </h3>
        {active && (
          <span className="px-2 py-0.5 rounded-full text-[10px]" style={badge(true)}>
            Active
          </span>
        )}
        {assistant.builtin && (
          <span className="px-2 py-0.5 rounded-full text-[10px]" style={badge()}>
            Built-in
          </span>
        )}
      </div>
      <p className="text-xs min-w-0 break-words" style={{ color: 'var(--color-text-secondary)' }}>
        {assistant.description}
      </p>
      <p className="text-[11px] min-w-0 break-words" style={{ color: 'var(--color-text-tertiary)' }}>
        Languages: {assistant.languages.map((l) => LANGUAGE_LABELS[l] ?? l).join(', ') || 'English'}
        {' · '}
        Features: {features.length ? features.join(', ') : 'none'}
      </p>
      <div className="flex flex-wrap gap-2 mt-1">
        <button type="button" className="oj-btn" disabled={active || busy} onClick={onUse}>
          {active ? 'In use' : 'Use this one'}
        </button>
        {!assistant.builtin && (
          <button type="button" className="oj-btn" disabled={busy} onClick={onEdit}>
            Edit
          </button>
        )}
        {!assistant.builtin && !active && (
          <button type="button" className="oj-btn" disabled={busy} onClick={onDelete}>
            Delete
          </button>
        )}
      </div>
    </li>
  );
}
