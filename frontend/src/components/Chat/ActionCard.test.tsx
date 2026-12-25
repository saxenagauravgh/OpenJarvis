import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it } from 'vitest';
import { useAppStore } from '../../lib/store';
import type { AppAction, ChatMessage, FolderAction, SaveAction } from '../../types';
import { ActionCards } from './ActionCard';

const message = (id: string, content: string, actions?: AppAction[]): ChatMessage => ({
  id,
  role: 'assistant',
  content,
  timestamp: 0,
  actions,
});
// The server view of the store only has its first state, so that is what is changed.
const first = useAppStore.getInitialState();
const before = first.messages;
const show = (...actions: AppAction[]) => {
  const offer = message('b', '# Optics', actions);
  first.messages = [message('a', '# Laws of motion'), offer];
  return renderToStaticMarkup(<ActionCards message={offer} />);
};
const save: SaveAction = {
  setting: 'save_answer',
  value: 'this',
  status: 'proposed',
  path: '/Users/me/Documents/JEE',
  label: 'Documents/JEE',
};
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

describe('ActionCards', () => {
  afterEach(() => {
    first.messages = before;
  });

  it('names the answer and the folder before anything is saved', () => {
    expect(show(save)).toContain('Save “Optics” as a PDF in Documents/JEE');
    expect(show({ ...save, value: 'previous' })).toContain('Save “Laws of motion” as a PDF');
    expect(show({ ...save, note: 'I could not find it.' })).toContain('I could not find it.');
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

  it('shows every offer of a reply, and the one an old chat kept', () => {
    const html = show(save, folder);
    expect(html).toContain('>Save<');
    expect(html).toContain('>Apply<');
    const old = message('c', 'Shall I?');
    old.action = { setting: 'theme', value: 'dark', status: 'proposed' };
    expect(renderToStaticMarkup(<ActionCards message={old} />)).toContain('Theme: dark');
  });
});
