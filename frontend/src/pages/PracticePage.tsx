import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { ArrowLeft } from 'lucide-react';
import { ChapterList } from '../components/Practice/ChapterList';
import { MistakeBook } from '../components/Practice/MistakeBook';
import { QuestionCard } from '../components/Practice/QuestionCard';
import { askAbout, usePractice } from '../lib/practice';
import { useAppStore } from '../lib/store';

const LEVELS = [
  { id: '', name: 'Any level' },
  { id: 'easy', name: 'Easy' },
  { id: 'medium', name: 'Medium' },
  { id: 'hard', name: 'Harder' },
];

export function PracticePage() {
  const practice = usePractice();
  const { chapters, question, result, busy, error, notice, due, start, loadChapters } = practice;
  const [level, setLevel] = useState('');
  const navigate = useNavigate();

  useEffect(() => {
    void loadChapters();
  }, [loadChapters]);

  const ask = () => {
    if (!question || !result) return;
    const app = useAppStore.getState();
    // An empty chat is used as it is.
    if (!app.activeId || app.messages.length) app.createConversation(app.selectedModel);
    app.setComposerDraft(askAbout(question, practice.typed, result));
    navigate('/');
  };

  return (
    <div className="flex-1 overflow-y-auto px-6 py-10">
      <div className="max-w-2xl mx-auto">
        <header className="mb-6">
          <h1 className="text-lg font-semibold" style={{ color: 'var(--color-text)' }}>
            Practice
          </h1>
          <p className="text-sm mt-1" style={{ color: 'var(--color-text-secondary)' }}>
            New numbers every time, marked at once on this computer. It works offline and does not
            use your Gemini limit. The questions suit Class 11&ndash;12 and easier JEE Main.
          </p>
        </header>

        {error && (
          <div role="alert" className="mb-4 flex items-center gap-3 text-sm" style={{ color: 'var(--color-error)' }}>
            {error}
            {!question && (
              <button className="oj-btn" onClick={() => void loadChapters()}>
                Try again
              </button>
            )}
          </div>
        )}

        {question ? (
          <>
            <button className="oj-btn mb-4" onClick={practice.leave} disabled={busy}>
              <ArrowLeft size={14} aria-hidden /> All chapters
            </button>
            <QuestionCard
              question={question}
              typed={practice.typed}
              hint={practice.hint}
              result={result}
              busy={busy}
              onType={practice.setTyped}
              onCheck={() => void practice.check()}
              onHint={() => void practice.askHint()}
              onSteps={() => void practice.showSteps()}
              onNext={() => void start(practice.choice)}
              onSimilar={() => void start({ like: question.type })}
              onAsk={ask}
            />
          </>
        ) : chapters ? (
          <>
            {notice && (
              <p role="status" className="mb-4 text-sm" style={{ color: 'var(--color-success)' }}>
                {notice}
              </p>
            )}
            {due > 0 && (
              <div
                className="mb-6 flex flex-wrap items-center gap-3 rounded-xl p-4 text-sm"
                style={{ background: 'var(--color-accent-subtle)', color: 'var(--color-text)' }}
              >
                <span className="flex-1">
                  {due === 1 ? '1 question' : `${due} questions`} from your mistake book to review
                  today
                </span>
                <button
                  className="px-4 py-2 rounded-lg font-medium cursor-pointer disabled:opacity-50"
                  style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}
                  disabled={busy}
                  onClick={() => void start({ due: true })}
                >
                  Start review
                </button>
              </div>
            )}
            <div className="mb-6 flex flex-wrap items-center gap-2">
              <div role="group" aria-label="Level" className="flex flex-wrap gap-2">
                {LEVELS.map(({ id, name }) => (
                  <button
                    key={id}
                    aria-pressed={level === id}
                    onClick={() => setLevel(id)}
                    className="px-3 py-1 rounded-full text-xs cursor-pointer"
                    style={{
                      background: level === id ? 'var(--color-accent-subtle)' : 'transparent',
                      border: `1px solid ${level === id ? 'var(--color-accent)' : 'var(--color-border)'}`,
                      color: level === id ? 'var(--color-accent)' : 'var(--color-text-secondary)',
                    }}
                  >
                    {name}
                  </button>
                ))}
              </div>
              <button className="oj-btn ml-auto" disabled={busy} onClick={() => void start({ level })}>
                Mix of all chapters
              </button>
            </div>
            <ChapterList
              chapters={chapters}
              level={level}
              busy={busy}
              onChoose={(topic) => void start({ topic, level })}
            />
            <MistakeBook
              mistakes={practice.mistakes}
              busy={busy}
              onPractise={(type) => void start({ like: type })}
              onRemove={(type) => void practice.forget(type)}
            />
          </>
        ) : (
          !error && (
            <p className="text-sm" style={{ color: 'var(--color-text-tertiary)' }}>
              Getting the questions ready...
            </p>
          )
        )}
      </div>
    </div>
  );
}
