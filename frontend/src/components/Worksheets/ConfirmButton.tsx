import { useState } from 'react';
import { Trash2 } from 'lucide-react';

/** Removes something, but only at the second press. */
export function ConfirmButton({
  label,
  question,
  busy,
  onConfirm,
}: {
  label: string;
  /** Shown after the first press. */
  question: string;
  busy: boolean;
  onConfirm: () => void;
}) {
  const [asking, setAsking] = useState(false);
  return (
    <button
      className="oj-btn"
      disabled={busy}
      aria-label={asking ? question : label}
      title={label}
      onBlur={() => setAsking(false)}
      onClick={() => {
        if (asking) onConfirm();
        setAsking(!asking);
      }}
    >
      <Trash2 size={14} aria-hidden />
      {asking && question}
    </button>
  );
}
