/** A small dropdown in the chat header to pick the active assistant. */
import { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, UserCog } from 'lucide-react';
import { toast } from 'sonner';
import { selectActiveAssistant, useAppStore } from '../../lib/store';
import { assistantName } from '../../lib/assistants';

export function AssistantSwitcher() {
  const assistants = useAppStore((s) => s.assistants);
  const active = useAppStore(selectActiveAssistant);
  const activeId = useAppStore((s) => s.activeAssistantId);
  const activate = useAppStore((s) => s.activateAssistant);
  const streaming = useAppStore((s) => s.streamState.isStreaming);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const pick = async (id: string) => {
    setOpen(false);
    if (id === activeId) return;
    setBusy(true);
    try {
      await activate(id);
    } catch {
      toast.error('Could not switch assistant. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        disabled={busy || streaming}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={`Assistant: ${assistantName(active)}. Change assistant`}
        title={streaming ? 'Wait for the reply to finish' : 'Change assistant'}
        className="hud-pill inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs cursor-pointer disabled:opacity-50 disabled:cursor-default"
        style={{
          border: '1px solid var(--color-border)',
          color: 'var(--color-text-secondary)',
          background: 'transparent',
        }}
      >
        <UserCog size={12} style={{ color: 'var(--color-accent)' }} />
        <span className="truncate max-w-[160px]">{assistantName(active)}</span>
        <ChevronDown size={12} />
      </button>
      {open && (
        <ul
          role="listbox"
          aria-label="Assistants"
          className="absolute left-0 top-full mt-1 z-40 min-w-[200px] max-h-[300px] overflow-y-auto rounded-lg py-1"
          style={{
            background: 'var(--color-bg-secondary)',
            border: '1px solid var(--color-border)',
          }}
        >
          {assistants.length === 0 && (
            <li className="px-3 py-2 text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
              No assistants loaded.
            </li>
          )}
          {assistants.map((a) => (
            <li key={a.id} role="option" aria-selected={a.id === activeId}>
              <button
                type="button"
                onClick={() => void pick(a.id)}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-xs text-left cursor-pointer"
                style={{
                  color: a.id === activeId ? 'var(--color-accent)' : 'var(--color-text)',
                  background: 'transparent',
                }}
              >
                <span className="flex-1 truncate">{a.name}</span>
                {a.id === activeId && <Check size={12} />}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
