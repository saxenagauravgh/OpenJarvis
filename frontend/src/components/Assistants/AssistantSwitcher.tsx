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
  const triggerRef = useRef<HTMLButtonElement>(null);
  const itemRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const menuId = 'assistant-switcher-menu';

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open]);

  // Move focus into the menu when it opens: to the current assistant.
  useEffect(() => {
    if (!open) return;
    const at = Math.max(0, assistants.findIndex((a) => a.id === activeId));
    itemRefs.current[at]?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const closeMenu = (returnFocus: boolean) => {
    setOpen(false);
    if (returnFocus) triggerRef.current?.focus();
  };

  const onMenuKey = (e: React.KeyboardEvent) => {
    const count = assistants.length;
    if (e.key === 'Escape') {
      e.preventDefault();
      closeMenu(true);
      return;
    }
    if (e.key === 'Tab') {
      setOpen(false);
      return;
    }
    if (!count) return;
    const current = itemRefs.current.findIndex((el) => el === document.activeElement);
    let next = -1;
    if (e.key === 'ArrowDown') next = (current + 1) % count;
    else if (e.key === 'ArrowUp') next = (current - 1 + count) % count;
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = count - 1;
    if (next >= 0) {
      e.preventDefault();
      itemRefs.current[next]?.focus();
    }
  };

  const pick = async (id: string) => {
    closeMenu(true);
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
      <span role="status" aria-live="polite" className="sr-only">
        {busy ? 'Switching assistant...' : ''}
      </span>
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen((v) => !v)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown' && !open) {
            e.preventDefault();
            setOpen(true);
          }
        }}
        disabled={busy || streaming}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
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
          id={menuId}
          role="menu"
          aria-label="Assistants"
          onKeyDown={onMenuKey}
          className="absolute left-0 top-full mt-1 z-40 min-w-[200px] max-h-[300px] overflow-y-auto rounded-lg py-1"
          style={{
            background: 'var(--color-bg-secondary)',
            border: '1px solid var(--color-border)',
          }}
        >
          {assistants.length === 0 && (
            <li role="none" className="px-3 py-2 text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
              No assistants loaded.
            </li>
          )}
          {assistants.map((a, i) => (
            <li key={a.id} role="none">
              <button
                ref={(el) => {
                  itemRefs.current[i] = el;
                }}
                type="button"
                role="menuitemradio"
                aria-checked={a.id === activeId}
                tabIndex={-1}
                onClick={() => void pick(a.id)}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-xs text-left cursor-pointer"
                style={{
                  color: a.id === activeId ? 'var(--color-accent)' : 'var(--color-text)',
                  background: 'transparent',
                }}
              >
                <span className="flex-1 min-w-0 break-words">{a.name}</span>
                {a.id === activeId && <Check size={12} />}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
