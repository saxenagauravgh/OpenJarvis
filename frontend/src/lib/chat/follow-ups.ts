/** What the buttons under the tutor's last reply offer. */
import type { ChatMessage } from '../../types';

export interface FollowUp {
  label: string;
  /** Sent as the learner's next message. */
  send?: string;
  /** Put into the message box for the learner to finish. */
  draft?: string;
  /** Ask for a hint again rather than an answer. */
  hint?: boolean;
}

const CHECK: FollowUp = {
  label: 'Check my working',
  draft: 'Check my working and tell me the first step that is wrong.\n\nMy working:\n',
};

const SIMILAR: FollowUp = {
  label: 'Give me a similar one',
  send: 'Give me a similar question to try. Do not solve it until I answer.',
};

const AFTER_HINT: FollowUp[] = [
  { label: 'Another hint', send: 'Give me one more hint.', hint: true },
  CHECK,
  { label: 'Show the full solution', send: 'Now show me the full solution.' },
];

/** Whether *text* has formulae in it, so that it was about a problem. */
const hasMaths = (text: string) => /\$|\\\(|\\\[|\\ce\{/.test(text);

export function followUps(question: ChatMessage | undefined, reply: ChatMessage): FollowUp[] {
  if (!reply.content || reply.error || reply.stopped || reply.isResearch) return [];
  if (reply.finishReason && reply.finishReason !== 'stop') return [];
  // Someone may be in danger: nothing here should pull them back to homework.
  if (reply.notices?.some((notice) => notice.code === 'support')) return [];
  if (question?.role !== 'user') return [];
  if (question.choices?.hint) return AFTER_HINT;
  return hasMaths(reply.content) || question.files?.length ? [CHECK, SIMILAR] : [];
}
