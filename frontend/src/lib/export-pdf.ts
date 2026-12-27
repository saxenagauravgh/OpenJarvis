/**
 * Save answers as PDF through the system print dialog. Printing what is already
 * on screen keeps typeset equations, tables and Hindi text exactly as shown.
 */

import { isTauri } from './api';

const ROOT_ID = 'print-root';

export interface PrintableAnswer {
  /** The question the answer replies to, if any. */
  question?: string;
  /** Id of the answer message in the page. */
  messageId: string;
}

/** Build the printable document from the answers currently rendered. */
export function buildPrintRoot(
  doc: Document,
  title: string,
  answers: PrintableAnswer[],
): HTMLElement | null {
  doc.getElementById(ROOT_ID)?.remove();
  const root = doc.createElement('div');
  root.id = ROOT_ID;

  const heading = doc.createElement('h1');
  heading.textContent = title;
  root.appendChild(heading);

  let added = 0;
  for (const answer of answers) {
    const rendered = doc.querySelector(
      `[data-message-id="${answer.messageId}"] [data-answer-content]`,
    );
    if (!rendered) continue;
    if (answer.question && answer.question.trim() !== title.trim()) {
      const question = doc.createElement('p');
      question.className = 'print-question';
      question.textContent = answer.question;
      root.appendChild(question);
    }
    const copy = rendered.cloneNode(true) as HTMLElement;
    copy.querySelectorAll('button').forEach((button) => button.remove());
    // What was only said is not for paper; the board after it is.
    copy.querySelectorAll('[data-spoken]').forEach((spoken) => spoken.remove());
    // The answer often starts with the same title.
    const board = copy.firstElementChild?.tagName === 'DIV' ? copy.firstElementChild : copy;
    const first = board.firstElementChild;
    if (!added && first && /^H[1-3]$/.test(first.tagName) && first.textContent?.trim() === title) {
      first.remove();
    }
    root.appendChild(copy);
    added += 1;
  }
  if (!added) return null;
  doc.body.appendChild(root);
  return root;
}

// There is one page, so one thing at a time is prepared for paper.
let last: Promise<unknown> = Promise.resolve();

/** Do *work* once what was asked for before it is on paper. */
export function onPaper<T>(work: () => Promise<T>): Promise<T> {
  const done = last.then(work, work);
  last = done.catch(() => {});
  return done;
}

/** Open the print dialog for the given answers. False when there is nothing to print. */
export const saveAsPdf = (title: string, answers: PrintableAnswer[]): Promise<boolean> =>
  onPaper(async () => {
    const root = buildPrintRoot(document, title, answers);
    if (!root) return false;
    await openPrintDialog(root, title);
    return true;
  });

/** Open the print dialog for one part of the page, such as a worksheet. */
export const printPart = (title: string, part: HTMLElement): Promise<void> =>
  onPaper(() => openPrintDialog(buildPartRoot(document, part), title));

/** Prepare one part of the page for paper. */
export function buildPartRoot(doc: Document, part: HTMLElement): HTMLElement {
  doc.getElementById(ROOT_ID)?.remove();
  const root = doc.createElement('div');
  root.id = ROOT_ID;
  const copy = part.cloneNode(true) as HTMLElement;
  copy.hidden = false;
  root.appendChild(copy);
  doc.body.appendChild(root);
  return root;
}

/** Copied diagrams must be decoded before the page is captured. */
export async function imagesReady(root: HTMLElement): Promise<void> {
  await Promise.all(
    Array.from(root.querySelectorAll('img'), (image) => image.decode().catch(() => {})),
  );
}

async function openPrintDialog(root: HTMLElement, title: string): Promise<void> {
  await imagesReady(root);
  // The dialog suggests the page title as the file name.
  const previous = document.title;
  document.title = title.replace(/[\\/:*?"<>|]+/g, ' ').slice(0, 80).trim() || 'OpenJarvis';
  window.addEventListener('afterprint', () => (document.title = previous), { once: true });
  if (isTauri()) {
    const { invoke } = await import('@tauri-apps/api/core');
    await invoke('print_page');
  } else {
    window.print();
  }
}
