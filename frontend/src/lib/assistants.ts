/** Client for /v1/assistants, plus what the interface needs to know about one. */
import { apiFetch, isLocalAuthFailure, LOCAL_LOCKED_MESSAGE, reportLocalServerLocked } from './api';
import type {
  AssistantAnswers,
  AssistantDetail,
  AssistantDraft,
  AssistantFeatures,
  AssistantLanguage,
  AssistantSummary,
  AssistantTest,
  AssistantTestResult,
} from '../types';

export const MAX_SOUL_CHARS = 8000;
export const DEFAULT_ASSISTANT_ID = 'jee-tutor';

export const LANGUAGE_LABELS: Record<AssistantLanguage, string> = {
  en: 'English',
  hi: 'Hindi',
  hinglish: 'Hinglish',
};

export type AssistantErrorKind = 'age' | 'busy' | 'network' | 'conflict' | 'forbidden' | 'locked' | 'other';

export class AssistantApiError extends Error {
  constructor(
    public kind: AssistantErrorKind,
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
    this.name = 'AssistantApiError';
  }
}

const kindFor = (status: number, code: string): AssistantErrorKind => {
  if (code === 'age_unconfirmed' || status === 403 && /age|adult/i.test(code)) return 'age';
  if (status === 429 || status === 503) return 'busy';
  if (status === 409) return 'conflict';
  if (status === 403) return 'forbidden';
  return 'other';
};

/** A plain sentence for each kind of failure. */
export function describeAssistantError(err: unknown): { title: string; message: string } {
  if (!(err instanceof AssistantApiError)) {
    return { title: 'Something went wrong', message: 'Please try again.' };
  }
  switch (err.kind) {
    case 'age':
      return {
        title: 'Age confirmation needed',
        message: 'The server did not accept your 18+ confirmation. Confirm it again, then retry.',
      };
    case 'busy':
      return {
        title: 'The service is busy',
        message:
          err.code === 'busy'
            ? 'Jarvis is busy, try again in a minute.'
            : 'Gemini is busy or out of quota right now. Wait a minute and try again.',
      };
    case 'locked':
      return { title: 'The app is locked', message: LOCAL_LOCKED_MESSAGE };
    case 'network':
      return {
        title: 'Cannot reach the app server',
        message: 'Check that OpenJarvis is running, then try again.',
      };
    case 'forbidden':
      return { title: 'Not allowed', message: err.message || 'Built-in assistants cannot be changed.' };
    default:
      return { title: 'Something went wrong', message: err.message || 'Please try again.' };
  }
}

async function call<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await apiFetch(path, {
      method,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new AssistantApiError('network', 0, 'network', 'Cannot reach the app server.');
  }
  if (isLocalAuthFailure(response.status)) {
    reportLocalServerLocked();
    throw new AssistantApiError('locked', 401, 'locked', LOCAL_LOCKED_MESSAGE);
  }
  if (!response.ok) {
    let code = '';
    let message = '';
    try {
      const data = await response.json();
      code = String(data?.detail?.code ?? '');
      message = String(data?.detail?.message ?? '');
    } catch {
      /* no body */
    }
    throw new AssistantApiError(kindFor(response.status, code), response.status, code, message);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

const id = (value: string) => encodeURIComponent(value);

export interface AssistantList {
  active: string;
  items: AssistantSummary[];
}

export const listAssistants = () => call<AssistantList>('/v1/assistants');
export const getAssistant = (value: string) => call<AssistantDetail>(`/v1/assistants/${id(value)}`);

export const draftAssistant = (
  request: string,
  languages: AssistantLanguage[],
  answers?: AssistantAnswers,
) => {
  const given = Object.fromEntries(
    Object.entries(answers ?? {})
      .map(([k, v]) => [k, (v ?? '').trim().slice(0, 300)])
      .filter(([, v]) => v),
  );
  return call<{ draft: AssistantDraft }>('/v1/assistants/draft', 'POST', {
    request,
    languages,
    adultConfirmed: true,
    ...(Object.keys(given).length ? { answers: given } : {}),
  });
};

export interface AssistantInput {
  name: string;
  description: string;
  soul: string;
  languages: AssistantLanguage[];
  features: { web_search: boolean };
  starters: string[];
  tests: AssistantTest[];
}

export const createAssistant = (input: AssistantInput) =>
  call<AssistantDetail>('/v1/assistants', 'POST', input);

export const updateAssistant = (value: string, patch: Partial<AssistantInput>) =>
  call<AssistantDetail>(`/v1/assistants/${id(value)}`, 'PUT', patch);

export const testAssistant = (value: string) =>
  call<{ results: AssistantTestResult[] }>(`/v1/assistants/${id(value)}/test`, 'POST', {
    adultConfirmed: true,
  });

export const reviseAssistant = (value: string, feedback: string) =>
  call<{ soul: string }>(`/v1/assistants/${id(value)}/revise`, 'POST', {
    feedback,
    adultConfirmed: true,
  });

export const activateAssistant = (value: string) =>
  call<{ active: string }>(`/v1/assistants/${id(value)}/activate`, 'POST');

export const undoAssistant = (value: string) =>
  call<AssistantDetail>(`/v1/assistants/${id(value)}/undo`, 'POST');

export const deleteAssistant = (value: string) =>
  call<void>(`/v1/assistants/${id(value)}`, 'DELETE');

/** Each history entry is a replaced version, so any entry can be restored. */
export const canUndoFrom = (detail: { history?: unknown[] } | null | undefined): boolean =>
  (detail?.history?.length ?? 0) > 0;

/** What the chat interface should offer for an assistant. */
export interface Capabilities {
  webPills: boolean;
  expertTeam: boolean;
  studyMaterial: boolean;
}

/** With no assistant known yet, behave like the built-in tutor. */
export function capabilities(assistant: Pick<AssistantSummary, 'features'> | null | undefined): Capabilities {
  if (!assistant) return { webPills: true, expertTeam: true, studyMaterial: true };
  const f = assistant.features;
  return {
    webPills: f.web_search === true,
    expertTeam: f.expert_team === true,
    studyMaterial: f.study_material === true,
  };
}

/** Name to show for the assistant, falling back to the tutor. */
export const assistantName = (assistant: Pick<AssistantSummary, 'name'> | null | undefined): string =>
  assistant?.name?.trim() || 'Jarvis tutor';

export const featureLabels = (features: AssistantFeatures): string[] => [
  ...(features.web_search ? ['Web search'] : []),
  ...(features.study_material ? ['Study material'] : []),
  ...(features.subject_notes ? ['Subject notes'] : []),
  ...(features.expert_team ? ['Expert team'] : []),
];

/** Fixtures for tests. */
export const TUTOR_FIXTURE: AssistantSummary = {
  id: 'jee-tutor',
  name: 'JEE Tutor',
  description: 'Physics, Chemistry and Maths for JEE.',
  builtin: true,
  languages: ['en', 'hinglish'],
  features: { web_search: true, study_material: true, subject_notes: true, expert_team: true },
  version: 1,
};

export const CUSTOM_FIXTURE: AssistantSummary = {
  id: 'cook',
  name: 'Kitchen Helper',
  description: 'Simple recipes.',
  builtin: false,
  languages: ['en'],
  features: { web_search: false, study_material: false, subject_notes: false, expert_team: false },
  version: 2,
};
