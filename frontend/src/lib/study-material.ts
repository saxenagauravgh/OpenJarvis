/** The documents in Study Material, kept by the server on this computer. */
import { apiFetch } from './api';
import { useAppStore } from './store';

const FILES = '/v1/connectors/upload/files';

export interface StudyDocument {
  id: string;
  title: string;
  /** "pdf", "docx", "paste"... */
  type: string;
  passages: number;
  /** The last page with text; null when page numbers are not known. */
  pages: number | null;
  added: string;
}

export interface StudyText {
  passages: { page: number | null; text: string }[];
  total: number;
}

async function answer<T>(response: Response): Promise<T> {
  if (response.ok) return response.json();
  const body = await response.json().catch(() => ({}));
  throw new Error(
    typeof body.detail === 'string' ? body.detail : 'That did not work. Please try again.',
  );
}

export async function listStudyMaterial(): Promise<StudyDocument[]> {
  const body = await answer<{ files: StudyDocument[] }>(await apiFetch(FILES));
  return body.files;
}

export const readStudyMaterial = async (id: string, start: number): Promise<StudyText> =>
  answer(await apiFetch(`${FILES}/${encodeURIComponent(id)}?start=${start}`));

export const deleteStudyMaterial = async (id: string): Promise<void> =>
  answer(await apiFetch(`${FILES}/${encodeURIComponent(id)}`, { method: 'DELETE' }));

/** Read *file* and put it in the place of a document. Returns any warning. */
export async function replaceStudyMaterial(document: StudyDocument, file: File): Promise<string> {
  const form = new FormData();
  form.append('files', file);
  form.append('replaces', document.id);
  // Scans are only sent to Google to be read for a confirmed adult.
  form.append('adultConfirmed', String(useAppStore.getState().adultConfirmed));
  const response = await apiFetch('/v1/connectors/upload/ingest/files', {
    method: 'POST',
    body: form,
  });
  const body = await answer<{ chunks_added: number; warning?: string }>(response);
  if (!body.chunks_added) {
    throw new Error(body.warning || 'No text could be read, so nothing was replaced.');
  }
  return body.warning ?? '';
}

/** "212 pages, added 25 Dec 2026". */
export function describeDocument({ pages, added }: StudyDocument): string {
  const when = new Date(added);
  const date = Number.isNaN(when.getTime())
    ? ''
    : `added ${when.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}`;
  return [pages && `${pages} page${pages === 1 ? '' : 's'}`, date].filter(Boolean).join(', ');
}
