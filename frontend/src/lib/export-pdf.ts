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
  /** Leave out what was said aloud, which comes before the first line. */
  boardOnly?: boolean;
}

/** Take out what comes before the line between speech and the board, if there is one. */
function dropSpoken(answer: HTMLElement): void {
  const line = Array.from(answer.children).find((child) => child.tagName === 'HR');
  if (!line) return;
  while (answer.firstChild && answer.firstChild !== line) answer.firstChild.remove();
  line.remove();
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
    if (answer.question) {
      const question = doc.createElement('p');
      question.className = 'print-question';
      question.textContent = answer.question;
      root.appendChild(question);
    }
    const copy = rendered.cloneNode(true) as HTMLElement;
    copy.querySelectorAll('button').forEach((button) => button.remove());
    if (answer.boardOnly) dropSpoken(copy);
    // The answer often starts with the same title.
    const first = copy.firstElementChild;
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

/** Open the print dialog for the given answers. False when there is nothing to print. */
export async function saveAsPdf(title: string, answers: PrintableAnswer[]): Promise<boolean> {
  const root = buildPrintRoot(document, title, answers);
  if (!root) return false;
  await openPrintDialog(root, title);
  return true;
}

/** Open the print dialog for one part of the page, such as a worksheet. */
export async function printPart(title: string, part: HTMLElement): Promise<void> {
  await openPrintDialog(buildPartRoot(document, part), title);
}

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
