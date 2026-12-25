import type { FollowUp } from '../../lib/chat/follow-ups';

export function FollowUps({
  items,
  onChoose,
}: {
  items: FollowUp[];
  onChoose: (item: FollowUp) => void;
}) {
  if (!items.length) return null;
  return (
    <div className="flex flex-wrap gap-2 -mt-3 mb-6" role="group" aria-label="What next">
      {items.map((item) => (
        <button key={item.label} type="button" className="oj-btn" onClick={() => onChoose(item)}>
          {item.label}
        </button>
      ))}
    </div>
  );
}
