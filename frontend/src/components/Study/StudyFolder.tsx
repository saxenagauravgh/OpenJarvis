import { useCallback, useEffect, useRef, useState } from 'react';
import { FolderSync } from 'lucide-react';
import { isTauri } from '../../lib/api';
import {
  checkStudyFolder,
  chooseStudyFolder,
  getStudyFolder,
  howLongAgo,
  stopStudyFolder,
  type StudyFolderState,
} from '../../lib/study-material';
import { BUTTON, CARD, FIELD, MAIN, MUTED, PLAIN, problemText, SOFT, TEXT } from './styles';

const POLL_MS = 1500;

/** Whether the folder is being read just now. */
export const isReading = (folder: StudyFolderState): boolean =>
  !!folder.path && !folder.problem && (!!folder.checking || !folder.checked);

/** The folder and what became of its files. */
export function FolderSummary({ folder }: { folder: StudyFolderState }) {
  const count = folder.files ?? 0;
  const files = `${count} file${count === 1 ? '' : 's'}`;
  const unread = folder.unread ?? [];
  return (
    <div className="text-xs">
      <div className="text-sm" dir="auto" style={{ ...TEXT, overflowWrap: 'anywhere' }}>
        {folder.path}
      </div>
      <p role="status" className="mt-1" style={MUTED}>
        {isReading(folder)
          ? `Reading the folder. ${files} so far. You can leave this page.`
          : `${files}, checked ${howLongAgo(folder.checked ?? '')}`}
      </p>
      {folder.problem && (
        <p role="alert" className="mt-2" style={{ color: 'var(--color-warning)' }}>
          {folder.problem}
        </p>
      )}
      {!!folder.leftOut && (
        <p className="mt-2" style={{ color: 'var(--color-warning)' }}>
          Only the first {folder.limit} files are read. {folder.leftOut} were left out.
        </p>
      )}
      {unread.length > 0 && (
        <details className="mt-2" style={SOFT}>
          <summary className="cursor-pointer">
            {unread.length} file{unread.length === 1 ? '' : 's'} could not be fully read
          </summary>
          <ul className="mt-1 max-h-48 overflow-y-auto pl-4">
            {unread.map((file) => (
              <li key={file.name} className="mt-1" style={{ overflowWrap: 'anywhere' }}>
                <span dir="auto">{file.name}</span>: {file.why}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

/** Choose a folder that Study Material keeps up with. */
export function StudyFolder({
  assistant,
  onChange,
}: {
  assistant: string;
  /** Something may have been added or taken out. */
  onChange: () => void;
}) {
  const [folder, setFolder] = useState<StudyFolderState | null>(null);
  const [typed, setTyped] = useState('');
  const [stopping, setStopping] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const seen = useRef('');

  const show = useCallback(
    (next: StudyFolderState) => {
      setFolder(next);
      // The list of documents is only loaded again when it can have changed.
      const state = `${next.path}|${next.files}|${next.checked}`;
      if (seen.current && seen.current !== state) onChange();
      seen.current = state;
    },
    [onChange],
  );

  const attempt = async (step: () => Promise<StudyFolderState | null>) => {
    setBusy(true);
    setError('');
    try {
      const next = await step();
      if (next) show(next);
      setStopping(false);
    } catch (problem) {
      setError(problemText(problem));
    } finally {
      setBusy(false);
    }
  };

  const reading = !!folder && isReading(folder);
  useEffect(() => {
    let left = false;
    const load = () =>
      getStudyFolder(assistant).then(
        (next) => !left && show(next),
        (problem) => !left && setError(problemText(problem)),
      );
    if (!folder) void load();
    const timer = reading ? setInterval(() => void load(), POLL_MS) : undefined;
    return () => {
      left = true;
      clearInterval(timer);
    };
  }, [assistant, folder, reading, show]);

  const choose = () =>
    attempt(async () => {
      let path = typed.trim();
      if (isTauri()) {
        const { open } = await import('@tauri-apps/plugin-dialog');
        const chosen = await open({
          directory: true,
          multiple: false,
          title: 'Choose your study folder',
        });
        path = typeof chosen === 'string' ? chosen : '';
      }
      return path ? chooseStudyFolder(assistant, path) : null;
    });

  return (
    <section className="mt-4 rounded-xl p-5" style={CARD} aria-label="Follow a folder">
      <h2 className="flex items-center gap-2 text-sm font-semibold" style={TEXT}>
        <FolderSync size={16} aria-hidden /> Follow a folder
      </h2>
      {folder?.path ? (
        <div className="mt-3">
          <FolderSummary folder={folder} />
          {stopping ? (
            <div role="alert" className="mt-3 flex flex-wrap items-center gap-2 text-xs">
              <span style={SOFT}>
                Stop following it and remove its files from Study Material? The folder itself is
                not touched.
              </span>
              <button
                className={BUTTON}
                style={{ background: 'var(--color-error)', color: 'white' }}
                disabled={busy}
                onClick={() => void attempt(() => stopStudyFolder(assistant))}
              >
                Stop following
              </button>
              <button className={BUTTON} style={PLAIN} onClick={() => setStopping(false)}>
                Keep it
              </button>
            </div>
          ) : (
            <div className="mt-3 flex flex-wrap gap-2">
              <button
                className={BUTTON}
                style={PLAIN}
                disabled={busy || reading}
                onClick={() => void attempt(() => checkStudyFolder(assistant))}
              >
                Check now
              </button>
              <button className={BUTTON} style={PLAIN} onClick={() => setStopping(true)}>
                Stop following
              </button>
            </div>
          )}
        </div>
      ) : (
        <>
          <p className="mt-2 text-xs" style={SOFT}>
            Choose a folder with your books and notes. While Jarvis is open it picks up new,
            changed and deleted files by itself. It never changes the files. Scans are read on
            this computer only.
          </p>
          <div className="mt-3 flex gap-2">
            {!isTauri() && (
              <input
                value={typed}
                onChange={(event) => setTyped(event.target.value)}
                placeholder="Path of the folder"
                aria-label="Path of the folder"
                className="min-w-0 flex-1 rounded-lg px-3 py-1.5 text-xs"
                style={FIELD}
              />
            )}
            <button
              className="rounded-lg px-3 py-1.5 text-xs cursor-pointer disabled:opacity-50"
              style={MAIN}
              disabled={busy || !folder || (!isTauri() && !typed.trim())}
              onClick={() => void choose()}
            >
              Choose folder
            </button>
          </div>
        </>
      )}
      {error && (
        <p role="alert" className="mt-3 text-xs" style={{ color: 'var(--color-error)' }}>
          {error}
        </p>
      )}
    </section>
  );
}
