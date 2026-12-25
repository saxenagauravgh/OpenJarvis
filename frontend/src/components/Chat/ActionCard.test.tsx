import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { AppAction, FolderAction, SaveAction } from '../../types';
import { ActionCard } from './ActionCard';

const show = (action: AppAction) =>
  renderToStaticMarkup(
    <ActionCard message={{ id: 'a', role: 'assistant', content: '', timestamp: 0, action }} />,
  );
const save: SaveAction = { setting: 'save_answer', value: 'this', status: 'proposed' };
const folder: FolderAction = {
  setting: 'study_folder',
  value: '/Users/me/Downloads/Textbooks',
  label: 'Downloads/Textbooks',
  assistant: 'iit',
  assistantName: 'IIT Coach',
  replaces: '',
  previous: '',
  status: 'proposed',
};

describe('ActionCard', () => {
  it('names the folder before anything is saved', () => {
    expect(show(save)).toContain('Save as a PDF in your folder');
    expect(show({ ...save, path: '/x/JEE', label: 'Documents/JEE' })).toContain(
      'Save as a PDF in Documents/JEE',
    );
  });

  it('says where the file is, and cannot save it twice', () => {
    const saved = { name: 'Laws.pdf', folder: 'Documents/Jarvis' };
    const html = show({ ...save, status: 'applied', saved });
    expect(html).toContain('Saved “Laws.pdf” in Documents/Jarvis');
    expect(html).toContain('Show in Finder');
    expect(html).not.toContain('>Save<');
  });

  it('says which folder, for whom, and what it takes the place of', () => {
    expect(show(folder)).toContain('Let IIT Coach read the folder Downloads/Textbooks<');
    expect(show({ ...folder, replaces: 'Documents/JEE' })).toContain('instead of Documents/JEE');
    expect(show({ ...folder, status: 'applied' })).toContain('Undo');
  });
});
