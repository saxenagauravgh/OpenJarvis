import { useEffect, useState } from 'react';
import { toast } from 'sonner';
import { listChatBackups, restoreChatBackup, type ChatBackup } from '../lib/chat-backup';

const day = (date: string) =>
  new Date(`${date}T12:00:00`).toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' });

/** Settings: bring back chats from one of the daily copies. */
export function ChatBackups() {
  const [backups, setBackups] = useState<ChatBackup[]>([]);
  const [chosen, setChosen] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    listChatBackups()
      .then((found) => {
        if (cancelled) return;
        setBackups(found);
        setChosen(found[0]?.date ?? '');
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const restore = async () => {
    setBusy(true);
    try {
      const count = await restoreChatBackup(chosen);
      toast.success(
        count ? `${count} chat${count === 1 ? '' : 's'} brought back.` : 'Nothing was missing.',
      );
    } catch (error) {
      toast.error(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex items-center justify-between gap-4 py-3">
      <div>
        <div className="text-sm" style={{ color: 'var(--color-text)' }}>Backups</div>
        <div className="text-xs mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>
          {backups.length
            ? 'Jarvis copies your chats every day. Restoring only adds missing chats'
            : 'Jarvis will copy your chats every day'}
        </div>
      </div>
      {backups.length > 0 && (
        <div className="flex gap-2">
          <select
            aria-label="Backup to restore"
            value={chosen}
            onChange={(event) => setChosen(event.target.value)}
            className="text-xs px-2 py-1.5 rounded-lg cursor-pointer"
            style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
          >
            {backups.map((backup) => (
              <option key={backup.date} value={backup.date}>
                {day(backup.date)} ({backup.chats})
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => void restore()}
            disabled={busy || !chosen}
            className="px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer disabled:opacity-50"
            style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text-secondary)', border: '1px solid var(--color-border)' }}
          >
            {busy ? 'Restoring...' : 'Restore'}
          </button>
        </div>
      )}
    </div>
  );
}
