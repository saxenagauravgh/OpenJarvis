import { useEffect, useState } from 'react';
import { Outlet } from 'react-router';
import { ApprovalBell } from './ApprovalBell';
import { ServerDownBanner } from './ServerDownBanner';
import { Sidebar } from './Sidebar/Sidebar';
import { SystemPulse } from './SystemPulse';
import { useAppStore } from '../lib/store';
import { checkHealth } from '../lib/api';

export function Layout() {
  const developerMode = useAppStore((s) => s.settings.developerMode);
  const sidebarOpen = useAppStore((s) => s.sidebarOpen);
  const lockedMessage = useAppStore((s) => s.serverLockedMessage);
  const [apiReachable, setApiReachable] = useState<boolean | null>(null);

  useEffect(() => {
    const check = () => checkHealth().then(setApiReachable);
    check();
    const interval = setInterval(check, 30000);
    // Another window or the page may have changed the assistants: look again
    // when the app regains focus, at most once every 15 seconds.
    let lastRefresh = Date.now();
    const onFocus = () => {
      check();
      const now = Date.now();
      if (now - lastRefresh >= 15000) {
        lastRefresh = now;
        void useAppStore.getState().refreshAssistants();
      }
    };
    window.addEventListener('focus', onFocus);
    return () => {
      clearInterval(interval);
      window.removeEventListener('focus', onFocus);
    };
  }, []);

  return (
    <div className="flex flex-col h-full w-full overflow-hidden relative" style={{ paddingTop: '3px' }}>
      <div className="hud-backdrop" aria-hidden="true" />
      <SystemPulse apiReachable={apiReachable} />
      {developerMode && <ApprovalBell />}

      {lockedMessage && (
        <div
          role="alert"
          className="flex items-center gap-3 px-4 py-2 text-sm shrink-0"
          style={{
            background: 'color-mix(in srgb, var(--color-error) 12%, transparent)',
            borderBottom: '1px solid color-mix(in srgb, var(--color-error) 25%, transparent)',
            color: 'var(--color-text)',
          }}
        >
          <span>Error: {lockedMessage}</span>
        </div>
      )}

      {apiReachable === false && <ServerDownBanner onBack={() => setApiReachable(true)} />}

      <div className="flex flex-1 min-h-0 relative z-10">
        <Sidebar />
        {sidebarOpen && (
          <div
            className="fixed inset-0 z-20 bg-black/40 md:hidden"
            onClick={() => useAppStore.getState().setSidebarOpen(false)}
          />
        )}
        <main className="flex-1 flex flex-col min-w-0 h-full relative overflow-hidden" style={{ background: 'transparent' }}>
          <div className="flex-1 flex flex-col min-w-0 min-h-0 relative z-[2]">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
