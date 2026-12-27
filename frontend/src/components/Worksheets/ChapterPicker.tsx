export interface ChapterToPick {
  topic: string;
  name: string;
  subject: string;
  levels: { id: string }[];
  /** Beside the name, such as "Class 11". */
  note: string;
}

/** Chapters to tick, by subject. One without questions of the level is greyed. */
export function ChapterPicker({
  chapters,
  level,
  chosen,
  onChange,
}: {
  chapters: ChapterToPick[];
  level: string;
  chosen: string[];
  onChange: (topics: string[]) => void;
}) {
  const fits = (c: ChapterToPick) => !level || c.levels.some((l) => l.id === level);
  const subjects = [...new Set(chapters.map((c) => c.subject))];
  return (
    <>
      {subjects.map((subject) => {
        const all = chapters.filter((c) => c.subject === subject);
        const topics = all.filter(fits).map((c) => c.topic);
        const others = chosen.filter((topic) => !topics.includes(topic));
        const full = topics.length > 0 && topics.every((topic) => chosen.includes(topic));
        return (
          <fieldset key={subject} className="mb-5">
            <legend className="sr-only">{subject}</legend>
            <div className="mb-2 flex items-center gap-3">
              <span className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>
                {subject}
              </span>
              <button
                className="text-xs cursor-pointer underline disabled:opacity-50"
                style={{ color: 'var(--color-accent)' }}
                disabled={!topics.length}
                onClick={() => onChange(full ? others : [...others, ...topics])}
              >
                {full ? 'None' : 'All'}
                <span className="sr-only"> of {subject}</span>
              </button>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {all.map((chapter) => {
                const usable = fits(chapter);
                const on = usable && chosen.includes(chapter.topic);
                return (
                  <label
                    key={chapter.topic}
                    className="flex items-center gap-3 rounded-lg px-3 py-2 text-sm"
                    style={{
                      background: 'var(--color-bg-secondary)',
                      border: `1px solid ${on ? 'var(--color-accent)' : 'var(--color-border)'}`,
                      color: usable ? 'var(--color-text)' : 'var(--color-text-tertiary)',
                      cursor: usable ? 'pointer' : 'default',
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={on}
                      disabled={!usable}
                      onChange={() =>
                        onChange(
                          on
                            ? chosen.filter((topic) => topic !== chapter.topic)
                            : [...chosen, chapter.topic],
                        )
                      }
                    />
                    <span className="flex-1">{chapter.name}</span>
                    <span className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                      {usable ? chapter.note : 'None at this level'}
                    </span>
                  </label>
                );
              })}
            </div>
          </fieldset>
        );
      })}
    </>
  );
}
