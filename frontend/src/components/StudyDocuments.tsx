import { useCallback, useEffect, useRef, useState } from 'react';
import { FileText } from 'lucide-react';
import {
  deleteStudyMaterial,
  describeDocument,
  listStudyMaterial,
  readStudyMaterial,
  replaceStudyMaterial,
  type StudyDocument,
  type StudyText,
} from '../lib/study-material';

export type RowState = 'deleting' | 'replacing' | undefined;

const MUTED = { color: 'var(--color-text-tertiary)' };
const BUTTON = 'rounded-lg px-2.5 py-1 text-xs cursor-pointer disabled:opacity-50';
const PLAIN = {
  border: '1px solid var(--color-border)',
  color: 'var(--color-text-secondary)',
  background: 'transparent',
};

export function StudyDocumentRow({
  document,
  confirming = false,
  state,
  text,
  onRead,
  onMore,
  onReplace,
  onAskDelete,
  onDelete,
  onKeep,
}: {
  document: StudyDocument;
  confirming?: boolean;
  state?: RowState;
  /** What Jarvis read, when it is open. */
  text?: StudyText;
  onRead: () => void;
  onMore: () => void;
  onReplace: () => void;
  onAskDelete: () => void;
  onDelete: () => void;
  onKeep: () => void;
}) {
  const noPages = document.type === 'pdf' && document.pages === null;
  return (
    <li className="py-3" style={{ borderTop: '1px solid var(--color-border)' }}>
      <div className="flex items-start gap-2.5">
        <FileText size={16} className="mt-0.5 shrink-0" style={MUTED} aria-hidden />
        <div className="min-w-0 flex-1">
          <div
            className="text-sm"
            dir="auto"
            style={{ color: 'var(--color-text)', overflowWrap: 'anywhere' }}
          >
            {document.title}
          </div>
          <div className="text-xs mt-0.5" style={MUTED}>
            {describeDocument(document)}
            {noPages && '. Press Replace and choose the file again to get page numbers'}
          </div>
        </div>
      </div>
      {confirming ? (
        <div role="alert" className="mt-2 flex flex-wrap items-center gap-2 pl-6 text-xs">
          <span style={{ color: 'var(--color-text-secondary)' }}>
            Remove this from Study Material? Your own copy of the file is not touched.
          </span>
          <button
            className={BUTTON}
            style={{ background: 'var(--color-error)', color: 'white' }}
            disabled={state === 'deleting'}
            onClick={onDelete}
          >
            {state === 'deleting' ? 'Removing...' : 'Remove'}
          </button>
          <button className={BUTTON} style={PLAIN} onClick={onKeep}>
            Keep it
          </button>
        </div>
      ) : (
        <div className="mt-2 flex flex-wrap gap-2 pl-6">
          <button className={BUTTON} style={PLAIN} onClick={onRead} aria-expanded={!!text}>
            {text ? 'Hide text' : 'See what Jarvis read'}
          </button>
          <button
            className={BUTTON}
            style={PLAIN}
            disabled={state === 'replacing'}
            onClick={onReplace}
          >
            {state === 'replacing' ? 'Reading the new file...' : 'Replace'}
          </button>
          <button className={BUTTON} style={PLAIN} onClick={onAskDelete}>
            Delete
          </button>
        </div>
      )}
      {text && (
        <div
          className="mt-2 ml-6 max-h-80 overflow-y-auto rounded-lg p-3 text-xs"
          style={{ background: 'var(--color-bg)', color: 'var(--color-text-secondary)' }}
        >
          {text.passages.map((passage, index) => (
            <div key={index} className="mb-3">
              {passage.page !== null && passage.page !== text.passages[index - 1]?.page && (
                <div className="mb-1 font-medium" style={MUTED}>
                  Page {passage.page}
                </div>
              )}
              <p dir="auto" className="whitespace-pre-wrap" style={{ overflowWrap: 'anywhere' }}>
                {passage.text}
              </p>
            </div>
          ))}
          {text.passages.length < text.total && (
            <button className={BUTTON} style={PLAIN} onClick={onMore}>
              Show more
            </button>
          )}
        </div>
      )}
    </li>
  );
}

/** Everything in Study Material. *version* changes when something was added. */
export function StudyDocuments({ version }: { version: number }) {
  const [documents, setDocuments] = useState<StudyDocument[] | null>(null);
  const [open, setOpen] = useState<{ id: string; text: StudyText } | null>(null);
  const [confirming, setConfirming] = useState('');
  const [busy, setBusy] = useState<{ id: string; state: RowState } | null>(null);
  const [error, setError] = useState('');
  const [warning, setWarning] = useState('');
  const chooser = useRef<HTMLInputElement>(null);
  const replacing = useRef<StudyDocument | null>(null);

  /** Run one step, showing why it failed instead of failing silently. */
  const attempt = useCallback(async (step: () => Promise<void>) => {
    setError('');
    setWarning('');
    try {
      await step();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : 'That did not work.');
    } finally {
      setBusy(null);
    }
  }, []);

  const refresh = useCallback(async () => setDocuments(await listStudyMaterial()), []);

  useEffect(() => {
    void attempt(refresh);
  }, [attempt, refresh, version]);

  const read = (id: string) =>
    attempt(async () => {
      if (open?.id === id) setOpen(null);
      else setOpen({ id, text: await readStudyMaterial(id, 0) });
    });

  const more = (id: string) =>
    attempt(async () => {
      if (open?.id !== id) return;
      const next = await readStudyMaterial(id, open.text.passages.length);
      setOpen({
        id,
        text: { ...next, passages: [...open.text.passages, ...next.passages] },
      });
    });

  const remove = (id: string) => {
    setBusy({ id, state: 'deleting' });
    return attempt(async () => {
      await deleteStudyMaterial(id);
      setConfirming('');
      if (open?.id === id) setOpen(null);
      await refresh();
    });
  };

  const replace = (file: File | undefined) => {
    const document = replacing.current;
    if (!document || !file) return;
    setBusy({ id: document.id, state: 'replacing' });
    void attempt(async () => {
      const notice = await replaceStudyMaterial(document, file);
      setOpen(null);
      await refresh();
      setWarning(notice);
    });
  };

  return (
    <section className="mt-6" aria-label="Your files">
      <h2 className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>
        What Jarvis has read
      </h2>
      {error && (
        <p role="alert" className="mt-2 text-xs" style={{ color: 'var(--color-error)' }}>
          {error}
        </p>
      )}
      {warning && (
        <p role="status" className="mt-2 text-xs" style={{ color: 'var(--color-warning)' }}>
          {warning}
        </p>
      )}
      {documents?.length === 0 && (
        <p className="mt-2 text-sm" style={MUTED}>
          Nothing yet. Add a book or your notes above.
        </p>
      )}
      <input
        ref={chooser}
        type="file"
        className="hidden"
        accept=".txt,.md,.pdf,.docx,.csv,.png,.jpg,.jpeg,.webp"
        onChange={(event) => {
          replace(event.target.files?.[0]);
          event.target.value = '';
        }}
      />
      <ul className="mt-3">
        {documents?.map((document) => (
          <StudyDocumentRow
            key={document.id}
            document={document}
            confirming={confirming === document.id}
            state={busy?.id === document.id ? busy.state : undefined}
            text={open?.id === document.id ? open.text : undefined}
            onRead={() => void read(document.id)}
            onMore={() => void more(document.id)}
            onReplace={() => {
              replacing.current = document;
              chooser.current?.click();
            }}
            onAskDelete={() => setConfirming(document.id)}
            onDelete={() => void remove(document.id)}
            onKeep={() => setConfirming('')}
          />
        ))}
      </ul>
    </section>
  );
}
