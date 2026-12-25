import { useNavigate } from 'react-router';
import { useResearch } from '../../lib/research';
import { useAppStore } from '../../lib/store';
import { suggestionFor } from '../../lib/study-material';
import type { ChatMessage } from '../../types';
import { canRate } from './FeedbackButtons';

/** After a thumbs down: research the topic and propose a note. */
export function ImproveAnswer({ message }: { message: ChatMessage }) {
  const navigate = useNavigate();
  if (message.rating !== 'down' || !canRate(message)) return null;
  return (
    <button
      type="button"
      data-no-print
      className="oj-btn"
      title="Jarvis looks the topic up and proposes a note. You decide whether to keep it."
      onClick={() => {
        const research = useResearch.getState();
        research.open(useAppStore.getState().activeAssistantId);
        void research.suggest(suggestionFor(message.traceId as string));
        navigate('/data-sources');
      }}
    >
      Help Jarvis improve
    </button>
  );
}
