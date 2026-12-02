import { useEffect, useState } from 'react';
import { getProxySettings, saveProxySettings } from '../../lib/api';

const inputStyle = {
  background: 'var(--color-bg-secondary)',
  color: 'var(--color-text)',
  border: '1px solid var(--color-border)',
};

function Row({ label, description, children }: { label: string; description?: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 py-3" style={{ borderBottom: '1px solid var(--color-border-subtle)' }}>
      <div className="min-w-0">
        <div className="text-sm" style={{ color: 'var(--color-text)' }}>{label}</div>
        {description && (
          <div className="text-xs mt-0.5 break-words" style={{ color: 'var(--color-text-tertiary)' }}>{description}</div>
        )}
      </div>
      <div>{children}</div>
    </div>
  );
}

/**
 * Network proxy for the desktop app (e.g. an office network). Saved to
 * ~/.openjarvis/proxy.json, password in the OS secure store. Applied when
 * the app starts, so a restart is needed after saving.
 */
export function ProxySettings() {
  const [loaded, setLoaded] = useState(false);
  const [enabled, setEnabled] = useState(false);
  const [url, setUrl] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [hasPassword, setHasPassword] = useState(false);
  const [noProxy, setNoProxy] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    getProxySettings()
      .then((s) => {
        if (s) {
          setEnabled(s.enabled);
          setUrl(s.url);
          setUsername(s.username);
          setNoProxy(s.no_proxy);
          setHasPassword(s.has_password);
        }
      })
      .catch((e) => setError(String(e?.message ?? e)))
      .finally(() => setLoaded(true));
  }, []);

  const save = async (opts?: { clearPassword?: boolean }) => {
    setError('');
    setMessage('');
    try {
      const pw = opts?.clearPassword ? '' : password ? password : undefined;
      await saveProxySettings({ enabled, url, username, noProxy, password: pw });
      if (opts?.clearPassword) setHasPassword(false);
      else if (password) setHasPassword(true);
      setPassword('');
      setMessage('Saved. Quit and reopen the app to apply.');
    } catch (e: any) {
      setError(String(e?.message ?? e));
    }
  };

  if (!loaded) return null;

  return (
    <div>
      <Row label="Use a proxy" description="Turn on inside an office network. Local connections (this computer) never use the proxy.">
        <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} aria-label="Use a proxy" />
      </Row>
      <Row label="Proxy address" description="host:port, e.g. http://10.0.0.1:3128">
        <input
          type="text"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="http://proxy.example:3128"
          disabled={!enabled}
          className="text-sm px-3 py-1.5 rounded-lg outline-none w-56"
          style={inputStyle}
        />
      </Row>
      <Row label="Username" description="Leave empty if the proxy needs no login">
        <input
          type="text"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          disabled={!enabled}
          autoComplete="off"
          className="text-sm px-3 py-1.5 rounded-lg outline-none w-56"
          style={inputStyle}
        />
      </Row>
      <Row label="Password" description={hasPassword ? 'A password is saved in secure storage. Type to replace it.' : 'Stored in the system secure storage'}>
        <div className="flex items-center gap-2">
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder={hasPassword ? '••••••••' : ''}
            disabled={!enabled}
            autoComplete="new-password"
            className="text-sm px-3 py-1.5 rounded-lg outline-none w-56"
            style={inputStyle}
          />
          {hasPassword && (
            <button type="button" className="text-xs underline" style={{ color: 'var(--color-text-secondary)' }} onClick={() => save({ clearPassword: true })}>
              Remove
            </button>
          )}
        </div>
      </Row>
      <Row label="Bypass proxy for" description="Extra hosts, comma separated (e.g. intranet.local, 10.*)">
        <input
          type="text"
          value={noProxy}
          onChange={(e) => setNoProxy(e.target.value)}
          disabled={!enabled}
          className="text-sm px-3 py-1.5 rounded-lg outline-none w-56"
          style={inputStyle}
        />
      </Row>
      <div className="flex items-center gap-3 pt-3">
        <button
          type="button"
          onClick={() => save()}
          className="text-sm px-3 py-1.5 rounded-lg"
          style={{ background: 'var(--color-accent)', color: 'white' }}
        >
          Save proxy settings
        </button>
        {message && <span className="text-xs" style={{ color: 'var(--color-success)' }}>{message}</span>}
        {error && <span className="text-xs" style={{ color: 'var(--color-error)' }}>{error}</span>}
      </div>
    </div>
  );
}
