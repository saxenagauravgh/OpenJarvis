import { useEffect, useState, type FormEvent } from 'react';
import { CheckCircle2, ExternalLink, KeyRound, Loader2 } from 'lucide-react';
import {
  GET_KEY_URL,
  hasGeminiKey,
  saveAndCheckGeminiKey,
  type KeyCheck,
} from '../lib/gemini-key';
import { useAppStore } from '../lib/store';

export function GeminiKeyDialogView({
  hasKey,
  value,
  busy,
  result,
  onChange,
  onSubmit,
  onClose,
}: {
  hasKey: boolean;
  value: string;
  busy: boolean;
  result: KeyCheck | null;
  onChange: (value: string) => void;
  onSubmit: () => void;
  onClose: () => void;
}) {
  const muted = { color: 'var(--color-text-secondary)' };
  const primary = { background: 'var(--color-accent)', color: 'var(--color-on-accent)' };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSubmit();
  };
  return (
    <div
      className="fixed inset-0 z-50 flex overflow-y-auto p-4"
      style={{ background: 'rgb(0 0 0 / 0.6)' }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="gemini-key-title"
        className="w-full max-w-md m-auto p-6 rounded-2xl"
        style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-border)' }}
      >
        <h2
          id="gemini-key-title"
          className="flex items-center gap-2 text-lg font-semibold mb-2"
          style={{ color: 'var(--color-text)' }}
        >
          <KeyRound size={20} style={{ color: 'var(--color-accent)' }} />
          {result?.ok ? 'Your key works' : 'Connect Jarvis to Gemini'}
        </h2>
        {result?.ok ? (
          <>
            <p role="status" className="flex items-start gap-2 text-sm mb-5" style={muted}>
              <CheckCircle2 size={18} className="shrink-0" style={{ color: 'var(--color-success)' }} />
              Google accepted it. It is saved safely on this Mac, so you will not need it again.
            </p>
            <button
              type="button"
              autoFocus
              onClick={onClose}
              className="w-full px-4 py-2.5 rounded-xl text-sm font-medium cursor-pointer"
              style={primary}
            >
              Start learning
            </button>
          </>
        ) : (
          <form onSubmit={submit}>
            <p className="text-sm mb-4" style={muted}>
              Jarvis uses Google Gemini to teach. Without a key, a much weaker offline tutor
              answers and makes more mistakes.
            </p>
            <ol className="text-sm mb-4 flex flex-col gap-2 list-decimal pl-5" style={{ color: 'var(--color-text)' }}>
              <li>
                <a
                  href={GET_KEY_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 underline"
                  style={{ color: 'var(--color-accent)' }}
                >
                  Open Google&apos;s key page
                  <ExternalLink size={12} />
                </a>{' '}
                and sign in.
              </li>
              <li>Press Create API key, then copy it.</li>
              <li>Paste it here.</li>
            </ol>
            <input
              type="password"
              autoFocus
              autoComplete="off"
              spellCheck={false}
              aria-label="Gemini key"
              value={value}
              onChange={(event) => onChange(event.target.value)}
              placeholder={hasKey ? 'Paste a new key, or test the saved one' : 'Paste your Gemini key'}
              className="w-full px-3 py-2.5 rounded-xl text-sm mb-3"
              style={{
                background: 'var(--color-bg)',
                border: '1px solid var(--color-border)',
                color: 'var(--color-text)',
              }}
            />
            {result && (
              <p role="alert" className="text-sm mb-3" style={{ color: 'var(--color-error)' }}>
                {result.message}
              </p>
            )}
            <button
              type="submit"
              disabled={busy || (!value.trim() && !hasKey)}
              className="w-full px-4 py-2.5 rounded-xl text-sm font-medium flex items-center justify-center gap-2 cursor-pointer disabled:cursor-not-allowed disabled:opacity-50"
              style={primary}
            >
              {busy && <Loader2 size={16} className="animate-spin" />}
              {busy ? 'Checking with Google...' : value.trim() || !hasKey ? 'Save and test' : 'Test the saved key'}
            </button>
            <button
              type="button"
              onClick={onClose}
              disabled={busy}
              className="w-full mt-2 px-4 py-2 text-sm cursor-pointer"
              style={muted}
            >
              Not now
            </button>
          </form>
        )}
      </div>
    </div>
  );
}

/** Opened on first use without a key, and by every "Fix key" button. */
export function GeminiKeyDialog() {
  const close = useAppStore((s) => s.setKeyDialogOpen);
  const [hasKey, setHasKey] = useState(false);
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<KeyCheck | null>(null);

  useEffect(() => {
    void hasGeminiKey().then(setHasKey);
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') close(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [close]);

  const submit = async () => {
    setBusy(true);
    setResult(null);
    try {
      setResult(await saveAndCheckGeminiKey(value));
      if (value.trim()) setHasKey(true);
    } catch (error) {
      setResult({ ok: false, message: error instanceof Error ? error.message : String(error) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <GeminiKeyDialogView
      hasKey={hasKey}
      value={value}
      busy={busy}
      result={result}
      onChange={(next) => {
        setValue(next);
        setResult(null);
      }}
      onSubmit={() => void submit()}
      onClose={() => close(false)}
    />
  );
}
