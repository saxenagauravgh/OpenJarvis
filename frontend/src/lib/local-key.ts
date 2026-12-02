// The desktop app starts its Python server with a random per-launch API key
// and hands it to the webview through the `get_local_api_key` command. We copy
// it into the 'openjarvis-settings' blob (where getApiKey() reads it) before
// the first request. In a plain browser (vite dev) this does nothing.

const SETTINGS_KEY = 'openjarvis-settings';

const inTauri = () => typeof window !== 'undefined' && !!(window as any).__TAURI_INTERNALS__;

export function storeLocalApiKey(key: string): void {
  let settings: Record<string, unknown> = {};
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    const parsed = raw ? JSON.parse(raw) : {};
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) settings = parsed;
  } catch { /* unreadable settings are replaced by just the key */ }
  settings.apiKey = key;
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  } catch { /* storage blocked */ }
}

/** Resolves once the key is stored (or immediately when there is none). Never rejects. */
export async function initLocalApiKey(timeoutMs = 3000): Promise<void> {
  if (!inTauri()) return;
  try {
    const { invoke } = await import('@tauri-apps/api/core');
    const key = await Promise.race([
      invoke<string>('get_local_api_key'),
      new Promise<never>((_, reject) => setTimeout(() => reject(new Error('timeout')), timeoutMs)),
    ]);
    if (typeof key === 'string' && key) storeLocalApiKey(key);
  } catch {
    // Older build or slow start: show the app anyway.
  }
}
