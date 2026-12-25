import { useEffect, useState } from 'react';
import { Lightbulb } from 'lucide-react';
import { useResearch } from '../../lib/research';
import { useAppStore } from '../../lib/store';
import { closeSuggestion, listSuggestions, type Suggestion } from '../../lib/study-material';
import { BUTTON, CARD, MUTED, PLAIN, problemText, SOFT, TEXT } from './styles';

export function SuggestionRow({
  item,
  busy,
  onResearch,
  onClose,
}: {
  item: Suggestion;
  busy: boolean;
  onResearch: () => void;
  onClose: () => void;
}) {
  return (
    <li className="py-3" style={{ borderTop: '1px solid var(--color-border)' }}>
      <div className="line-clamp-2 text-sm" dir="auto" style={TEXT}>
        {item.title}
      </div>
      <div className="mt-0.5 text-xs" style={MUTED}>
        {item.kind === 'answer'
          ? 'You marked the answer as not helpful'
          : `${item.correct} of ${item.answered} right in Practice`}
      </div>
      <div className="mt-2 flex gap-2">
        <button className={BUTTON} style={PLAIN} disabled={busy} onClick={onResearch}>
          {item.kind === 'answer' ? 'Propose a better note' : 'Write a revision note'}
        </button>
        <button className={BUTTON} style={PLAIN} onClick={onClose}>
          Not needed
        </button>
      </div>
    </li>
  );
}

/** Unhelpful answers and weak chapters. Shows nothing when there are none. */
export function Suggestions({ assistant, version }: { assistant: string; version: number }) {
  const [items, setItems] = useState<Suggestion[]>([]);
  const [error, setError] = useState('');
  const { busy, suggest } = useResearch();
  const practice = useAppStore((state) => state.settings.developerMode);

  useEffect(() => {
    let left = false;
    listSuggestions(assistant).then(
      // Practice is not part of the app for now, and nor are ideas from it.
      (found) => !left && setItems(found.filter((i) => practice || i.kind === 'answer')),
      () => undefined, // only ideas: the page works without them
    );
    return () => {
      left = true;
    };
  }, [assistant, version, practice]);

  const close = (id: string) =>
    closeSuggestion(id).then(
      () => setItems((all) => all.filter((item) => item.id !== id)),
      (problem) => setError(problemText(problem)),
    );

  if (items.length === 0) return null;
  return (
    <section className="mt-4 rounded-xl p-5" style={CARD} aria-label="What Jarvis could learn">
      <h2 className="flex items-center gap-2 text-sm font-semibold" style={TEXT}>
        <Lightbulb size={16} aria-hidden /> What Jarvis could learn
      </h2>
      <p className="mt-2 mb-3 text-xs" style={SOFT}>
        Jarvis can research these and propose a note. You read it first, and nothing changes until
        you save it. Google sees the question and the answer; websites are only searched for the
        topic.
      </p>
      <ul>
        {items.map((item) => (
          <SuggestionRow
            key={item.id}
            item={item}
            busy={busy !== ''}
            onResearch={() => void suggest(item.id)}
            onClose={() => void close(item.id)}
          />
        ))}
      </ul>
      {error && (
        <p role="alert" className="mt-2 text-xs" style={{ color: 'var(--color-error)' }}>
          {error}
        </p>
      )}
    </section>
  );
}
