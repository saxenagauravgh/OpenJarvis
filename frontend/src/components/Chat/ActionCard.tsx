import { useState } from 'react';
import { saveAsPdf } from '../../lib/export-pdf';
import {
  answerBefore,
  canSaveFiles,
  chooseSaveFolder,
  saveAnswers,
  showSavedFile,
  titleFor,
} from '../../lib/save-file';
import { useAppStore } from '../../lib/store';
import { chooseStudyFolder, stopStudyFolder } from '../../lib/study-material';
import type { ChatMessage, FolderAction, SaveAction } from '../../types';
import { SettingActionCard } from './SettingActionCard';

const PILL = 'hud-pill px-3 py-1 rounded-full text-xs cursor-pointer disabled:opacity-50';
const MAIN = { background: 'var(--color-accent)', color: 'var(--color-on-accent)' };
const OUTLINE = { border: '1px solid var(--color-border)', color: 'var(--color-text)' };

/** Something Jarvis offers to do. Nothing happens until its button is pressed. */
export function ActionCard({ message }: { message: ChatMessage }) {
  const { action } = message;
  if (action?.setting === 'save_answer') return <SaveCard message={message} action={action} />;
  if (action?.setting === 'study_folder') return <FolderCard message={message} action={action} />;
  return action ? <SettingActionCard message={message} action={action} /> : null;
}

interface Choice {
  name: string;
  run: () => Promise<void> | void;
  main?: boolean;
}

function Card({ text, choices }: { text: string; choices: Choice[] }) {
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
      {problem && (
        <p role="alert" className="w-full text-xs" style={{ color: 'var(--color-error)' }}>
          {problem}
        </p>
      )}
    </div>
  );
}

/** Returns what stores the next state of the offer in the chat. */
function useStore<A extends SaveAction | FolderAction>(message: ChatMessage, action: A) {
  const chat = useAppStore((state) => state.activeId);
  const patchMessage = useAppStore((state) => state.patchMessage);
  return (next: Partial<A>) => {
    if (chat) patchMessage(chat, message.id, { action: { ...action, ...next } });
  };
}

function SaveCard({ message, action }: { message: ChatMessage; action: SaveAction }) {
  const store = useStore(message, action);
  const save = async () => {
    const { messages } = useAppStore.getState();
    const id = action.value === 'this' ? message.id : answerBefore(messages, message.id);
    const answer = messages.find((m) => m.id === id);
    if (!id || !answer) throw new Error('There is no answer to save yet.');
    const title = titleFor(messages, id);
    const answers = [{ messageId: id, boardOnly: answer.live }];
    if (!canSaveFiles()) {
      await saveAsPdf(title, answers);
      return;
    }
    if (action.path) await chooseSaveFolder(action.path);
    store({ status: 'applied', saved: await saveAnswers(title, answers) });
  };

  if (action.status === 'dismissed') return <Card text="Not saved" choices={[]} />;
  if (action.saved) {
    const { name, folder } = action.saved;
    return (
      <Card
        text={`Saved “${name}” in ${folder}`}
        choices={[{ name: 'Show in Finder', run: () => showSavedFile(name).then(() => {}) }]}
      />
    );
  }
  return (
    <Card
      text={action.label ? `Save as a PDF in ${action.label}` : 'Save as a PDF in your folder'}
      choices={[
        { name: 'Save', run: save, main: true },
        { name: 'Not now', run: () => store({ status: 'dismissed' }) },
      ]}
    />
  );
}

function FolderCard({ message, action }: { message: ChatMessage; action: FolderAction }) {
  const store = useStore(message, action);
  const { assistant, assistantName, label, replaces, previous } = action;
  const apply = async () => {
    await chooseStudyFolder(assistant, action.value);
    store({ status: 'applied' });
  };
  const undo = async () => {
    await (previous ? chooseStudyFolder(assistant, previous) : stopStudyFolder(assistant));
    store({ status: 'proposed' });
  };

  if (action.status === 'dismissed') return <Card text="Folder not added" choices={[]} />;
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
        { name: 'Not now', run: () => store({ status: 'dismissed' }) },
      ]}
    />
  );
}
