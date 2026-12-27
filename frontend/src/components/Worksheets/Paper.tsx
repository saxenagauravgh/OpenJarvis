import { forwardRef, type ReactNode } from 'react';
import type { Worksheet, WorksheetQuestion } from '../../lib/worksheets';
import { MathText } from '../MathText';
import { Pictures } from '../QuestionBank/Pictures';

const TEXT = { color: 'var(--color-text)' };
const SOFT = { color: 'var(--color-text-secondary)' };

function Sheet({
  sheet,
  heading,
  below,
  children,
}: {
  sheet: Worksheet;
  heading: string;
  below: ReactNode;
  children: (question: WorksheetQuestion) => ReactNode;
}) {
  return (
    <>
      <h1 className="text-lg font-semibold" style={TEXT}>
        {heading} {sheet.number}: {sheet.title}
      </h1>
      <div className="mt-2 mb-6 text-sm" style={SOFT}>
        {below}
      </div>
      <ol className="flex flex-col gap-5">
        {sheet.questions.map((question, index) => (
          <li key={question.id} className="sheet-question">
            {question.subject !== sheet.questions[index - 1]?.subject && (
              <h2 className="mb-3 text-sm font-semibold" style={TEXT}>
                {question.subject}
              </h2>
            )}
            <div className="flex gap-3 text-sm leading-relaxed" style={TEXT}>
              <span className="w-6 shrink-0 text-right font-semibold">{question.number}.</span>
              <div className="min-w-0 flex-1">{children(question)}</div>
            </div>
          </li>
        ))}
      </ol>
    </>
  );
}

/** How to give the answers. A paper made before version 1.4 keeps the words it was printed with. */
function Instructions({ questions }: { questions: WorksheetQuestion[] }) {
  const tables = questions.some((question) => question.tables);
  const older = questions.some((question) => question.tables === undefined);
  return (
    <p className="mt-2">
      {/* Questions from the teacher's files say themselves how to give the answer. */}
      {questions.some((question) => !question.pictures) &&
        'Give number answers as decimals to 3 significant figures, such as 10.7. '}
      {older
        ? 'You may use a calculator or tables.'
        : `No calculator, as in JEE Main${tables ? ', except where a question says so' : ''}.`}
    </p>
  );
}

/** What the student gets: questions with room to work, and no answers. */
export const QuestionPaper = forwardRef<HTMLDivElement, { sheet: Worksheet; hidden?: boolean }>(
  function QuestionPaper({ sheet, hidden }, ref) {
    return (
      <div ref={ref} hidden={hidden}>
        <Sheet
          sheet={sheet}
          heading="Worksheet"
          below={
            <>
              {/* A letter and not a name, so that a photo of the paper gives nobody away. */}
              <p>
                Student code: __________ &nbsp; Date: ______________ &nbsp; Right: ______ /{' '}
                {sheet.count}
              </p>
              {sheet.minutes && <p className="mt-2">Time: {sheet.minutes} minutes</p>}
              <Instructions questions={sheet.questions} />
            </>
          }
        >
          {(question) => (
            <>
              {question.pictures ? (
                <Pictures pictures={question.pictures} label={`Question ${question.number}`} />
              ) : (
                <p className="whitespace-pre-wrap">
                  {question.prompt}
                  {question.tables && ' (You may use a calculator or tables here.)'}
                </p>
              )}
              {question.options.map(({ letter, text }) => (
                <p key={letter} className="mt-1">
                  {letter}) {text}
                </p>
              ))}
              <div
                className={`sheet-space ${question.asksFor === 'written' ? 'sheet-space--long h-28' : 'h-10'}`}
              />
              <p style={SOFT}>
                Answer: ____________________ {question.unit}
              </p>
            </>
          )}
        </Sheet>
      </div>
    );
  },
);

/** What the teacher keeps. */
export const AnswerKey = forwardRef<HTMLDivElement, { sheet: Worksheet; hidden?: boolean }>(
  function AnswerKey({ sheet, hidden }, ref) {
    return (
      <div ref={ref} hidden={hidden}>
        <Sheet sheet={sheet} heading="Answer key for worksheet" below={
          <p>
            For the teacher.
            {sheet.questions.some((question) => !question.pictures) &&
              ' Accept 3 significant figures, and exact answers of the same value: 32/3 for 10.67, or 10√3 for 17.32.'}
          </p>
        }>
          {(question) => (
            <>
              {question.prompt && <p style={SOFT}>{question.prompt}</p>}
              <p className="mt-1">
                Answer: <strong>{question.answer || 'see the solution'}</strong>
              </p>
              {question.solution && (
                <Pictures pictures={question.solution} label={`Solution ${question.number}`} />
              )}
              <ol className="mt-1 list-decimal pl-5 flex flex-col gap-1" style={SOFT}>
                {question.steps.map((step, index) => (
                  <li key={index}>
                    <MathText>{step}</MathText>
                  </li>
                ))}
              </ol>
            </>
          )}
        </Sheet>
      </div>
    );
  },
);
