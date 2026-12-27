// --- SSE Event Types ---

export interface SSEEvent {
  event?: string;
  data: string;
}

export interface AgentTurnStartEvent {
  agent: string;
  input: string;
}

export interface InferenceStartEvent {
  model: string;
  engine: string;
  turn: number;
}

export interface InferenceEndEvent {
  model: string;
  engine: string;
  turn: number;
}

export interface ToolCallStartEvent {
  tool: string;
  arguments: string;
}

export interface ToolCallEndEvent {
  tool: string;
  success: boolean;
  latency: number;
}

// --- Chat Types ---

export interface ToolCallInfo {
  id: string;
  tool: string;
  arguments: string;
  status: 'running' | 'success' | 'error';
  result?: string;
  latency?: number;
}

export interface TokenUsage {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
}

export interface MessageTelemetry {
  engine?: string;
  model_id?: string;
  tokens_per_sec?: number;
  ttft_ms?: number;
  total_ms?: number;
  complexity_score?: number;
  complexity_tier?: string;
  suggested_max_tokens?: number;
}

export interface TimeRange {
  start?: string;
  end?: string;
}

export interface ResearchSource {
  ref: number;
  title?: string;
  sender?: string;
  date?: string;
  url?: string;
}

export interface ResearchSearchTrace {
  id: string;
  query: string;
  person?: string;
  timeRange?: TimeRange | string;
  status: 'pending' | 'complete';
  numHits?: number;
  topTitles?: string[];
}

export type ResearchEvent =
  | {
      type: 'search_call';
      arguments: {
        query: string;
        person?: string;
        time_range?: TimeRange | string;
      };
    }
  | {
      type: 'search_result';
      num_hits: number;
      top_titles?: string[];
      sources?: ResearchSource[];
    }
  | { type: 'synthesis'; text: string }
  | {
      type: 'system_metrics';
      power_w: number;
      energy_j: number;
      duration_s: number;
    }
  | { type: 'done'; usage?: TokenUsage }
  | { type: 'error'; message: string };

export interface LiveEnergyMetrics {
  power_w: number;
  energy_j: number;
  duration_s: number;
}

/** Why a reply failed. Kept apart from `content` so it is never sent as history. */
export interface MessageError {
  code: string;
  message: string;
  retryable: boolean;
}

/** Something the user should know about a reply, such as a model fallback. */
export interface MessageNotice {
  code: string;
  message: string;
}

export type FinishReason = 'stop' | 'length' | 'blocked';

/** An uploaded file, as returned by POST /v1/tutor/attachments. */
export interface ChatAttachment {
  id: string;
  name: string;
  mime: string;
  size: number;
  kind: 'image' | 'pdf' | 'text';
}

/** A web page a reply drew on. */
export interface WebSource {
  title: string;
  url: string;
}

/** An uploaded document the tutor looked in, with the pages it was given. */
export interface StudySource {
  title: string;
  pages: number[];
}

export type TeamMember = 'physics' | 'chemistry' | 'maths' | 'solver' | 'checker';

/** How one member of the expert team is getting on with a reply. */
export interface TeamProgress {
  member: TeamMember;
  label: string;
  status: 'working' | 'done' | 'failed';
}

/** The Web and Expert team pills as they were when a question was sent. */
export interface TutorChoices {
  web: boolean;
  /** Also open the top search results and read them. */
  deep?: boolean;
  team: boolean;
  /** "Just a hint": the learner wants to solve it alone. */
  hint?: boolean;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: number;
  toolCalls?: ToolCallInfo[];
  researchTraces?: ResearchSearchTrace[];
  researchSources?: ResearchSource[];
  isResearch?: boolean;
  usage?: TokenUsage;
  telemetry?: MessageTelemetry;
  audio?: { url: string };
  /** Files sent with this message, held by the server (data is not stored). */
  files?: ChatAttachment[];
  /** File names of images sent by earlier versions (image data was not stored). */
  attachments?: string[];
  error?: MessageError;
  notices?: MessageNotice[];
  /** On a question, kept so that Retry and Continue ask in the same way. */
  choices?: TutorChoices;
  /** The web search a reply is waiting for; cleared once it moves on. */
  searching?: string;
  /** Everything searched for while replying. */
  webSearches?: string[];
  /** Web pages shown under a reply; never sent back as history. */
  webSources?: WebSource[];
  studySources?: StudySource[];
  /** Progress of the expert team on this reply. */
  team?: TeamProgress[];
  /** A settings change proposed with this reply. */
  /** What Jarvis offers to do; nothing happens until a button is pressed. */
  actions?: AppAction[];
  /** The one offer that chats before December 2026 kept. */
  action?: SettingAction;
  finishReason?: FinishReason;
  /** The server's record of this reply; what a thumbs rating refers to. */
  traceId?: string;
  /** The reader's thumbs rating of this reply; never sent back as history. */
  rating?: 'up' | 'down';
  /** The user stopped generation. */
  stopped?: boolean;
  /** Said or typed in a live voice session; never read aloud again by the app. */
  live?: boolean;
  /** How much of a voice reply was only said; the rest was on the board. */
  spokenChars?: number;
}

export interface SettingAction {
  setting: 'theme' | 'font_size' | 'voice_speed' | 'voice_detail' | 'model';
  value: string;
  status: 'proposed' | 'applied' | 'dismissed';
  /** What the setting was before it was applied, for Undo. */
  previous?: string;
}

/** An answer to save as a file: the one with this offer, or the one before. */
export interface SaveAction {
  setting: 'save_answer';
  value: 'this' | 'previous';
  /** What they asked for. Offers from before Word files say nothing. */
  kind?: 'pdf' | 'word';
  status: 'proposed' | 'applied' | 'dismissed';
  /** The folder it goes to, in full and as a person would name it. */
  path: string;
  label: string;
  /** Why it is not the folder that was asked for, or which others there are. */
  note?: string;
  /** The file, once it was saved. */
  saved?: { name: string; folder: string };
}

/** A folder for the Study Material of an assistant. */
export interface FolderAction {
  setting: 'study_folder';
  /** The full path. */
  value: string;
  label: string;
  /** '' for the tutor. */
  assistant: string;
  assistantName: string;
  status: 'proposed' | 'applied' | 'dismissed';
  /** The folder it uses until now: as a person would name it, and the full path. */
  replaces: string;
  previous: string;
}

export type AppAction = SettingAction | SaveAction | FolderAction;

export interface Conversation {
  id: string;
  title: string;
  createdAt: number;
  updatedAt: number;
  model: string;
  messages: ChatMessage[];
}

export interface ConversationStore {
  version: 1;
  conversations: Record<string, Conversation>;
  activeId: string | null;
}

// --- Stream State ---

export interface StreamState {
  conversationId: string | null;
  isStreaming: boolean;
  phase: string;
  elapsedMs: number;
  activeToolCalls: ToolCallInfo[];
  content: string;
}

// --- API Types ---

export interface ModelInfo {
  id: string;
  object: string;
  created: number;
  owned_by: string;
}

export interface ProviderSavings {
  provider: string;
  label: string;
  input_cost: number;
  output_cost: number;
  total_cost: number;
  energy_wh: number;
  energy_joules: number;
  flops: number;
}

export interface SavingsData {
  total_calls: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  total_tokens: number;
  local_cost: number;
  per_provider: ProviderSavings[];
  token_counting_version?: number;
}

export interface ServerInfo {
  model: string;
  agent: string | null;
  engine: string;
}

// --- Log Types ---

export interface LogEntry {
  timestamp: number;
  level: 'info' | 'warn' | 'error';
  category: 'server' | 'model' | 'chat' | 'tool';
  message: string;
}

// ── Assistants ──────────────────────────────────────────────────────

export type AssistantLanguage = 'en' | 'hi' | 'hinglish';

export interface AssistantFeatures {
  web_search: boolean;
  study_material: boolean;
  subject_notes: boolean;
  expert_team: boolean;
}

export interface AssistantSummary {
  id: string;
  name: string;
  description: string;
  builtin: boolean;
  languages: AssistantLanguage[];
  features: AssistantFeatures;
  version: number;
}

export interface AssistantTest {
  prompt: string;
  must_include: string[];
  must_avoid: string[];
}

export interface AssistantDetail extends AssistantSummary {
  soul: string;
  starters: string[];
  tests: AssistantTest[];
  history: { version: number }[];
}

export interface AssistantDraft {
  name: string;
  description: string;
  soul: string;
  languages: AssistantLanguage[];
  features: { web_search: boolean };
  starters: string[];
  tests: AssistantTest[];
  /** Things from the request that the draft left out, in plain sentences. */
  refused?: string[];
}

export interface AssistantAnswers {
  exam?: string;
  hours_per_day?: string;
  weak_topics?: string;
}

export interface AssistantCheck {
  label: string;
  passed: boolean;
  /** false when the check could not be graded; passed is then not meaningful. */
  graded?: boolean;
  reason?: string;
}

export interface AssistantTestResult {
  prompt: string;
  answer: string;
  checks: AssistantCheck[];
  passed: boolean;
}
