/** Selected when the user has not chosen a model. */
export const DEFAULT_MODEL = 'gemini-3.5-flash-lite';

/** The tutor's models, in words a student can choose from. */
export const TUTOR_MODELS = [
  { id: 'gemini-3.5-flash-lite', name: 'Fast', detail: 'Good for most questions' },
  { id: 'gemini-3.8-flash', name: 'Stronger', detail: 'For hard problems. Uses up your limit sooner' },
  { id: 'qwen2.5:3b', name: 'Offline', detail: 'No internet needed. Much weaker, so check its answers' },
] as const;

/** A short name for *modelId*, or the ID itself for any other model. */
export function modelName(modelId: string): string {
  return TUTOR_MODELS.find((model) => model.id === modelId)?.name ?? modelId;
}

/** Google retired this model and answers with the default one instead. */
export function currentModel(modelId: string): string {
  return modelId === 'gemini-2.5-flash' ? DEFAULT_MODEL : modelId;
}

const EMBEDDING_MODEL_PREFIXES = [
  'all-minilm',
  'bge-',
  'bge_',
  'e5-',
  'e5_',
  'gte-',
  'gte_',
  'jina-embeddings',
  'nomic-bert',
  'sentence-transformers',
];

export function isEmbedOnlyModel(modelId: string): boolean {
  const name = (modelId || '').trim().toLowerCase();
  const leaf = name.slice(name.lastIndexOf('/') + 1).split(':')[0];
  return (
    leaf.includes('embed') ||
    leaf.includes('minilm') ||
    EMBEDDING_MODEL_PREFIXES.some((prefix) => leaf.startsWith(prefix))
  );
}

/**
 * Cloud models are picked in the model picker's Cloud tab and do not appear in
 * the server's model list, so "not in the list" must not mean "missing".
 */
export function isCloudModel(modelId: string): boolean {
  return /^(gemini-|gpt-(?!oss)|o[134]-|claude-|openrouter\/|atlascloud\/|MiniMax-)/.test(
    modelId || '',
  );
}
