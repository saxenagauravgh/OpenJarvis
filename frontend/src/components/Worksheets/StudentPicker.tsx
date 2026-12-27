import { UserPlus } from 'lucide-react';
import { ConfirmButton } from './ConfirmButton';

/** Students are only known by a letter, which the app gives out itself. */
export function StudentPicker({
  students,
  student,
  busy,
  onChoose,
  onAdd,
  onRemove,
}: {
  students: string[];
  student: string;
  busy: boolean;
  onChoose: (student: string) => void;
  onAdd?: () => void;
  onRemove?: () => void;
}) {
  return (
    <div role="group" aria-label="Student" className="flex flex-wrap items-center gap-2">
      {students.map((code) => (
        <button
          key={code}
          aria-pressed={code === student}
          disabled={busy}
          onClick={() => onChoose(code)}
          className="px-3 py-1 rounded-full text-xs cursor-pointer disabled:cursor-default"
          style={{
            background: code === student ? 'var(--color-accent-subtle)' : 'transparent',
            border: `1px solid ${code === student ? 'var(--color-accent)' : 'var(--color-border)'}`,
            color: code === student ? 'var(--color-accent)' : 'var(--color-text-secondary)',
          }}
        >
          Student {code}
        </button>
      ))}
      {onAdd && (
        <button className="oj-btn" disabled={busy} onClick={onAdd}>
          <UserPlus size={14} aria-hidden /> Add a student
        </button>
      )}
      {onRemove && (
        <ConfirmButton
          label={`Remove Student ${student}`}
          question={`Remove Student ${student} with all marks?`}
          busy={busy}
          onConfirm={onRemove}
        />
      )}
    </div>
  );
}
