// Must stay the first import: fills in crypto.randomUUID before any module uses it.
import './lib/polyfills';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router';
import { ErrorBoundary } from './components/ErrorBoundary';
import App from './App';
import { initApiBase } from './lib/api';
import { initLocalApiKey } from './lib/local-key';
import { useAppStore } from './lib/store';
import { initAnalytics } from './lib/analytics';
import './index.css';

function applyTheme() {
  try {
    const raw = localStorage.getItem('openjarvis-settings');
    const settings = raw ? JSON.parse(raw) : {};
    const theme = settings.theme || 'hud';
    if (theme === 'dark' || theme === 'hud') {
      document.documentElement.classList.add('dark');
      document.documentElement.classList.remove('light');
      if (theme === 'hud') document.documentElement.classList.add('hud');
    } else if (theme === 'light') {
      document.documentElement.classList.add('light');
      document.documentElement.classList.remove('dark');
    }
  } catch { /* use system default */ }
}

applyTheme();

// A file dropped outside a drop zone must not replace the app with the file.
for (const type of ['dragover', 'drop']) {
  window.addEventListener(type, (event) => {
    if ((event as DragEvent).dataTransfer?.types.includes('Files')) event.preventDefault();
  });
}

// Fetch the API base URL from the Tauri backend before rendering.
// This ensures JARVIS_PORT is defined in one place (the Rust backend).
// In non-Tauri environments this is a no-op.
// The local server key must be stored before any request is made.
Promise.all([initLocalApiKey(), initApiBase()]).then(([lockError]) => {
  if (lockError) useAppStore.getState().setServerLockedMessage(lockError);
}).finally(() => {
  // Kick off analytics init in the background — it's never awaited so
  // a slow/failed identity fetch never delays UI render.
  void initAnalytics();

  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <ErrorBoundary>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </ErrorBoundary>
    </StrictMode>,
  );
});
