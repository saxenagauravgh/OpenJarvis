import type { ReactNode } from 'react';
import type { Chapter } from '../../lib/worksheets';

export const FIELD = {
  background: 'var(--color-input-bg)',
  border: '1px solid var(--color-input-border)',
  color: 'var(--color-text)',
};

/** All chapters of the syllabus by subject, below the choices in *children*. */
export function ChapterSelect({
  chapters,
  value,
  disabled,
  label,
  className = '',
  onChange,
  children,
}: {
  chapters: Chapter[];
  value: string;
  disabled?: boolean;
  label: string;
  className?: string;
  onChange: (id: string) => void;
  children: ReactNode;
}) {
  const subjects = [...new Set(chapters.map((c) => c.subject))];
  return (
    <select
      aria-label={label}
      value={value}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value)}
      className={`min-w-0 max-w-full rounded-lg px-2 py-1.5 text-sm ${className}`}
      style={FIELD}
    >
      {children}
      {subjects.map((subject) => (
        <optgroup key={subject} label={subject}>
          {chapters
            .filter((c) => c.subject === subject)
            .map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
        </optgroup>
      ))}
    </select>
  );
}
