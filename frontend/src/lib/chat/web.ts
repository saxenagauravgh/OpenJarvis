/** Web search, expert team and hints: what is asked for, and what comes back. */
import type {
  StudySource,
  TeamMember,
  TeamProgress,
  TutorChoices,
  WebSource,
} from '../../types';

export type WebSearchMode = 'auto' | 'always' | 'deep' | 'off';

export interface WebSettings {
  /** The "Web search" switch in Settings. Off means nothing is ever searched. */
  webSearchEnabled: boolean;
  /** The "Web" pill: search for every typed message. */
  webAlways: boolean;
  /** The "Expert team" pill. */
  expertTeam: boolean;
  /** The "Deep" pill: search and read the top pages. */
  webDeep?: boolean;
}

/** What the user is asking for with a new message. */
export const tutorChoices = (settings: WebSettings, spoken = false): TutorChoices => ({
  web: !spoken && settings.webSearchEnabled && settings.webAlways,
  team: settings.expertTeam,
  ...(!spoken && settings.webSearchEnabled && settings.webDeep ? { deep: true } : {}),
});

/** The request fields for those choices. The Settings switch always wins. */
export const requestOptions = (
  choices: TutorChoices,
  settings: WebSettings,
  caps: { webPills: boolean; expertTeam: boolean } = { webPills: true, expertTeam: true },
): { webSearch: WebSearchMode; team: boolean; hintOnly?: boolean } => ({
  webSearch: !settings.webSearchEnabled
    ? 'off'
    : caps.webPills && choices.deep
      ? 'deep'
      : caps.webPills && choices.web
        ? 'always'
        : 'auto',
  team: caps.expertTeam && choices.team && !choices.hint,
  ...(choices.hint ? { hintOnly: true } : {}),
});

export const liveWebSearch = (settings: WebSettings): 'auto' | 'off' =>
  settings.webSearchEnabled ? 'auto' : 'off';

/** The address, normalised, if it is a web page; anything else is never linked. */
export function webUrl(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  try {
    const url = new URL(value);
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null;
  } catch {
    return null;
  }
}

/** The usable sources among whatever arrived, each address once. */
export function safeSources(items: unknown): WebSource[] {
  if (!Array.isArray(items)) return [];
  const sources = new Map<string, WebSource>();
  for (const item of items) {
    const url = webUrl(item?.url);
    if (!url || sources.has(url)) continue;
    const title = typeof item.title === 'string' ? item.title.replace(/\s+/g, ' ').trim() : '';
    sources.set(url, { title: title || new URL(url).hostname, url });
  }
  return [...sources.values()];
}

/** The usable documents among whatever arrived, each title once with all its pages. */
export function safeStudySources(items: unknown): StudySource[] {
  if (!Array.isArray(items)) return [];
  const found = new Map<string, Set<number>>();
  for (const item of items) {
    const title = typeof item?.title === 'string' ? item.title.replace(/\s+/g, ' ').trim() : '';
    if (!title) continue;
    const pages = found.get(title) ?? new Set<number>();
    for (const page of Array.isArray(item.pages) ? item.pages : []) {
      if (Number.isInteger(page) && page > 0) pages.add(page);
    }
    found.set(title, pages);
  }
  return [...found].map(([title, pages]) => ({
    title,
    pages: [...pages].sort((a, b) => a - b),
  }));
}

export const mergeStudySources = (known: StudySource[], found: StudySource[]): StudySource[] =>
  safeStudySources([...known, ...found]);

/** "p. 212", "pp. 3-5, 9", or nothing when the pages are not known. */
export function pageLabel(pages: number[]): string {
  const runs: [number, number][] = [];
  for (const page of pages) {
    const last = runs[runs.length - 1];
    if (last && page === last[1] + 1) last[1] = page;
    else runs.push([page, page]);
  }
  const text = runs.map(([from, to]) => (from === to ? `${from}` : `${from}-${to}`)).join(', ');
  return text && `${pages.length > 1 ? 'pp.' : 'p.'} ${text}`;
}

/** Add newly found sources after those already listed, so numbers do not move. */
export const mergeSources = (known: WebSource[], found: WebSource[]): WebSource[] =>
  safeSources([...known, ...found]);

export const addQuery = (queries: string[], query: string): string[] =>
  queries.includes(query) ? queries : [...queries, query];

export const TEAM_MEMBERS: readonly TeamMember[] = [
  'physics',
  'chemistry',
  'maths',
  'solver',
  'checker',
];

/** The team with one member's latest progress, in the order they first appeared. */
export function updateTeam(team: TeamProgress[], update: TeamProgress): TeamProgress[] {
  return team.some((m) => m.member === update.member)
    ? team.map((m) => (m.member === update.member ? update : m))
    : [...team, update];
}
