/** Saving answers and worksheets as PDF or Word files in the user's own folder. */
import { toast } from 'sonner';
import type { ChatMessage } from '../types';
import { apiFetch, isTauri } from './api';
import {
  buildPartRoot,
  buildPrintRoot,
  imagesReady,
  onPaper,
  type PrintableAnswer,
} from './export-pdf';
import { jsonAnswer } from './json-answer';
import { wordPage } from './word-page';

const FILES = '/v1/saved-files';

/** A PDF looks as on screen; a Word file can be edited. */
export type FileKind = 'pdf' | 'word';

export interface SavedFile {
  name: string;
  /** Where it is, such as "Documents/Jarvis". */
  folder: string;
}

/** Only the Mac app can write a PDF itself; elsewhere there is the print dialog. */
export const canSaveFiles = () => isTauri() && navigator.userAgent.includes('Macintosh');

const post = async <T>(path: string, body?: object): Promise<T> =>
  jsonAnswer(
    await apiFetch(FILES + path, {
      method: 'POST',
      ...(body
        ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
        : {}),
    }),
  );

/** Save there from now on. Returns the folder as a person would name it. */
export const chooseSaveFolder = async (path: string): Promise<string> =>
  (await post<{ folder: string }>('/folder', { path })).folder;

/** Show a file that Jarvis saved, in Finder. */
export const showSavedFile = (file: SavedFile) => post<{ shown: boolean }>('/show', file);

/** Ask for a folder in the usual macOS window. '' when nothing was chosen. */
export async function pickFolder(title: string): Promise<string> {
  const { open } = await import('@tauri-apps/plugin-dialog');
  const chosen = await open({ directory: true, multiple: false, title });
  return typeof chosen === 'string' ? chosen : '';
}

/** *folder* is the full path of the folder for this file only; '' is the usual one. */
const savePage = (
  title: string,
  prepare: () => HTMLElement | null,
  kind: FileKind,
  folder = '',
) =>
  onPaper(async (): Promise<SavedFile> => {
    const root = prepare();
    if (!root) throw new Error('There is nothing to save here.');
    if (kind === 'word') {
      return post<SavedFile>('/word', { title, folder, page: await wordPage(root) });
    }
    await imagesReady(root);
    const { invoke } = await import('@tauri-apps/api/core');
    const pdf = await invoke<ArrayBuffer>('page_pdf').catch((problem) => {
      throw new Error(typeof problem === 'string' ? problem : 'Could not make the PDF.');
    });
    const form = new FormData();
    form.append('title', title);
    form.append('folder', folder);
    form.append('file', new Blob([pdf], { type: 'application/pdf' }), 'page.pdf');
    return jsonAnswer<SavedFile>(await apiFetch(FILES, { method: 'POST', body: form }));
  });

export const saveAnswers = (
  title: string,
  answers: PrintableAnswer[],
  kind: FileKind = 'pdf',
  folder = '',
) => savePage(title, () => buildPrintRoot(document, title, answers), kind, folder);

export const savePart = (title: string, part: HTMLElement, kind: FileKind = 'pdf') =>
  savePage(title, () => buildPartRoot(document, part), kind);

/** The first heading of an answer, or what was asked, as the name of its file. */
export function titleFor(messages: ChatMessage[], messageId: string): string {
  const index = messages.findIndex((message) => message.id === messageId);
  const heading = /^#{1,3}\s+(.+?)\s*#*$/m.exec(messages[index]?.content ?? '')?.[1];
  const asked = messages[index - 1];
  const title = heading ?? (asked?.role === 'user' ? asked.content : '');
  // Formulas and Markdown signs do not belong in a file name.
  return title.replace(/[*_`$\\#]+/g, '').replace(/\s+/g, ' ').trim().slice(0, 80) || 'Notes from Jarvis';
}

/** "You are welcome." is not what "save it" is about; "$v = u + at$" is. */
const isRemark = (text: string) => text.trim().length < 80 && !/[$=#|*\d]/.test(text);

/** The lesson of a chat, with what was asked: not the talk about saving it. */
export const answersOf = (messages: ChatMessage[]): PrintableAnswer[] =>
  messages.flatMap((message, index) => {
    const asked = messages[index - 1];
    const offer = message.actions?.some((a) => a.setting === 'save_answer' && a.value !== 'this');
    if (message.role !== 'assistant' || offer) return [];
    return [{ messageId: message.id, question: asked?.role === 'user' ? asked.content : undefined }];
  });

/** Which answer "save this" is about, when it is not the one that offers it. */
export function answerBefore(messages: ChatMessage[], messageId: string): string | undefined {
  const index = messages.findIndex((message) => message.id === messageId);
  const answers = messages
    .slice(0, Math.max(index, 0))
    .filter((message) => message.role === 'assistant' && message.content.trim())
    .filter((message) => !message.action && !message.actions?.some((a) => a.value !== 'this'))
    .reverse();
  return (answers.find((answer) => !isRemark(answer.content)) ?? answers[0])?.id;
}

export async function changeSaveFolder(): Promise<void> {
  try {
    const path = await pickFolder('Choose where Jarvis saves your files');
    if (path) toast.success(`New files will be saved in ${await chooseSaveFolder(path)}.`);
  } catch (problem) {
    toast.error(problem instanceof Error ? problem.message : 'That folder cannot be used.');
  }
}

/** Wait for *saving* and say where the file is, or what went wrong. */
export async function announceSaved(saving: Promise<SavedFile>): Promise<void> {
  try {
    const file = await saving;
    toast.success(`Saved in ${file.folder}`, {
      duration: 8000,
      action: {
        label: 'Show in Finder',
        onClick: () => void showSavedFile(file).catch((problem: Error) => toast.error(problem.message)),
      },
      cancel: { label: 'Change folder', onClick: () => void changeSaveFolder() },
    });
  } catch (problem) {
    toast.error(problem instanceof Error ? problem.message : 'The file could not be saved.', {
      duration: 10000,
      action: { label: 'Choose folder', onClick: () => void changeSaveFolder() },
    });
  }
}
