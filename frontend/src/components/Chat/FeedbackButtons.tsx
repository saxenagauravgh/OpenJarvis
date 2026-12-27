import { ThumbsDown, ThumbsUp } from 'lucide-react';
import { toast } from 'sonner';
import { sendFeedback } from '../../lib/api';
import { useAppStore } from '../../lib/store';
import type { ChatMessage } from '../../types';

type Rating = NonNullable<ChatMessage['rating']>;

/** Whether a message is an answer that can be rated, in Talk also one cut short. */
export function canRate(message: ChatMessage): boolean {
  return (
    message.role === 'assistant' &&
    !!message.traceId &&
    !message.error &&
    (!message.stopped || !!message.live) &&
    !!message.content
  );
}

/**
 * Record a rating. The choice shows at once and is put back if the server
 * refuses it. The server cannot clear a rating, so choosing the same button
 * again does nothing and choosing the other one changes the rating.
 */
export async function chooseRating(
  conversationId: string,
  messageId: string,
  traceId: string,
  next: Rating,
  previous?: Rating,
): Promise<void> {
  if (next === previous) return;
  const { patchMessage } = useAppStore.getState();
  patchMessage(conversationId, messageId, { rating: next });
  try {
    await sendFeedback(traceId, next === 'up' ? 1 : 0);
  } catch {
    patchMessage(conversationId, messageId, { rating: previous });
    toast.error('Could not save your rating. Please try again.');
  }
}

export function FeedbackButtons({ message }: { message: ChatMessage }) {
  if (!canRate(message)) return null;
  const traceId = message.traceId as string;
  const choose = (next: Rating) => {
    const conversationId = useAppStore.getState().activeId;
    if (conversationId) void chooseRating(conversationId, message.id, traceId, next, message.rating);
  };

  const button = (value: Rating, label: string, Icon: typeof ThumbsUp) => {
    const pressed = message.rating === value;
    return (
      <button
        type="button"
        onClick={() => choose(value)}
        aria-pressed={pressed}
        aria-label={label}
        title={label}
        data-no-print
        className="p-1.5 rounded-md transition-colors cursor-pointer"
        style={{ color: pressed ? 'var(--color-accent)' : 'var(--color-text-tertiary)' }}
      >
        <Icon size={14} />
      </button>
    );
  };

  return (
    <span className="flex items-center" role="group" aria-label="Rate this answer" data-no-print>
      {button('up', 'This answer was helpful', ThumbsUp)}
      {button('down', 'This answer was not helpful', ThumbsDown)}
    </span>
  );
}
