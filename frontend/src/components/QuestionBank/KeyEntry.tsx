import { useState } from 'react';
import { readKey } from '../../lib/question-bank';
import { FIELD } from './ChapterSelect';

const SOFT = { color: 'var(--color-text-secondary)' };

/** Takes a whole answer key, typed or copied. */
export function KeyEntry({
  busy,
  onGive,
}: {
  busy: boolean;
  onGive: (answers: Record<number, string>) => void;
}) {
  const [text, setText] = useState('');
  const answers = readKey(text);
  const count = Object.keys(answers).length;
  return (
    <details className="mb-6 text-sm" style={SOFT}>
      <summary className="cursor-pointer" style={{ color: 'var(--color-text)' }}>
        Enter many answers at once
      </summary>
      <p className="mt-2">Type or paste the key: each number with its answer.</p>
      <textarea
        aria-label="Answer key"
        rows={3}
        value={text}
        placeholder="1 B, 2 C, 3 AD, 4 12.5"
        onChange={(event) => setText(event.target.value)}
        className="mt-2 w-full rounded-lg px-3 py-2"
        style={FIELD}
      />
      {count > 0 && (
        <p className="mt-1 text-xs">
          Read as:{' '}
          {Object.entries(answers)
            .map(([number, answer]) => `${number} ${answer}`)
            .join(' \u00b7 ')}
        </p>
      )}
      <button
        className="oj-btn mt-2"
        disabled={busy || !count}
        onClick={() => {
          onGive(answers);
          setText('');
        }}
      >
        {count ? `Give ${count} answer${count === 1 ? '' : 's'}` : 'Give the answers'}
      </button>
    </details>
  );
}
