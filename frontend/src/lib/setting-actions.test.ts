import { describe, expect, it } from 'vitest';
import { parseAction } from './setting-actions';

describe('parseAction', () => {
  it('accepts only listed settings and values', () => {
    expect(parseAction('theme', 'light')?.status).toBe('proposed');
    expect(parseAction('voice_speed', '1.2')).toBeDefined();
    expect(parseAction('voice_detail', 'full')?.status).toBe('proposed');
    expect(parseAction('voice_detail', 'step')).toBeDefined();
    expect(parseAction('voice_detail', 'everything')).toBeUndefined();
    expect(parseAction('theme', 'pink')).toBeUndefined();
    expect(parseAction('voice_speed', '9')).toBeUndefined();
    expect(parseAction('apiKey', 'secret')).toBeUndefined();
    expect(parseAction('toString', 'x')).toBeUndefined();
  });

  it('reads an offer to save, with a folder only when it is complete', () => {
    expect(parseAction('save_answer', 'previous')).toEqual({
      setting: 'save_answer',
      value: 'previous',
      status: 'proposed',
    });
    const folder = { path: '/Users/me/JEE', label: 'JEE' };
    expect(parseAction('save_answer', 'this', folder)).toMatchObject(folder);
    expect(parseAction('save_answer', 'this', { path: '/etc' })).not.toHaveProperty('path');
    expect(parseAction('save_answer', 'everything')).toBeUndefined();
  });

  it('reads a folder only when it says which one and for whom', () => {
    const details = { label: 'Downloads/Textbooks', assistantName: 'IIT Coach', assistant: 'iit' };
    expect(parseAction('study_folder', '/Users/me/Downloads/Textbooks', details)).toMatchObject({
      ...details,
      replaces: '',
      status: 'proposed',
    });
    expect(parseAction('study_folder', '/x', { label: 'x' })).toBeUndefined();
    expect(parseAction('study_folder', '', details)).toBeUndefined();
  });
});
