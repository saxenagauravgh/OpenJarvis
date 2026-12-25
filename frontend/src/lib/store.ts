import { create } from 'zustand';
import { listAssistants, activateAssistant as activateAssistantApi, DEFAULT_ASSISTANT_ID } from './assistants';
import type {
  AssistantSummary,
  Conversation,
  ChatMessage,
  LiveEnergyMetrics,
  LogEntry,
  ModelInfo,
  MessageTelemetry,
  ResearchSearchTrace,
  ResearchSource,
  SavingsData,
  ServerInfo,
  StreamState,
  ToolCallInfo,
  TokenUsage,
} from '../types';
import type { ManagedAgent } from './api';
import { onLocalServerLocked } from './api';
import { currentModel, DEFAULT_MODEL, isCloudModel, isEmbedOnlyModel } from './model-capabilities';
import { loadAdultConfirmation, saveAdultConfirmation } from './age-gate';
import { serializeToolCallArguments } from './tool-call';

export interface CachedConnector {
  connector_id: string;
  display_name: string;
  connected: boolean;
  chunks: number;
  auth_type: string;
}

export interface AgentEvent {
  type: string;
  timestamp: number;
  data: Record<string, unknown>;
}

// ── localStorage persistence ──────────────────────────────────────────

const CONVERSATIONS_KEY = 'openjarvis-conversations';
const SETTINGS_KEY = 'openjarvis-settings';
const SELECTED_MODEL_KEY = 'openjarvis-selected-model';

interface ConversationStore {
  version: 1;
  conversations: Record<string, Conversation>;
  activeId: string | null;
}

function generateId(): string {
  return Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
}

// Holds the chats when the browser storage is full, so that nothing typed is
// lost while the app stays open.
let unsaved: ConversationStore | null = null;

/** Called once when chats can no longer be saved. */
let onStorageFull: (() => void) | null = null;
export const setStorageFullListener = (listener: (() => void) | null): void => {
  onStorageFull = listener;
};

function loadConversations(): ConversationStore {
  if (unsaved) return unsaved;
  try {
    const raw = localStorage.getItem(CONVERSATIONS_KEY);
    if (!raw) return { version: 1, conversations: {}, activeId: null };
    const parsed = JSON.parse(raw);
    if (parsed.version === 1) {
      let repaired = false;
      for (const conversation of Object.values(parsed.conversations ?? {}) as Conversation[]) {
        for (const message of conversation.messages ?? []) {
          for (const toolCall of message.toolCalls ?? []) {
            const argumentsText = serializeToolCallArguments(toolCall.arguments);
            if (argumentsText !== toolCall.arguments) {
              toolCall.arguments = argumentsText;
              repaired = true;
            }
          }
        }
      }
      if (repaired) {
        try {
          localStorage.setItem(CONVERSATIONS_KEY, JSON.stringify(parsed));
        } catch {
          // Keep the repaired conversations usable in memory when storage is
          // read-only or full. A failed best-effort writeback must not make
          // otherwise readable conversation history disappear from the UI.
        }
      }
      return parsed;
    }
    return { version: 1, conversations: {}, activeId: null };
  } catch {
    return { version: 1, conversations: {}, activeId: null };
  }
}

function saveConversations(store: ConversationStore): void {
  try {
    localStorage.setItem(CONVERSATIONS_KEY, JSON.stringify(store));
    unsaved = null;
  } catch {
    const first = unsaved === null;
    unsaved = store;
    if (first) onStorageFull?.();
  }
}

export type ThemeMode = 'light' | 'dark' | 'system' | 'hud';

interface Settings {
  theme: ThemeMode;
  apiUrl: string;
  // Local server API key (OPENJARVIS_API_KEY). Sent as a Bearer token on
  // /v1 + /api requests so a key-protected `jarvis serve` doesn't 401 the
  // frontend (#266). Empty = no auth header (keyless local default).
  apiKey: string;
  fontSize: 'small' | 'default' | 'large';
  /** How fast replies are read aloud; 1 is normal. */
  voiceSpeed: number;
  /** Talk: 'full' says the whole answer at once, 'step' one point then a pause. */
  voiceDetail: 'full' | 'step';
  /** Show developer tools (dashboard, agents, logs, system panel). */
  developerMode: boolean;
  defaultModel: string;
  defaultAgent: string;
  temperature: number;
  maxTokens: number;
  speechEnabled: boolean;
  /** What the Talk button uses: Google's live voice, or the Mac's own. */
  talkVoice: 'live' | 'standard';
  /** Allow the tutor to search the web at all. */
  webSearchEnabled: boolean;
  /** Search for every typed message (the "Web" pill). */
  webAlways: boolean;
  /** Have the expert team answer (the "Expert team" pill). */
  expertTeam: boolean;
  /** The "Deep" pill: search the web and read the top pages. */
  webDeep: boolean;
  voiceOutputEnabled: boolean;
  voiceAutoplay: boolean;
  // IANA time zone for dates in answers; '' = this device's zone.
  timeZone: string;
}

function loadSettings(): Settings {
  const defaults: Settings = {
    theme: 'hud',
    apiUrl: '',
    apiKey: '',
    fontSize: 'default',
    voiceSpeed: 1,
    voiceDetail: 'full',
    developerMode: false,
    defaultModel: '',
    defaultAgent: '',
    temperature: 0.7,
    maxTokens: 4096,
    speechEnabled: false,
    talkVoice: 'live',
    webSearchEnabled: true,
    webAlways: false,
    expertTeam: false,
    webDeep: false,
    voiceOutputEnabled: false,
    voiceAutoplay: false,
    timeZone: '',
  };
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    if (!raw) return defaults;
    const settings: Settings = { ...defaults, ...JSON.parse(raw) };
    return { ...settings, defaultModel: currentModel(settings.defaultModel) };
  } catch {
    return defaults;
  }
}

function saveSettings(settings: Settings): void {
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
}

const titleFrom = (content: string) => {
  // Sent for the student when they attach something without typing.
  const unnamed = /^Please help me with the (?:attached files?|question in this image)\.$/;
  if (unnamed.test(content)) {
    const when = new Date().toLocaleString([], { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
    return `${content.includes('image') ? 'Photo question' : 'File question'}, ${when}`;
  }
  return content.slice(0, 50) + (content.length > 50 ? '...' : '');
};

/** The model the user last chose, or '' if they never chose one. */
function loadSavedModel(): string {
  try {
    return currentModel(localStorage.getItem(SELECTED_MODEL_KEY) || '');
  } catch {
    return '';
  }
}

function saveSelectedModel(model: string): void {
  try {
    localStorage.setItem(SELECTED_MODEL_KEY, model);
  } catch {
    // Storage unavailable: the choice lasts for this session only.
  }
}

// ── Store ─────────────────────────────────────────────────────────────

const INITIAL_STREAM: StreamState = {
  conversationId: null,
  isStreaming: false,
  phase: '',
  elapsedMs: 0,
  activeToolCalls: [],
  content: '',
};

interface AppState {
  // Conversations
  conversations: Conversation[];
  activeId: string | null;
  messages: ChatMessage[];
  streamState: StreamState;

  // Models & server
  models: ModelInfo[];
  modelsLoading: boolean;
  selectedModel: string;
  serverInfo: ServerInfo | null;
  savings: SavingsData | null;

  // Settings
  settings: Settings;

  // Command palette
  commandPaletteOpen: boolean;
  /** The "Connect Jarvis to Gemini" window. */
  keyDialogOpen: boolean;

  /** Text for the message box to pick up, for the learner to finish and send. */
  composerDraft: string;

  // Sidebar
  sidebarOpen: boolean;

  // System panel
  systemPanelOpen: boolean;

  // 18+ confirmation
  adultConfirmed: boolean;

  // Assistants: the server owns the list and which one is active
  assistants: AssistantSummary[];
  activeAssistantId: string;
  setAssistants: (items: AssistantSummary[], active?: string) => void;
  refreshAssistants: () => Promise<void>;
  activateAssistant: (id: string) => Promise<void>;
  /** Set when the app could not unlock its own server; shown as a banner. */
  serverLockedMessage: string | null;
  setServerLockedMessage: (message: string | null) => void;
  /** Conversation id -> message ids after which "Now chatting with X" shows. Not saved or sent. */
  assistantSwitchNotes: Record<string, { afterMessageId: string; name: string }[]>;

  // Actions: conversations
  loadConversations: () => void;
  importOverlayConversation: () => Promise<void>;
  createConversation: (model?: string) => string;
  selectConversation: (id: string) => void;
  deleteConversation: (id: string) => void;
  /** Put chats back; one that still exists is left as it is. Returns how many. */
  restoreConversations: (chats: Conversation[]) => number;
  loadMessages: (conversationId: string | null) => void;
  /** Append a message, or insert it before the message with id `beforeId`. */
  addMessage: (conversationId: string, message: ChatMessage, beforeId?: string) => void;
  updateLastAssistant: (
    conversationId: string,
    content: string,
    toolCalls?: ToolCallInfo[],
    usage?: TokenUsage,
    telemetry?: MessageTelemetry,
    audio?: { url: string },
    researchTraces?: ResearchSearchTrace[],
    researchSources?: ResearchSource[],
  ) => void;
  patchMessage: (
    conversationId: string,
    messageId: string,
    patch: Partial<ChatMessage>,
  ) => void;
  removeMessage: (conversationId: string, messageId: string) => void;
  setStreamState: (state: Partial<StreamState>) => void;
  resetStream: () => void;

  // Deep Research toggle
  deepResearch: boolean;
  setDeepResearch: (on: boolean) => void;

  // Hands-free voice conversation (not persisted)
  conversationMode: boolean;
  setConversationMode: (on: boolean) => void;

  // Actions: models & server
  setModels: (models: ModelInfo[]) => void;
  setModelsLoading: (loading: boolean) => void;
  setSelectedModel: (model: string) => void;
  setServerInfo: (info: ServerInfo | null) => void;
  setSavings: (data: SavingsData | null) => void;
  incrementSavings: (usage: TokenUsage) => void;

  // Live GPU metrics — streamed from /api/research system_metrics events.
  // When non-null, the System panel renders this instead of polled values
  // so Power (W) and Energy (kJ) update in real time during a research run.
  liveEnergy: LiveEnergyMetrics | null;
  setLiveEnergy: (data: LiveEnergyMetrics | null) => void;

  // Actions: settings
  updateSettings: (partial: Partial<Settings>) => void;

  // Actions: UI
  setCommandPaletteOpen: (open: boolean) => void;
  setKeyDialogOpen: (open: boolean) => void;
  setComposerDraft: (text: string) => void;
  toggleSidebar: () => void;
  setSidebarOpen: (open: boolean) => void;
  toggleSystemPanel: () => void;
  setSystemPanelOpen: (open: boolean) => void;

  // Data sources (cached between visits to avoid empty-state flicker)
  cachedConnectors: CachedConnector[] | null;
  setCachedConnectors: (list: CachedConnector[] | null) => void;

  // Agents
  managedAgents: ManagedAgent[];
  managedAgentsLoading: boolean;
  selectedAgentId: string | null;

  // Actions: agents
  setManagedAgents: (agents: ManagedAgent[]) => void;
  setManagedAgentsLoading: (loading: boolean) => void;
  setSelectedAgentId: (id: string | null) => void;

  // Agent events (live stream)
  agentEvents: AgentEvent[];
  addAgentEvent: (event: AgentEvent) => void;
  clearAgentEvents: () => void;

  // Actions: 18+ confirmation
  confirmAdult: () => void;
  revokeAdultConfirmation: () => void;

  // Logs
  logEntries: LogEntry[];
  addLogEntry: (entry: LogEntry) => void;
  clearLogs: () => void;

  // Model loading
  modelLoading: boolean;
  setModelLoading: (loading: boolean) => void;
}

export const useAppStore = create<AppState>((set, get) => {
  /** Apply a change to one stored conversation and refresh the views of it. */
  const editConversation = (
    conversationId: string,
    edit: (conversation: Conversation) => void,
  ) => {
    const store = loadConversations();
    const conv = store.conversations[conversationId];
    if (!conv) return;
    edit(conv);
    conv.updatedAt = Date.now();
    saveConversations(store);
    const conversations = Object.values(store.conversations).sort(
      (a, b) => b.updatedAt - a.updatedAt,
    );
    if (get().activeId === conversationId) {
      set({ messages: [...conv.messages], conversations });
    } else {
      set({ conversations });
    }
  };

  /** Leave a "Now chatting with X" line in the open conversation (memory only). */
  const noteAssistantSwitch = (assistantId: string) => {
    const { activeId, messages, assistants, assistantSwitchNotes } = get();
    const last = messages[messages.length - 1];
    if (!activeId || !last) return;
    const name = assistants.find((a) => a.id === assistantId)?.name || 'Jarvis tutor';
    const notes = assistantSwitchNotes[activeId] ?? [];
    set({
      assistantSwitchNotes: {
        ...assistantSwitchNotes,
        [activeId]: [...notes.filter((n) => n.afterMessageId !== last.id), { afterMessageId: last.id, name }],
      },
    });
  };

  const initial = loadConversations();
  // A search still marked as running was cut short when the app last closed.
  let interrupted = false;
  for (const conversation of Object.values(initial.conversations)) {
    for (const message of conversation.messages ?? []) {
      if (message.searching === undefined) continue;
      delete message.searching;
      interrupted = true;
    }
  }
  if (interrupted) {
    try {
      saveConversations(initial);
    } catch {
      // Storage unavailable: it is cleared in memory only.
    }
  }
  const convList = Object.values(initial.conversations).sort(
    (a, b) => b.updatedAt - a.updatedAt,
  );

  return {
    conversations: convList,
    activeId: initial.activeId,
    messages:
      initial.activeId && initial.conversations[initial.activeId]
        ? initial.conversations[initial.activeId].messages
        : [],
    streamState: INITIAL_STREAM,

    models: [],
    modelsLoading: true,
    selectedModel: loadSavedModel() || loadSettings().defaultModel || DEFAULT_MODEL,
    serverInfo: null,
    savings: null,

    settings: loadSettings(),

    commandPaletteOpen: false,
    keyDialogOpen: false,
    composerDraft: '',
    sidebarOpen: true,
    systemPanelOpen: true,

    adultConfirmed: loadAdultConfirmation(),

    assistants: [],
    activeAssistantId: DEFAULT_ASSISTANT_ID,
    setAssistants: (items, active) =>
      set((state) => ({
        assistants: items,
        activeAssistantId: active ?? state.activeAssistantId,
      })),
    refreshAssistants: async () => {
      try {
        const { items, active } = await listAssistants();
        const changed = get().assistants.length > 0 && active !== get().activeAssistantId;
        set({ assistants: items, activeAssistantId: active });
        if (changed) noteAssistantSwitch(active);
      } catch {
        /* keep what we had; the built-in tutor keeps working */
      }
    },
    activateAssistant: async (id) => {
      const before = get().activeAssistantId;
      const { active } = await activateAssistantApi(id);
      set({ activeAssistantId: active });
      if (active !== before) noteAssistantSwitch(active);
    },
    serverLockedMessage: null,
    setServerLockedMessage: (message) => set({ serverLockedMessage: message }),
    assistantSwitchNotes: {},

    // ── Conversations ───────────────────────────────────────────────

    loadConversations: () => {
      const store = loadConversations();
      set({
        conversations: Object.values(store.conversations).sort(
          (a, b) => b.updatedAt - a.updatedAt,
        ),
        activeId: store.activeId,
      });
    },

    importOverlayConversation: async () => {
      try {
        const { invoke } = await import('@tauri-apps/api/core');
        const raw = await invoke<string>('get_overlay_conversation');
        if (!raw || raw === '[]') return;
        const overlay = JSON.parse(raw);
        if (!overlay.id || !overlay.messages?.length) return;
        const store = loadConversations();
        const existing = store.conversations[overlay.id];
        // Only update if the overlay has newer/more messages
        if (existing && existing.messages.length >= overlay.messages.length) return;
        // Track first use of overlay for this conversation
        if (!existing) {
          import('../lib/analytics').then(({ track }) => {
            track('feature_used', { feature_name: 'overlay' });
          });
        }
        store.conversations[overlay.id] = {
          id: overlay.id,
          title: overlay.title || 'Overlay chat',
          createdAt: overlay.createdAt || Date.now(),
          updatedAt: overlay.updatedAt || Date.now(),
          model: overlay.model || 'default',
          messages: overlay.messages,
        };
        saveConversations(store);
        set({
          conversations: Object.values(store.conversations).sort(
            (a, b) => b.updatedAt - a.updatedAt,
          ),
        });
      } catch {
        // Overlay command unavailable (non-Tauri or no overlay data)
      }
    },

    createConversation: (model?: string) => {
      const store = loadConversations();
      const conv: Conversation = {
        id: generateId(),
        title: 'New chat',
        createdAt: Date.now(),
        updatedAt: Date.now(),
        model: model || get().selectedModel || 'default',
        messages: [],
      };
      store.conversations[conv.id] = conv;
      store.activeId = conv.id;
      saveConversations(store);
      set({
        conversations: Object.values(store.conversations).sort(
          (a, b) => b.updatedAt - a.updatedAt,
        ),
        activeId: conv.id,
        messages: [],
      });
      return conv.id;
    },

    selectConversation: (id: string) => {
      const store = loadConversations();
      store.activeId = id;
      saveConversations(store);
      const conv = store.conversations[id];
      set({
        activeId: id,
        messages: conv ? conv.messages : [],
      });
    },

    deleteConversation: (id: string) => {
      const streamState = get().streamState;
      if (streamState.isStreaming && streamState.conversationId === id) return;

      const store = loadConversations();
      delete store.conversations[id];
      if (store.activeId === id) {
        const remaining = Object.keys(store.conversations);
        store.activeId = remaining.length > 0 ? remaining[0] : null;
      }
      saveConversations(store);
      const convList = Object.values(store.conversations).sort(
        (a, b) => b.updatedAt - a.updatedAt,
      );
      const activeConv = store.activeId
        ? store.conversations[store.activeId]
        : null;
      set({
        conversations: convList,
        activeId: store.activeId,
        messages: activeConv ? activeConv.messages : [],
      });
    },

    restoreConversations: (chats: Conversation[]) => {
      const store = loadConversations();
      const missing = chats.filter((chat) => chat?.id && !store.conversations[chat.id]);
      for (const chat of missing) store.conversations[chat.id] = chat;
      if (missing.length) {
        saveConversations(store);
        get().loadConversations();
      }
      return missing.length;
    },

    loadMessages: (conversationId: string | null) => {
      if (!conversationId) {
        set({ messages: [] });
        return;
      }
      const store = loadConversations();
      const conv = store.conversations[conversationId];
      set({ messages: conv ? conv.messages : [] });
    },

    addMessage: (conversationId: string, message: ChatMessage, beforeId?: string) => {
      const store = loadConversations();
      const conv = store.conversations[conversationId];
      if (!conv) return;
      const at = beforeId ? conv.messages.findIndex((m) => m.id === beforeId) : -1;
      if (at === -1) conv.messages.push(message);
      else conv.messages.splice(at, 0, message);
      conv.updatedAt = Date.now();
      if (message.role === 'user' && conv.title === 'New chat') {
        conv.title = titleFrom(message.content);
      }
      saveConversations(store);
      const conversations = Object.values(store.conversations).sort(
        (a, b) => b.updatedAt - a.updatedAt,
      );
      if (get().activeId === conversationId) {
        set({ messages: [...conv.messages], conversations });
      } else {
        set({ conversations });
      }
    },

    updateLastAssistant: (
      conversationId: string,
      content: string,
      toolCalls?: ToolCallInfo[],
      usage?: TokenUsage,
      telemetry?: MessageTelemetry,
      audio?: { url: string },
      researchTraces?: ResearchSearchTrace[],
      researchSources?: ResearchSource[],
    ) => {
      const store = loadConversations();
      const conv = store.conversations[conversationId];
      if (!conv) return;
      const lastMsg = conv.messages[conv.messages.length - 1];
      if (lastMsg && lastMsg.role === 'assistant') {
        lastMsg.content = content;
        if (toolCalls) lastMsg.toolCalls = toolCalls;
        if (usage) lastMsg.usage = usage;
        if (telemetry) lastMsg.telemetry = telemetry;
        if (audio) lastMsg.audio = audio;
        if (researchTraces) lastMsg.researchTraces = researchTraces;
        if (researchSources) lastMsg.researchSources = researchSources;
        conv.updatedAt = Date.now();
        saveConversations(store);
        if (get().activeId === conversationId) {
          set({ messages: [...conv.messages] });
        }
      }
    },

    patchMessage: (conversationId, messageId, patch) => {
      editConversation(conversationId, (conv) => {
        const message = conv.messages.find((m) => m.id === messageId);
        if (!message) return;
        // A title taken from a message still being heard follows it.
        const retitle =
          message.role === 'user' &&
          patch.content !== undefined &&
          conv.title === titleFrom(message.content);
        Object.assign(message, patch);
        if (retitle) conv.title = titleFrom(message.content);
      });
    },

    removeMessage: (conversationId, messageId) => {
      editConversation(conversationId, (conv) => {
        conv.messages = conv.messages.filter((m) => m.id !== messageId);
      });
    },

    setStreamState: (partial: Partial<StreamState>) => {
      set((s) => ({ streamState: { ...s.streamState, ...partial } }));
    },

    resetStream: () => {
      set({ streamState: INITIAL_STREAM });
    },

    // ── Deep Research ─────────────────────────────────────────────
    deepResearch: false,
    setDeepResearch: (on: boolean) => set({ deepResearch: on }),

    // ── Conversation mode ─────────────────────────────────────────
    conversationMode: false,
    setConversationMode: (on: boolean) => set({ conversationMode: on }),

    // ── Models & server ────────────────────────────────────────────

    setModels: (models: ModelInfo[]) =>
      set((state) => {
        // Ollama returns embed-only models (e.g. nomic-embed-text) in the
        // same list as chat models. Auto-picking models[0] selected the
        // embedder and every chat failed with HTTP 400 "does not support
        // chat". Prefer a real chat model for selection / fallback.
        const chatModels = models.filter((m) => !isEmbedOnlyModel(m.id));
        // Cloud models need not appear in the server's list.
        const usable = (id: string) =>
          !!id &&
          !isEmbedOnlyModel(id) &&
          (isCloudModel(id) || chatModels.some((m) => m.id === id));

        // The user's own choice wins as soon as it is available, including
        // after a stand-in was selected because the list was incomplete.
        const saved = loadSavedModel();
        if (usable(saved)) return { models, selectedModel: saved };
        if (usable(state.selectedModel)) return { models };

        // Prefer a real chat model. If none exist, clear a bad/missing
        // selection rather than keeping an embed-only id that 400s on chat.
        const preferred = usable(state.settings.defaultModel)
          ? state.settings.defaultModel
          : chatModels[0]?.id || '';
        return { models, selectedModel: preferred };
      }),
    setModelsLoading: (loading: boolean) => set({ modelsLoading: loading }),
    setSelectedModel: (model: string) => {
      if (model) saveSelectedModel(model);
      set({ selectedModel: model });
    },
    setServerInfo: (info: ServerInfo | null) => set({ serverInfo: info }),
    setSavings: (data: SavingsData | null) => set({ savings: data }),
    incrementSavings: (usage: TokenUsage) => {
      const cur = get().savings;
      const prompt = usage.prompt_tokens ?? 0;
      const completion = usage.completion_tokens ?? 0;
      const total = usage.total_tokens ?? prompt + completion;
      set({
        savings: {
          total_calls: (cur?.total_calls ?? 0) + 1,
          total_prompt_tokens: (cur?.total_prompt_tokens ?? 0) + prompt,
          total_completion_tokens: (cur?.total_completion_tokens ?? 0) + completion,
          total_tokens: (cur?.total_tokens ?? 0) + total,
          local_cost: cur?.local_cost ?? 0,
          per_provider: cur?.per_provider ?? [],
          token_counting_version: cur?.token_counting_version,
        },
      });
    },

    liveEnergy: null,
    setLiveEnergy: (data: LiveEnergyMetrics | null) => set({ liveEnergy: data }),

    cachedConnectors: null,
    setCachedConnectors: (list) => set({ cachedConnectors: list }),

    // ── Settings ───────────────────────────────────────────────────

    updateSettings: (partial: Partial<Settings>) => {
      const updated = { ...get().settings, ...partial };
      saveSettings(updated);
      set({ settings: updated });
    },

    // ── UI ──────────────────────────────────────────────────────────

    setCommandPaletteOpen: (open: boolean) => set({ commandPaletteOpen: open }),
    setKeyDialogOpen: (open: boolean) => set({ keyDialogOpen: open }),
    setComposerDraft: (text: string) => set({ composerDraft: text }),
    toggleSidebar: () => set((s) => ({ sidebarOpen: !s.sidebarOpen })),
    setSidebarOpen: (open: boolean) => set({ sidebarOpen: open }),
    toggleSystemPanel: () => set((s) => ({ systemPanelOpen: !s.systemPanelOpen })),
    setSystemPanelOpen: (open: boolean) => set({ systemPanelOpen: open }),

    // ── Agents ─────────────────────────────────────────────────────

    managedAgents: [],
    managedAgentsLoading: false,
    selectedAgentId: null,

    setManagedAgents: (agents) => set({ managedAgents: agents }),
    setManagedAgentsLoading: (loading) => set({ managedAgentsLoading: loading }),
    setSelectedAgentId: (id) => set({ selectedAgentId: id }),

    agentEvents: [],
    addAgentEvent: (event) => set((s) => ({
      agentEvents: [...s.agentEvents.slice(-99), event],
    })),
    clearAgentEvents: () => set({ agentEvents: [] }),

    // ── Logs ────────────────────────────────────────────────────────
    logEntries: [],
    addLogEntry: (entry) => set((s) => ({
      logEntries: [...s.logEntries.slice(-499), entry],
    })),
    clearLogs: () => set({ logEntries: [] }),

    // ── Model loading ───────────────────────────────────────────────
    modelLoading: false,
    setModelLoading: (loading) => set({ modelLoading: loading }),

    // ── 18+ confirmation ────────────────────────────────────────────

    confirmAdult: () => {
      saveAdultConfirmation(true);
      set({ adultConfirmed: true });
    },
    revokeAdultConfirmation: () => {
      saveAdultConfirmation(false);
      set({ adultConfirmed: false });
    },
  };
});

/** The active assistant's summary, or null until the list has loaded. */
export const selectActiveAssistant = (s: {
  assistants: AssistantSummary[];
  activeAssistantId: string;
}): AssistantSummary | null => s.assistants.find((a) => a.id === s.activeAssistantId) ?? null;

// A 401 from the app's own server: show the banner (see api.ts).
onLocalServerLocked((message) => useAppStore.getState().setServerLockedMessage(message));

export { generateId };
