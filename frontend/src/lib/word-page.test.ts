import { describe, expect, it } from 'vitest';
import { sizeOnPaper } from './word-page';

describe('sizeOnPaper', () => {
  it('leaves a small picture as it is', () => {
    expect(sizeOnPaper(300, 200)).toEqual({ width: 300, height: 200 });
  });
  it('makes a wide one as wide as the paper, in the same shape', () => {
    expect(sizeOnPaper(1200, 800)).toEqual({ width: 600, height: 400 });
  });
  it('enlarges a drawing that names no size', () => {
    expect(sizeOnPaper(200, 150, true)).toEqual({ width: 480, height: 360 });
  });
  it('never makes a picture of no height', () => {
    expect(sizeOnPaper(0, 0)).toEqual({ width: 600, height: 300 });
    expect(sizeOnPaper(600, 0.1).height).toBe(1);
  });
});
