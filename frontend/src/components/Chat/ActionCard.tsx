import { useState } from 'react';
import { saveAsPdf } from '../../lib/export-pdf';
import {
  answerBefore,
  canSaveFiles,
  saveAnswers,
  showSavedFile,
  titleFor,
  type FileKind,
} from '../../lib/save-file';
import { useAppStore } from '../../lib/store';
import { chooseStudyFolder, stopStudyFolder } from '../../lib/study-material';
import type { AppAction, ChatMessage, FolderAction, SaveAction } from '../../types';
import { SettingActionCard } from './SettingActionCard';

const PILL = 'hud-pill px-3 py-1 rounded-full text-xs cursor-pointer disabled:opacity-50';
const MAIN = { background: 'var(--color-accent)', color: 'var(--color-on-accent)' };
const OUTLINE = { border: '1px solid var(--color-border)', color: 'var(--color-text)' };

type Store = (next: AppAction) => void;

/** What Jarvis offers to do. Nothing happens until a button is pressed. */
export function ActionCards({ message }: { message: ChatMessage }) {
  const chat = useAppStore((state) => state.activeId);
  const patchMessage = useAppStore((state) => state.patchMessage);
  const actions: AppAction[] = message.actions ?? (message.action ? [message.action] : []);
  return actions.map((action, index) => {
    const store: Store = (next) => {
      // Not from *actions*: another card may have changed while this one was busy.
      const now = useAppStore.getState().messages.find((m) => m.id === message.id)?.actions;
      const changed = (now ?? actions).map((old, i) => (i === index ? next : old));
      if (chat) patchMessage(chat, message.id, { actions: changed });
    };
    const key = `${action.setting} ${action.value}`;
    if (action.setting === 'save_answer') {
      return <SaveCard key={key} message={message} action={action} store={store} />;
    }
    if (action.setting === 'study_folder') {
      return <FolderCard key={key} action={action} store={store} />;
    }
    return <SettingActionCard key={key} action={action} store={store} />;
  });
}

interface Choice {
  name: string;
  run: () => Promise<void> | void;
  main?: boolean;
}

function Card({ text, note, choices = [] }: { text: string; note?: string; choices?: Choice[] }) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const press = async (choice: Choice) => {
    setBusy(true);
    setProblem('');
    try {
      await choice.run();
    } catch (error) {
      setProblem(error instanceof Error ? error.message : 'That did not work.');
    } finally {
      setBusy(false);
    }
  };
  return (
    <div
      className="my-2 flex flex-wrap items-center gap-2 rounded-xl px-3 py-2 text-sm"
      style={{ border: '1px solid var(--color-accent)', background: 'var(--color-accent-subtle)' }}
    >
      <span className="mr-auto" style={{ overflowWrap: 'anywhere' }}>
        {text}
      </span>
      {choices.map((choice) => (
        <button
          key={choice.name}
          type="button"
          className={PILL}
          style={choice.main ? MAIN : OUTLINE}
          disabled={busy}
          onClick={() => void press(choice)}
        >
          {choice.name}
        </button>
      ))}
      {note && (
        <p className="w-full text-xs" style={{ color: 'var(--color-text-secondary)' }}>
          {note}
        </p>
      )}
      {problem && (
        <p role="alert" className="w-full text-xs" style={{ color: 'var(--color-error)' }}>
          {problem}
        </p>
      )}
    </div>
  );
}

function SaveCard({
  message,
  action,
  store,
}: {
  message: ChatMessage;
  action: SaveAction;
  store: Store;
}) {
  const id = useAppStore(({ messages }) =>
    action.value === 'this' ? message.id : answerBefore(messages, message.id),
  );
  const title = useAppStore(({ messages }) => (id ? titleFor(messages, id) : ''));
  const save = async (kind: FileKind) => {
    if (!id) throw new Error('There is no answer to save yet.');
    if (!canSaveFiles()) {
      await saveAsPdf(title, [{ messageId: id }]);
      return;
    }
    const saved = await saveAnswers(title, [{ messageId: id }], kind, action.path);
    store({ ...action, kind, status: 'applied', saved });
  };
  const asked: FileKind = action.kind === 'word' && canSaveFiles() ? 'word' : 'pdf';
  const kinds: FileKind[] = canSaveFiles() ? ['pdf', 'word'] : ['pdf'];

  if (action.status === 'dismissed') return <Card text="Not saved" />;
  if (action.saved) {
    const { saved } = action;
    return (
      <Card
        text={`Saved “${saved.name}” in ${saved.folder}`}
        choices={[{ name: 'Show in Finder', run: () => showSavedFile(saved).then(() => {}) }]}
      />
    );
  }
  return (
    <Card
      text={`Save “${title}” in ${action.label}`}
      note={action.note}
      choices={[
        ...kinds.map((kind) => ({
          name: kind === 'word' ? 'Save as Word' : 'Save as PDF',
          run: () => save(kind),
          main: kind === asked,
        })),
        { name: 'Not now', run: () => store({ ...action, status: 'dismissed' }) },
      ]}
    />
  );
}

function FolderCard({ action, store }: { action: FolderAction; store: Store }) {
  const { assistant, assistantName, label, replaces, previous } = action;
  const apply = async () => {
    await chooseStudyFolder(assistant, action.value);
    store({ ...action, status: 'applied' });
  };
  const undo = async () => {
    await (previous ? chooseStudyFolder(assistant, previous) : stopStudyFolder(assistant));
    store({ ...action, status: 'proposed' });
  };

  if (action.status === 'dismissed') return <Card text="Folder not added" />;
  if (action.status === 'applied') {
    return (
      <Card
        text={`${assistantName} now reads ${label}. Big books take a few minutes; see Study Material.`}
        choices={[{ name: 'Undo', run: undo }]}
      />
    );
  }
  return (
    <Card
      text={`Let ${assistantName} read the folder ${label}${replaces ? ` instead of ${replaces}` : ''}`}
      choices={[
        { name: 'Apply', run: apply, main: true },
        { name: 'Not now', run: () => store({ ...action, status: 'dismissed' }) },
      ]}
    />
  );
}
