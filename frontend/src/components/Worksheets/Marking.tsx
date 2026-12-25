import { byChapter, score, type Worksheet } from '../../lib/worksheets';

const TEXT = { color: 'var(--color-text)' };
const SOFT = { color: 'var(--color-text-secondary)' };

/** The teacher taps the wrong answers, and gets a new sheet for just those. */
export function Marking({
  sheet,
  wrong,
  busy,
  onToggle,
  onSave,
  onFollowUp,
}: {
  sheet: Worksheet;
  wrong: number[];
  busy: boolean;
  onToggle: (number: number) => void;
  onSave: () => void;
  onFollowUp: () => void;
}) {
  const saved = sheet.wrong !== null && sheet.wrong.join() === wrong.join();
  return (
    <section
      aria-label="Marking"
      className="mt-6 rounded-xl p-5"
      style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-border)' }}
    >
      <h2 className="text-sm font-semibold" style={TEXT}>
        After the student has done it
      </h2>
      <p className="mt-1 text-sm" style={SOFT}>
        Tap the numbers of the wrong or missing answers, then save.
      </p>
      <div role="group" aria-label="Wrong answers" className="mt-3 flex flex-wrap gap-2">
        {sheet.questions.map(({ number }) => {
          const isWrong = wrong.includes(number);
          return (
            <button
              key={number}
              aria-pressed={isWrong}
              aria-label={`Question ${number} ${isWrong ? 'wrong' : 'right'}`}
              disabled={busy}
              onClick={() => onToggle(number)}
              className="h-9 w-9 rounded-lg text-sm cursor-pointer"
              style={{
                color: isWrong ? 'var(--color-error)' : 'var(--color-text)',
                border: `1px solid ${isWrong ? 'var(--color-error)' : 'var(--color-border)'}`,
                fontWeight: isWrong ? 600 : 400,
                textDecoration: isWrong ? 'line-through' : 'none',
              }}
            >
              {number}
            </button>
          );
        })}
      </div>
      {saved ? (
        <div role="status" className="mt-4 text-sm" style={TEXT}>
          <p className="font-medium">{score(sheet)}</p>
          <ul className="mt-1" style={SOFT}>
            {byChapter(sheet).map(({ chapter, right, of }) => (
              <li key={chapter}>
                {chapter}: {right} of {of}
              </li>
            ))}
          </ul>
          {wrong.length > 0 && (
            <button className="oj-btn mt-3" disabled={busy} onClick={onFollowUp}>
              Make a worksheet on the wrong answers
            </button>
          )}
        </div>
      ) : (
        <button className="oj-btn mt-4" disabled={busy} onClick={onSave}>
          {wrong.length ? `Save: ${wrong.length} wrong` : 'Save: all right'}
        </button>
      )}
    </section>
  );
}
