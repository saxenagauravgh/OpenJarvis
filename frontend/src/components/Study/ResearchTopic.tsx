import { useEffect, useRef } from 'react';
import { Globe } from 'lucide-react';
import { useNavigate } from 'react-router';
import { openExternalUrl } from '../../lib/connectors-api';
import { useResearch } from '../../lib/research';
import { useAppStore } from '../../lib/store';
import type { WebNote, WebNoteDraft } from '../../lib/study-material';
import { MathText } from '../MathText';
import { BUTTON, CARD, FIELD, MAIN, MUTED, PLAIN, SOFT, TEXT } from './styles';

/** A note and the pages it was written from. */
export function NoteView({ note, heading }: { note: WebNote; heading?: string }) {
  return (
    <article className="min-w-0 flex-1 rounded-lg p-3" style={{ background: 'var(--color-bg)' }}>
      {heading && (
        <div className="mb-1 text-xs font-medium" style={MUTED}>
          {heading}
        </div>
      )}
      <h3 className="text-sm font-semibold" dir="auto" style={TEXT}>
        {note.title}
      </h3>
      <div
        className="prose prose-sm mt-2 max-h-96 max-w-none overflow-y-auto text-xs"
        dir="auto"
        style={{ ...SOFT, overflowWrap: 'anywhere' }}
      >
        <MathText>{note.text}</MathText>
      </div>
      <ol className="mt-3 space-y-1 text-xs" aria-label="Where it comes from">
        {note.sources.map((source, index) => (
          <li key={source.url} style={{ ...MUTED, overflowWrap: 'anywhere' }}>
            [{index + 1}]{' '}
            <button
              className="cursor-pointer text-left underline"
              style={{ color: 'var(--color-accent)' }}
              title={source.url}
              onClick={() => void openExternalUrl(source.url)}
            >
              {source.title}
            </button>
          </li>
        ))}
      </ol>
    </article>
  );
}

export function DraftWarning({ draft }: { draft: WebNoteDraft }) {
  if (draft.unconfirmed.length === 0) return null;
  return (
    <p role="alert" className="mt-3 text-xs" style={{ color: 'var(--color-warning)' }}>
      Check {draft.unconfirmed.length === 1 ? 'this number' : 'these numbers'} before you save:{' '}
      {draft.unconfirmed.join(', ')}. Jarvis did not find{' '}
      {draft.unconfirmed.length === 1 ? 'it' : 'them'} on the pages.
    </p>
  );
}

/** Research a topic on the web, read the draft, and save it or not. */
export function ResearchTopic({ onSaved }: { onSaved: () => void }) {
  const { topic, earlier, draft, busy, error, done, question, setTopic, search, save, discard } =
    useResearch();
  const setComposerDraft = useAppStore((s) => s.setComposerDraft);
  const navigate = useNavigate();
  const card = useRef<HTMLElement>(null);
  // It can be started from a document, a suggestion or an answer in the chat.
  const stage = draft ? 'draft' : busy;
  useEffect(() => {
    if (stage) card.current?.scrollIntoView({ behavior: 'smooth' });
  }, [stage]);
  return (
    <section
      ref={card}
      className="mt-4 rounded-xl p-5"
      style={CARD}
      aria-label="Research a topic"
    >
      <h2 className="flex items-center gap-2 text-sm font-semibold" style={TEXT}>
        <Globe size={16} aria-hidden /> Research a topic on the web
      </h2>
      {!draft && (
        <>
          <p className="mt-2 text-xs" style={SOFT}>
            Jarvis reads at least two websites and writes a short note with links. Nothing is
            saved until you have read it and pressed Save.
          </p>
          <form
            className="mt-3 flex gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              void search();
            }}
          >
            <input
              value={topic}
              maxLength={200}
              disabled={busy !== ''}
              onChange={(event) => setTopic(event.target.value)}
              placeholder="For example: photoelectric effect"
              aria-label="Topic"
              dir="auto"
              className="min-w-0 flex-1 rounded-lg px-3 py-1.5 text-xs"
              style={FIELD}
            />
            <button
              type="submit"
              className="rounded-lg px-3 py-1.5 text-xs cursor-pointer disabled:opacity-50"
              style={MAIN}
              disabled={busy !== '' || !topic.trim()}
            >
              Research
            </button>
          </form>
        </>
      )}
      {busy === 'searching' && (
        <div role="status" className="mt-3 flex items-center gap-3 text-xs" style={SOFT}>
          Reading websites and writing a draft. This can take a minute.
          <button className={BUTTON} style={PLAIN} onClick={discard}>
            Stop
          </button>
        </div>
      )}
      {draft && (
        <>
          <div className="mt-3 flex flex-col gap-3 md:flex-row">
            {earlier && <NoteView note={earlier} heading="Your note now" />}
            <NoteView note={draft} heading={earlier ? 'New draft' : 'Draft, not saved yet'} />
          </div>
          {question && (
            <p className="mt-3 text-xs" style={SOFT}>
              For your question:{' '}
              <span dir="auto">
                {question.length > 200 ? `${question.slice(0, 200)}...` : question}
              </span>
            </p>
          )}
          <DraftWarning draft={draft} />
          <p className="mt-3 text-xs" style={MUTED}>
            Websites and AI can be wrong. Compare it with your textbook.
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <button
              className="rounded-lg px-3 py-1.5 text-xs cursor-pointer disabled:opacity-50"
              style={MAIN}
              disabled={busy !== ''}
              onClick={() => void save().then((saved) => saved && onSaved())}
            >
              {busy === 'saving' ? 'Saving...' : earlier ? 'Use the new one' : 'Save'}
            </button>
            <button className={BUTTON} style={PLAIN} disabled={busy !== ''} onClick={discard}>
              {earlier ? 'Keep my note' : 'Throw away'}
            </button>
          </div>
        </>
      )}
      {error && (
        <p role="alert" className="mt-3 text-xs" style={{ color: 'var(--color-error)' }}>
          {error}
        </p>
      )}
      {done && (
        <p role="status" className="mt-3 text-xs" style={{ color: 'var(--color-success)' }}>
          {done}{' '}
          {question && (
            <button
              className={BUTTON}
              style={PLAIN}
              onClick={() => {
                setComposerDraft(question);
                navigate('/');
              }}
            >
              Ask the question again
            </button>
          )}
        </p>
      )}
    </section>
  );
}
