import { AlertTriangle } from 'lucide-react';
import { describeAssistantError } from '../../lib/assistants';

export function ErrorCard({
  error,
  onRetry,
  onConfirmAge,
}: {
  error: unknown;
  onRetry?: () => void;
  onConfirmAge?: () => void;
}) {
  const { title, message } = describeAssistantError(error);
  const isAge = (error as { kind?: string })?.kind === 'age';
  return (
    <div
      role="alert"
      className="flex gap-3 p-3 rounded-lg text-sm"
      style={{ border: '1px solid var(--color-error)', background: 'var(--color-bg-secondary)' }}
    >
      <AlertTriangle size={16} style={{ color: 'var(--color-error)', flexShrink: 0, marginTop: 2 }} />
      <div className="flex-1">
        <p className="font-medium" style={{ color: 'var(--color-text)' }}>
          Error: {title}
        </p>
        <p style={{ color: 'var(--color-text-secondary)' }}>{message}</p>
        <div className="flex gap-2 mt-2">
          {isAge && onConfirmAge && (
            <button type="button" className="oj-btn" onClick={onConfirmAge}>
              Confirm age again
            </button>
          )}
          {onRetry && (
            <button type="button" className="oj-btn" onClick={onRetry}>
              Try again
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
