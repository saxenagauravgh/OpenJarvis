/** Apply the settings changes the tutor proposes, once the user agrees. */

import { useAppStore } from './store';
import type { AppAction, SettingAction } from '../types';
import type { ActionDetails } from './action-details';

const CHOICES: Record<string, readonly string[]> = {
  theme: ['light', 'dark', 'system', 'hud'],
  font_size: ['small', 'default', 'large'],
  voice_detail: ['full', 'step'],
  model: ['gemini-3.5-flash-lite', 'gemini-3.8-flash', 'qwen2.5:3b'],
};

const LABELS: Record<SettingAction['setting'], string> = {
  theme: 'Theme',
  font_size: 'Text size',
  voice_speed: 'Speaking speed',
  voice_detail: 'Talk answers',
  model: 'AI model',
};

/** The app checks proposals itself and never trusts what arrives. */
export function parseAction(
  setting: string,
  value: string,
  details: ActionDetails = {},
): AppAction | undefined {
  if (setting === 'save_answer') {
    if (value !== 'this' && value !== 'previous') return undefined;
    const { path, label, note } = details;
    if (!path || !label) return undefined;
    return { setting, value, path, label, status: 'proposed', ...(note ? { note } : {}) };
  }
  if (setting === 'study_folder') {
    const { label, assistant = '', assistantName, replaces = '', previous = '' } = details;
    if (!value || !label || !assistantName) return undefined;
    return { setting, value, label, assistant, assistantName, replaces, previous, status: 'proposed' };
  }
  return parseSetting(setting, value);
}

function parseSetting(setting: string, value: string): SettingAction | undefined {
  const speed = Number(value);
  const allowed =
    setting === 'voice_speed'
      ? Number.isFinite(speed) && speed >= 0.7 && speed <= 1.4
      : Object.prototype.hasOwnProperty.call(CHOICES, setting) &&
        CHOICES[setting].includes(value);
  return allowed
    ? { setting: setting as SettingAction['setting'], value, status: 'proposed' }
    : undefined;
}

export const actionLabel = (action: SettingAction) =>
  `${LABELS[action.setting]}: ${action.value}`;

function read(setting: SettingAction['setting']): string {
  const { settings, selectedModel } = useAppStore.getState();
  if (setting === 'theme') return settings.theme;
  if (setting === 'font_size') return settings.fontSize;
  if (setting === 'voice_speed') return String(settings.voiceSpeed);
  if (setting === 'voice_detail') return settings.voiceDetail;
  return selectedModel;
}

function write(setting: SettingAction['setting'], value: string): void {
  const store = useAppStore.getState();
  if (setting === 'theme') {
    store.updateSettings({ theme: value as typeof store.settings.theme });
  } else if (setting === 'font_size') {
    store.updateSettings({ fontSize: value as typeof store.settings.fontSize });
  } else if (setting === 'voice_speed') {
    store.updateSettings({ voiceSpeed: Number(value) });
  } else if (setting === 'voice_detail') {
    store.updateSettings({ voiceDetail: value === 'step' ? 'step' : 'full' });
  } else {
    store.setSelectedModel(value);
  }
}

/** Make the change and report the action as applied, remembering the old value. */
export function applyAction(action: SettingAction): SettingAction {
  if (!parseSetting(action.setting, action.value)) return { ...action, status: 'dismissed' };
  const previous = read(action.setting);
  write(action.setting, action.value);
  return { ...action, status: 'applied', previous };
}

export function undoAction(action: SettingAction): SettingAction {
  if (action.previous !== undefined) write(action.setting, action.previous);
  return { ...action, status: 'proposed', previous: undefined };
}

/** The offers of a message with one more, unless it is there already. */
export function addAction(actions: AppAction[] | undefined, next: AppAction): AppAction[] {
  const known = actions?.some(
    (action) => action.setting === next.setting && action.value === next.value,
  );
  return known ? actions! : [...(actions ?? []), next];
}
