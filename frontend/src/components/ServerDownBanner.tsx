import { useEffect, useRef, useState } from 'react';
import { Loader2, RotateCcw } from 'lucide-react';
import { useNavigate } from 'react-router';
import { checkHealth, getSetupStatus, isTauri, startBackend } from '../lib/api';
import { useAppStore } from '../lib/store';

const POLL_MS = 2000;

export function ServerDownBannerView({
  restarting,
  error,
  canRestart,
  developer,
  onRestart,
  onChangeUrl,
}: {
  restarting: boolean;
  error: string;
  canRestart: boolean;
  developer: boolean;
  onRestart: () => void;
  onChangeUrl: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-3 px-4 py-2 text-sm shrink-0"
      style={{
        background: 'color-mix(in srgb, var(--color-error) 8%, transparent)',
        borderBottom: '1px solid color-mix(in srgb, var(--color-error) 15%, transparent)',
        color: 'var(--color-text)',
      }}
    >
      {restarting ? (
        <Loader2 size={14} className="animate-spin shrink-0" />
      ) : (
        <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: 'var(--color-error)' }} />
      )}
      <span className="flex-1 min-w-0">
        {restarting
          ? 'Jarvis is restarting. This can take a minute. Your chats are safe.'
          : error
            ? 'Jarvis could not restart. Quit the app and open it again.'
            : 'Jarvis has stopped answering. Your chats are safe.'}
        {error && !restarting && (
          <details className="text-xs mt-1" style={{ color: 'var(--color-text-secondary)' }}>
            <summary className="cursor-pointer">Details</summary>
            {error}
          </details>
        )}
      </span>
      {canRestart && !restarting && (
        <button
          type="button"
          onClick={onRestart}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer shrink-0"
          style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}
        >
          <RotateCcw size={12} />
          Restart Jarvis
        </button>
      )}
      {(developer || !canRestart) && (
        <button
          type="button"
          onClick={onChangeUrl}
          className="text-sm underline cursor-pointer shrink-0"
          style={{ color: 'var(--color-accent)' }}
        >
          Change URL
        </button>
      )}
    </div>
  );
}

/** Shown while the app's own server does not answer. */
export function ServerDownBanner({ onBack }: { onBack: () => void }) {
  const navigate = useNavigate();
  const developer = useAppStore((s) => s.settings.developerMode);
  // A server at another address is not ours to restart.
  const customUrl = useAppStore((s) => !!s.settings.apiUrl);
  const [restarting, setRestarting] = useState(false);
  const [error, setError] = useState('');
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const restart = async () => {
    setRestarting(true);
    setError('');
    try {
      await startBackend();
      while (mounted.current) {
        await new Promise((resolve) => setTimeout(resolve, POLL_MS));
        const status = await getSetupStatus();
        if (status?.error) throw new Error(status.error);
        if (await checkHealth()) {
          onBack();
          return;
        }
      }
    } catch (reason) {
      if (mounted.current) setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      if (mounted.current) setRestarting(false);
    }
  };

  return (
    <ServerDownBannerView
      restarting={restarting}
      error={error}
      canRestart={isTauri() && !customUrl}
      developer={developer}
      onRestart={() => void restart()}
      onChangeUrl={() => navigate('/settings')}
    />
  );
}
