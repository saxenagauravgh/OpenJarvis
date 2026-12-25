/** The documents in Study Material, kept by the server on this computer. */
import { apiFetch } from './api';
import { jsonAnswer } from './json-answer';
import { useAppStore } from './store';

const FILES = '/v1/connectors/upload/files';
const STUDY = '/v1/study';

export const SUBJECTS = [
  { id: 'physics', name: 'Physics' },
  { id: 'chemistry', name: 'Chemistry' },
  { id: 'mathematics', name: 'Maths' },
  { id: '', name: 'Other' },
] as const;

export interface StudyDocument {
  id: string;
  title: string;
  /** "pdf", "docx", "paste"... */
  type: string;
  passages: number;
  /** The last page with text; null when page numbers are not known. */
  pages: number | null;
  added: string;
  /** "physics", "chemistry", "mathematics" or "" */
  subject: string;
  /** Added by hand, read from the folder, or researched on the web. */
  origin: 'upload' | 'folder' | 'note';
  /** Where it is in the folder. */
  path: string;
  /** The id of the web note, and how many versions of it are kept. */
  note: string;
  versions: number;
}

export interface StudyText {
  passages: { page: number | null; text: string }[];
  total: number;
}

/** *assistant* is whose Study Material it is, here and below; '' for the tutor. */
const whose = (assistant: string) => (assistant ? `?assistant=${encodeURIComponent(assistant)}` : '');

const send = async <T>(method: string, path: string, body?: object): Promise<T> =>
  jsonAnswer(
    await apiFetch(path, {
      method,
      ...(body
        ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
        : {}),
    }),
  );

export async function listStudyMaterial(assistant = ''): Promise<StudyDocument[]> {
  const body = await jsonAnswer<{ files: StudyDocument[] }>(
    await apiFetch(FILES + whose(assistant)),
  );
  return body.files;
}

export const setStudySubject = async (id: string, subject: string): Promise<void> =>
  send('PATCH', `${FILES}/${encodeURIComponent(id)}`, { subject });

export const readStudyMaterial = async (id: string, start: number): Promise<StudyText> =>
  jsonAnswer(await apiFetch(`${FILES}/${encodeURIComponent(id)}?start=${start}`));

export const deleteStudyMaterial = async (id: string): Promise<void> =>
  jsonAnswer(await apiFetch(`${FILES}/${encodeURIComponent(id)}`, { method: 'DELETE' }));

/** Read *file* and put it in the place of a document. Returns any warning. */
export async function replaceStudyMaterial(
  document: StudyDocument,
  file: File,
  assistant = '',
): Promise<string> {
  const form = new FormData();
  form.append('files', file);
  form.append('replaces', document.id);
  form.append('assistant', assistant);
  // Scans are only sent to Google to be read for a confirmed adult.
  form.append('adultConfirmed', String(useAppStore.getState().adultConfirmed));
  const response = await apiFetch('/v1/connectors/upload/ingest/files', {
    method: 'POST',
    body: form,
  });
  const body = await jsonAnswer<{ chunks_added: number; warning?: string }>(response);
  if (!body.chunks_added) {
    throw new Error(body.warning || 'No text could be read, so nothing was replaced.');
  }
  return body.warning ?? '';
}

/** "212 pages, added 25 Dec 2026, from your folder". */
export function describeDocument({ pages, added, origin }: StudyDocument): string {
  const when = new Date(added);
  const date = Number.isNaN(when.getTime())
    ? ''
    : `added ${when.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}`;
  const from = { upload: '', folder: 'from your folder', note: 'from the web' }[origin];
  return [pages && `${pages} page${pages === 1 ? '' : 's'}`, date, from].filter(Boolean).join(', ');
}

/** The documents under each subject that has any, in the order of SUBJECTS. */
export const bySubject = (documents: StudyDocument[]) =>
  SUBJECTS.map((subject) => ({
    ...subject,
    documents: documents.filter((document) => document.subject === subject.id),
  })).filter((subject) => subject.documents.length > 0);

// -- the folder that is followed ---------------------------------------------

export interface StudyFolderState {
  /** '' when no folder was chosen. */
  path: string;
  files?: number;
  /** '' until it was looked through for the first time. */
  checked?: string;
  /** It is being looked through just now. */
  checking?: boolean;
  problem?: string;
  /** Files over the limit, which were not read. */
  leftOut?: number;
  limit?: number;
  unread?: { name: string; why: string }[];
}

export const getStudyFolder = async (assistant: string): Promise<StudyFolderState> =>
  jsonAnswer(await apiFetch(`${STUDY}/folder${whose(assistant)}`));

export const chooseStudyFolder = (assistant: string, path: string): Promise<StudyFolderState> =>
  send('POST', `${STUDY}/folder`, { assistant, path });

export const checkStudyFolder = (assistant: string): Promise<StudyFolderState> =>
  send('POST', `${STUDY}/folder/check`, { assistant });

export const stopStudyFolder = (assistant: string): Promise<StudyFolderState> =>
  send('DELETE', `${STUDY}/folder${whose(assistant)}`);

/** "just now", "5 minutes ago", "3 hours ago" or a date. */
export function howLongAgo(when: string, now = Date.now()): string {
  const minutes = Math.floor((now - new Date(when).getTime()) / 60_000);
  if (Number.isNaN(minutes)) return '';
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes} minute${minutes === 1 ? '' : 's'} ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} hour${hours === 1 ? '' : 's'} ago`;
  return `on ${new Date(when).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}`;
}

// -- notes from the web ------------------------------------------------------

export interface WebNote {
  topic: string;
  title: string;
  /** Markdown with references such as [1] to *sources*. */
  text: string;
  sources: { title: string; url: string }[];
}

export interface WebNoteDraft extends WebNote {
  /** Numbers in the text that are on none of the pages. */
  unconfirmed: string[];
}

export interface SavedWebNote extends WebNote {
  id: string;
  versions: number;
  saved: string;
}

/** Research *topic*. Nothing is saved; *note* is the one it would replace. */
export const draftWebNote = (assistant: string, topic: string, note = ''): Promise<WebNoteDraft> =>
  send('POST', `${STUDY}/notes/draft`, {
    assistant,
    topic,
    note,
    adultConfirmed: useAppStore.getState().adultConfirmed,
  });

export const saveWebNote = (
  assistant: string,
  { topic, title, text, sources }: WebNote,
  note = '',
  suggestion = '',
): Promise<SavedWebNote> =>
  send('POST', `${STUDY}/notes`, { assistant, topic, title, text, sources, note, suggestion });

export const readWebNote = async (id: string): Promise<SavedWebNote> =>
  jsonAnswer(await apiFetch(`${STUDY}/notes/${encodeURIComponent(id)}`));

/** Back to the version before; null when that was the first one. */
export const undoWebNote = async (id: string): Promise<SavedWebNote | null> =>
  (await send<{ note: SavedWebNote | null }>('POST', `${STUDY}/notes/${encodeURIComponent(id)}/undo`))
    .note;

// -- what Jarvis could learn -------------------------------------------------

/** An answer that did not help, or a chapter that goes badly in Practice. */
export interface Suggestion {
  id: string;
  kind: 'answer' | 'chapter';
  /** The question, or the name of the chapter. */
  title: string;
  answered?: number;
  correct?: number;
}

/** The suggestion for an answer that was marked as not helpful. */
export const suggestionFor = (traceId: string): string => `answer-${traceId}`;

export async function listSuggestions(assistant: string): Promise<Suggestion[]> {
  const body = await jsonAnswer<{ items: Suggestion[] }>(
    await apiFetch(`${STUDY}/suggestions${whose(assistant)}`),
  );
  return body.items;
}

export interface Proposal {
  draft: WebNoteDraft;
  /** The note it would replace. */
  earlier: SavedWebNote | null;
  /** What was asked, for an unhelpful answer. */
  question: string;
}

export const draftSuggestion = (assistant: string, suggestion: string): Promise<Proposal> =>
  send('POST', `${STUDY}/suggestions/draft`, {
    assistant,
    suggestion,
    adultConfirmed: useAppStore.getState().adultConfirmed,
  });

export const closeSuggestion = (suggestion: string): Promise<void> =>
  send('POST', `${STUDY}/suggestions/close`, { suggestion });
