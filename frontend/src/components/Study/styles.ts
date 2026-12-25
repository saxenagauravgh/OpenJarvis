export const MUTED = { color: 'var(--color-text-tertiary)' };
export const SOFT = { color: 'var(--color-text-secondary)' };
export const TEXT = { color: 'var(--color-text)' };
export const CARD = {
  background: 'var(--color-surface)',
  border: '1px solid var(--color-border)',
};
export const FIELD = {
  background: 'var(--color-bg)',
  border: '1px solid var(--color-border)',
  color: 'var(--color-text)',
};
export const BUTTON = 'rounded-lg px-2.5 py-1 text-xs cursor-pointer disabled:opacity-50';
export const PLAIN = {
  border: '1px solid var(--color-border)',
  color: 'var(--color-text-secondary)',
  background: 'transparent',
};
export const MAIN = {
  background: 'var(--color-accent-purple)',
  color: 'var(--color-on-accent)',
};

export const problemText = (problem: unknown): string =>
  problem instanceof Error ? problem.message : 'That did not work. Please try again.';
