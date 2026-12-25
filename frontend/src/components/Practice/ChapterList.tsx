import type { PracticeChapter } from '../../lib/practice';

const score = ({ answered, correct }: PracticeChapter) =>
  answered ? `${correct} of ${answered} right` : 'Not tried yet';

export function ChapterList({
  chapters,
  level,
  busy,
  onChoose,
}: {
  chapters: PracticeChapter[];
  /** Only chapters with questions of this level; '' for all. */
  level: string;
  busy: boolean;
  onChoose: (topic: string) => void;
}) {
  const shown = chapters.filter((c) => !level || c.levels.some((l) => l.id === level));
  // In the server's order, so that no subject can be left out here.
  const subjects = [...new Set(shown.map((c) => c.subject))];
  return (
    <>
      {subjects.map((subject) => (
        <section key={subject} className="mb-6" aria-label={subject}>
          <h2 className="text-sm font-semibold mb-2" style={{ color: 'var(--color-text)' }}>
            {subject}
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {shown
              .filter((chapter) => chapter.subject === subject)
              .map((chapter) => (
                <button
                  key={chapter.topic}
                  disabled={busy}
                  onClick={() => onChoose(chapter.topic)}
                  className="rounded-lg px-3 py-2.5 text-left cursor-pointer transition-colors border border-[var(--color-border)] hover:border-[var(--color-accent)] disabled:cursor-default"
                  style={{ background: 'var(--color-bg-secondary)' }}
                >
                  <span className="block text-sm" style={{ color: 'var(--color-text)' }}>
                    {chapter.name}
                  </span>
                  <span className="block text-xs mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>
                    Class {chapter.class} &middot; {score(chapter)}
                  </span>
                </button>
              ))}
          </div>
        </section>
      ))}
    </>
  );
}
