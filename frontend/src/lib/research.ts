/** The web note being researched. Kept here so that it survives leaving the page. */
import { create } from 'zustand';
import {
  draftSuggestion,
  draftWebNote,
  readWebNote,
  saveWebNote,
  type SavedWebNote,
  type WebNoteDraft,
} from './study-material';

interface Research {
  /** Whose Study Material the note is for. */
  assistant: string;
  topic: string;
  /** The saved note that the draft would replace. */
  earlier: SavedWebNote | null;
  draft: WebNoteDraft | null;
  busy: '' | 'searching' | 'saving';
  error: string;
  /** Said after saving. */
  done: string;
  /** What suggested the draft, and the question that was not answered well. */
  suggestion: string;
  question: string;
  setTopic: (topic: string) => void;
  /** Another assistant was chosen; its drafts are its own. */
  open: (assistant: string) => void;
  search: () => Promise<void>;
  /** Research a saved note again. */
  update: (noteId: string) => Promise<void>;
  /** Research something that Jarvis suggested. */
  suggest: (suggestion: string) => Promise<void>;
  save: () => Promise<boolean>;
  discard: () => void;
}

const NOTHING = {
  earlier: null,
  draft: null,
  busy: '',
  error: '',
  done: '',
  suggestion: '',
  question: '',
} as const;
const words = (problem: unknown) =>
  problem instanceof Error ? problem.message : 'That did not work. Please try again.';

// A reply that arrives after its request was given up must not be shown.
let latest = 0;

export const useResearch = create<Research>((set, get) => ({
  assistant: '',
  topic: '',
  ...NOTHING,
  setTopic: (topic) => set({ topic, error: '', done: '', question: '' }),
  open: (assistant) => {
    if (assistant === get().assistant) return;
    latest += 1;
    set({ ...NOTHING, assistant, topic: '' });
  },
  search: async () => {
    const { assistant, topic, busy } = get();
    if (busy || !topic.trim()) return;
    const mine = (latest += 1);
    set({ ...NOTHING, busy: 'searching' });
    try {
      const draft = await draftWebNote(assistant, topic);
      if (mine === latest) set({ draft, busy: '' });
    } catch (problem) {
      if (mine === latest) set({ error: words(problem), busy: '' });
    }
  },
  update: async (noteId) => {
    if (get().busy) return;
    const mine = (latest += 1);
    set({ ...NOTHING, busy: 'searching' });
    try {
      const earlier = await readWebNote(noteId);
      if (mine !== latest) return;
      set({ earlier, topic: earlier.topic });
      const draft = await draftWebNote(get().assistant, earlier.topic, noteId);
      if (mine === latest) set({ draft, busy: '' });
    } catch (problem) {
      if (mine === latest) set({ ...NOTHING, error: words(problem) });
    }
  },
  suggest: async (suggestion) => {
    if (get().busy) return;
    const mine = (latest += 1);
    set({ ...NOTHING, suggestion, topic: '', busy: 'searching' });
    try {
      const found = await draftSuggestion(get().assistant, suggestion);
      if (mine === latest) set({ ...found, topic: found.draft.topic, busy: '' });
    } catch (problem) {
      if (mine === latest) set({ ...NOTHING, error: words(problem) });
    }
  },
  save: async () => {
    const { assistant, draft, earlier, busy, suggestion, question } = get();
    if (busy || !draft) return false;
    const mine = latest;
    set({ busy: 'saving', error: '' });
    try {
      await saveWebNote(assistant, draft, earlier?.id, suggestion);
      if (mine === latest) {
        set({
          ...NOTHING,
          topic: '',
          question,
          done: `Saved "${draft.title}". You can ask about it now.`,
        });
      }
      return true;
    } catch (problem) {
      if (mine === latest) set({ busy: '', error: words(problem) });
      return false;
    }
  },
  discard: () => {
    latest += 1;
    set({ ...NOTHING, topic: get().earlier || get().suggestion ? '' : get().topic });
  },
}));
