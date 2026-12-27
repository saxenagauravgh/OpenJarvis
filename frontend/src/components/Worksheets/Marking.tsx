import {
  byChapter,
  lostOf,
  mainMarks,
  NO_MARKS,
  sameMarks,
  score,
  type Marks,
  type Worksheet,
} from '../../lib/worksheets';
import { AnswerMarks } from './AnswerMarks';
import { StudentPicker } from './StudentPicker';

const TEXT = { color: 'var(--color-text)' };
const SOFT = { color: 'var(--color-text-secondary)' };

/** The teacher marks the paper that came back, and gets the right next sheet. */
export function Marking({
  sheet,
  marks,
  busy,
  onChange,
  onStudent,
  onSave,
  onFollowUp,
}: {
  sheet: Worksheet;
  marks: Marks;
  busy: boolean;
  onChange: (marks: Marks) => void;
  onStudent: (student: string) => void;
  onSave: () => void;
  onFollowUp: () => void;
}) {
  const saved = sameMarks(sheet.marks, marks);
  const lost = lostOf(marks).length;
  const untouched = saved || (!sheet.marks && !lost);
  return (
    <section
      aria-label="Marking"
      className="mt-6 rounded-xl p-5"
      style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-border)' }}
    >
      <h2 className="text-sm font-semibold" style={TEXT}>
        After {sheet.students.length > 1 ? `Student ${sheet.student}` : 'the student'} has done it
      </h2>
      {sheet.students.length > 1 && (
        <div className="mt-3">
          <StudentPicker
            students={sheet.students}
            student={sheet.student}
            busy={busy || !untouched}
            onChoose={onStudent}
          />
          {!untouched && (
            <p className="mt-1 text-xs" style={SOFT}>
              Save or undo these marks before you choose another student.
            </p>
          )}
        </div>
      )}
      <AnswerMarks
        numbers={sheet.questions.map(({ number }) => number)}
        marks={marks}
        busy={busy}
        onChange={onChange}
        about={(number) => sheet.questions[number - 1]?.chapter}
      />
      {saved ? (
        <div role="status" className="mt-4 text-sm" style={TEXT}>
          <p className="font-medium">{score(sheet)}</p>
          <p style={SOFT}>With the marking of JEE Main (+4, &minus;1): {mainMarks(sheet.count, marks)}</p>
          <ul className="mt-1" style={SOFT}>
            {byChapter(sheet).map(({ chapter, right, of }) => (
              <li key={chapter}>
                {chapter}: {right} of {of}
              </li>
            ))}
          </ul>
          {lost > 0 && (
            <>
              <button className="oj-btn mt-3" disabled={busy} onClick={onFollowUp}>
                Make the next sheet
              </button>
              <p className="mt-1 text-xs" style={SOFT}>
                It has new questions on what was lost, chosen by the reasons you gave.
              </p>
            </>
          )}
        </div>
      ) : (
        <div className="mt-4 flex gap-2">
          <button className="oj-btn" disabled={busy} onClick={onSave}>
            {lost ? `Save: ${lost} lost` : 'Save: all right'}
          </button>
          {!untouched && (
            <button
              className="oj-btn"
              disabled={busy}
              onClick={() => onChange(sheet.marks ?? NO_MARKS)}
            >
              Undo
            </button>
          )}
        </div>
      )}
    </section>
  );
}
