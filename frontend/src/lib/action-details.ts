/** What comes with a proposal besides its setting and value. */
const NAMES = ['label', 'path', 'assistant', 'assistantName', 'replaces', 'previous', 'note'] as const;

export type ActionDetails = Partial<Record<(typeof NAMES)[number], string>>;

export function actionDetails(payload: Record<string, unknown>): ActionDetails {
  const details: ActionDetails = {};
  for (const name of NAMES) {
    const value = payload[name];
    if (typeof value === 'string') details[name] = value;
  }
  return details;
}
