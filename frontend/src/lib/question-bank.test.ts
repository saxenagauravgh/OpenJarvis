import { expect, it, vi } from 'vitest';

vi.mock('./api', () => ({ apiFetch: vi.fn() }));
import { readKey } from './question-bank';

it.each([
  ['1 b, 2 c, 3 a', { 1: 'B', 2: 'C', 3: 'A' }],
  ['1. (b)  2. (c)\n3. (a, d)', { 1: 'B', 2: 'C', 3: 'AD' }],
  ['1-B 2-C 3-D', { 1: 'B', 2: 'C', 3: 'D' }],
  ['21) 12.5\n22) -3\n23) −0.5', { 21: '12.5', 22: '-3', 23: '-0.5' }],
  ['1 (2) 2 (4)', { 1: '2', 2: '4' }],
  ['no key at all', {}],
])('reads the answers in %j', (text, answers) => {
  expect(readKey(text)).toEqual(answers);
});
