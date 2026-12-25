/** Saving the Gemini key and asking Google whether it works. */
import { apiFetch, getCloudKeyStatus, isTauri, saveCloudKey } from './api';

export const GEMINI_KEY = 'GEMINI_API_KEY';
export const GET_KEY_URL = 'https://aistudio.google.com/apikey';
/** Told to the other parts of the app that show whether a key is saved. */
const KEY_STATUS_CHANGED = 'openjarvis-cloud-key-status-changed';

export interface KeyCheck {
  ok: boolean;
  message: string;
}

const UNREACHABLE =
  'Jarvis could not check the key just now. Wait a few seconds, then press Test again.';

export async function checkGeminiKey(): Promise<KeyCheck> {
  try {
    const response = await apiFetch('/v1/tutor/key-check', { method: 'POST' });
    if (!response.ok) return { ok: false, message: UNREACHABLE };
    const reply = await response.json();
    if (reply.ok === true) return { ok: true, message: '' };
    if (reply.code === 'bad_key') {
      return {
        ok: false,
        message: 'Google did not accept this key. Copy it again, in full, and paste it here.',
      };
    }
    if (reply.code === 'network') {
      return { ok: false, message: 'Google could not be reached. Check your internet connection.' };
    }
    return { ok: false, message: String(reply.message || UNREACHABLE) };
  } catch {
    return { ok: false, message: UNREACHABLE };
  }
}

/** Save *key* (or keep the saved one when it is empty), then test it. */
export async function saveAndCheckGeminiKey(key: string): Promise<KeyCheck> {
  const next = key.trim();
  if (next && /\s/.test(next)) {
    return { ok: false, message: 'A key has no spaces in it. Copy it again and paste it here.' };
  }
  if (next) {
    await saveCloudKey(GEMINI_KEY, next);
    window.dispatchEvent(new Event(KEY_STATUS_CHANGED));
  }
  return checkGeminiKey();
}

/** False only when the app can tell that no key is saved. */
export async function hasGeminiKey(): Promise<boolean> {
  if (!isTauri()) return true;
  try {
    return (await getCloudKeyStatus())[GEMINI_KEY] === true;
  } catch {
    return true;
  }
}
