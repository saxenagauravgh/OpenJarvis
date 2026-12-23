// The desktop app starts its Python server with a random per-launch API key
// and hands it to the webview through the `get_local_api_key` command. The key
// is kept in memory only (see setLocalApiKey in api.ts): it is never written
// to localStorage, so a settings change can never wipe it, and every app start
// fetches a fresh one. In a plain browser (vite dev) this does nothing.
import { LOCAL_LOCKED_MESSAGE, setLocalApiKey } from './api';

const inTauri = () => typeof window !== 'undefined' && !!(window as any).__TAURI_INTERNALS__;

/**
 * Resolves once the key is held in memory (or immediately outside Tauri).
 * Never rejects. Returns an error message when the app could not unlock its
 * server, so the caller can show it; null otherwise.
 */
export async function initLocalApiKey(timeoutMs = 3000): Promise<string | null> {
  if (!inTauri()) return null;
  try {
    const { invoke } = await import('@tauri-apps/api/core');
    let timer: ReturnType<typeof setTimeout> | undefined;
    const key = await Promise.race([
      invoke<string>('get_local_api_key'),
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error('timeout')), timeoutMs);
      }),
    ]).finally(() => clearTimeout(timer));
    if (typeof key === 'string' && key) {
      setLocalApiKey(key);
      return null;
    }
    return LOCAL_LOCKED_MESSAGE;
  } catch {
    return LOCAL_LOCKED_MESSAGE;
  }
}
