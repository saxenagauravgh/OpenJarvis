import { useEffect, useRef } from 'react';

/** An in-page confirmation (window.confirm is unreliable inside the desktop app). */
export function ConfirmDialog({
  message,
  confirmLabel,
  onConfirm,
  onCancel,
}: {
  message: string;
  confirmLabel: string;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const cancelRef = useRef<HTMLButtonElement>(null);
  const returnTo = useRef<Element | null>(null);

  useEffect(() => {
    returnTo.current = document.activeElement;
    cancelRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onCancel();
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      (returnTo.current as HTMLElement | null)?.focus?.();
    };
  }, [onCancel]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ background: 'rgba(0,0,0,0.5)' }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Please confirm"
        className="max-w-sm w-full p-4 rounded-xl flex flex-col gap-3"
        style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-border)' }}
      >
        <p className="text-sm break-words" style={{ color: 'var(--color-text)' }}>
          {message}
        </p>
        <div className="flex gap-2 justify-end">
          <button ref={cancelRef} type="button" className="oj-btn" onClick={onCancel}>
            Cancel
          </button>
          <button type="button" className="oj-btn" onClick={onConfirm}>
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
