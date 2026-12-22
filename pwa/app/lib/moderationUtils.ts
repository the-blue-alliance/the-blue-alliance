import { Temporal } from 'temporal-polyfill';

import type { AcceptRequest } from '~/api/tba/moderation/types.gen';
import { SuggestionType } from '~/api/tba/moderation/types.gen';

// Queue display order, carried over from the retired Jinja review home. Which
// types exist comes from the API's SuggestionType enum; the order is a
// presentation choice made here, and a test asserts the two stay in sync.
export const SUGGESTION_TYPE_ORDER: readonly SuggestionType[] = [
  SuggestionType.MATCH,
  SuggestionType.EVENT,
  SuggestionType.MEDIA,
  SuggestionType.SOCIAL_MEDIA,
  SuggestionType.EVENT_MEDIA,
  SuggestionType.ROBOT,
  SuggestionType.OFFSEASON_EVENT,
  SuggestionType.API_AUTH_ACCESS,
];

export function suggestionTypeOrderComparator(a: string, b: string): number {
  const indexOf = (type: string) => {
    const index = (SUGGESTION_TYPE_ORDER as readonly string[]).indexOf(type);
    return index === -1 ? SUGGESTION_TYPE_ORDER.length : index;
  };
  return indexOf(a) - indexOf(b);
}

/**
 * Groups suggestions by their target key, preserving the order in which
 * targets first appear. Used to cluster webcast suggestions per event like
 * the web review page.
 */
// Groups items by key, preserving first-seen order of both keys and items
export function groupBy<T>(
  items: T[],
  keyOf: (item: T) => string,
): Map<string, T[]> {
  const groups = new Map<string, T[]>();
  for (const item of items) {
    const key = keyOf(item);
    const group = groups.get(key);
    if (group) {
      group.push(item);
    } else {
      groups.set(key, [item]);
    }
  }
  return groups;
}

export function groupSuggestionsByTargetKey<
  T extends { target_key?: string | null },
>(suggestions: T[]): { targetKey: string; suggestions: T[] }[] {
  const groups = groupBy(suggestions, (s) => s.target_key ?? '');
  return [...groups.entries()].map(([targetKey, grouped]) => ({
    targetKey,
    suggestions: grouped,
  }));
}

/** "Mar 24 – Mar 27" for an event's start/end dates, or undefined. */
export function formatEventDateRange(
  startDate: string | null | undefined,
  endDate: string | null | undefined,
): string | undefined {
  if (!startDate || !endDate) return undefined;
  const format = (date: string) =>
    Temporal.PlainDate.from(date).toLocaleString('default', {
      month: 'short',
      day: 'numeric',
    });
  return `${format(startDate)} – ${format(endDate)}`;
}

export interface EventTiming {
  kind: 'upcoming' | 'ongoing' | 'past';
  /** "Starts in 3 days", "Happening now", "Ended 12 days ago". */
  label: string;
}

/**
 * Where an event sits relative to today, so a reviewer can tell at a glance
 * whether a key request is early, current, or after the fact. Undefined when
 * the event has no dates. `today` is injectable for tests.
 */
export function eventTiming(
  startDate: string | null | undefined,
  endDate: string | null | undefined,
  today: Temporal.PlainDate = Temporal.Now.plainDateISO(),
): EventTiming | undefined {
  if (!startDate || !endDate) return undefined;
  const start = Temporal.PlainDate.from(startDate);
  const end = Temporal.PlainDate.from(endDate);
  if (Temporal.PlainDate.compare(today, start) < 0) {
    const days = today.until(start).days;
    return {
      kind: 'upcoming',
      label: days === 1 ? 'Starts tomorrow' : `Starts in ${days} days`,
    };
  }
  if (Temporal.PlainDate.compare(today, end) > 0) {
    const days = end.until(today).days;
    return {
      kind: 'past',
      label: days === 1 ? 'Ended yesterday' : `Ended ${days} days ago`,
    };
  }
  return { kind: 'ongoing', label: 'Happening now' };
}

/**
 * Sanity-checks a social media suggestion's foreign key for a given media
 * slug. Returns a human-readable warning when the value is not a plain
 * profile identifier — e.g. Facebook personal-profile/group links instead of
 * Page usernames, or YouTube video links instead of channels.
 */
export function socialProfileWarning(
  slug: string | null | undefined,
  foreignKey: string,
): string | undefined {
  if (!foreignKey) return undefined;
  const urlJunk = /https?:|www\.|[?=&%#\s]/i.test(foreignKey);
  switch (slug) {
    case 'facebook-profile': {
      if (/profile\.php/i.test(foreignKey)) {
        return 'This is a personal profile link (profile.php), not a Facebook Page username';
      }
      if (/^(groups|people|pg|pages)\b/i.test(foreignKey)) {
        return 'This is a Facebook group/profile path, not a Page username';
      }
      if (
        urlJunk ||
        /facebook\.com/i.test(foreignKey) ||
        foreignKey.includes('/')
      ) {
        return 'Not a plain Facebook Page username';
      }
      if (/^\d+$/.test(foreignKey)) {
        return 'Numeric Facebook ID — verify this is a Page, not a personal profile';
      }
      return undefined;
    }
    case 'youtube-channel': {
      if (/watch|youtu\.be|shorts[/]|playlist|v=/i.test(foreignKey)) {
        return 'This links to a YouTube video, not a channel';
      }
      const validChannel =
        /^@[\w.-]+$/.test(foreignKey) ||
        /^channel\/UC[\w-]{22}$/.test(foreignKey) ||
        /^(c|user)\/[\w.-]+$/.test(foreignKey) ||
        /^[\w.-]+$/.test(foreignKey);
      if (urlJunk || !validChannel) {
        return 'Not a YouTube channel handle or ID';
      }
      return undefined;
    }
    case 'instagram-profile':
      return /^[A-Za-z0-9._]+$/.test(foreignKey)
        ? undefined
        : 'Not a plain Instagram username';
    case 'twitter-profile':
      return /^[A-Za-z0-9_]{1,15}$/.test(foreignKey)
        ? undefined
        : 'Not a plain X handle';
    case 'github-profile':
      return /^[A-Za-z0-9-]+$/.test(foreignKey)
        ? undefined
        : 'Not a plain GitHub username';
    default:
      return undefined;
  }
}

/**
 * One-line summary of a review submission for the confirmation toast, e.g.
 * "5 accepted · 3 rejected". Returns undefined when nothing was processed.
 */
export function summarizeReviewOutcomes(result: {
  accepted: string[];
  rejected: string[];
  alreadyReviewed: string[];
}): string | undefined {
  const parts: string[] = [];
  if (result.accepted.length > 0)
    parts.push(`${result.accepted.length} accepted`);
  if (result.rejected.length > 0)
    parts.push(`${result.rejected.length} rejected`);
  if (result.alreadyReviewed.length > 0) {
    parts.push(
      `${result.alreadyReviewed.length} already reviewed by someone else`,
    );
  }
  return parts.length > 0 ? parts.join(' · ') : undefined;
}

/**
 * Reputation line for a suggestion author, e.g. "234 accepted · 12 rejected"
 * or "first-time suggester". Undefined when counts aren't available.
 */
export function formatAuthorReputation(author: {
  accepted_count?: number;
  rejected_count?: number;
  created?: string | null;
}): string | undefined {
  const accepted = author.accepted_count;
  const rejected = author.rejected_count;
  if (accepted === undefined || rejected === undefined) return undefined;
  const counts =
    accepted === 0 && rejected === 0
      ? 'first-time suggester'
      : `${accepted} accepted · ${rejected} rejected`;
  return author.created
    ? `${counts} · account since ${author.created.slice(0, 10)}`
    : counts;
}

/**
 * Earlier years in which the requester held a write key for the same event
 * (same event code), e.g. [2024, 2025] for a 2026pahor request. A strong
 * trust signal: they ran this event's data before.
 */
export function pastYearsWithEventKeys(
  writeKeys: { event_keys?: string[] }[],
  eventKey: string,
): number[] {
  const year = Number(eventKey.slice(0, 4));
  const code = eventKey.slice(4);
  const years = new Set<number>();
  for (const key of writeKeys) {
    for (const keyEvent of key.event_keys ?? []) {
      const keyYear = Number(keyEvent.slice(0, 4));
      if (keyEvent.slice(4) === code && keyYear < year) {
        years.add(keyYear);
      }
    }
  }
  return [...years].sort((a, b) => a - b);
}

const MATCH_KEY_COMP_LEVELS = ['qm', 'ef', 'qf', 'sf', 'f'] as const;
type MatchKeyCompLevel = (typeof MATCH_KEY_COMP_LEVELS)[number];

// Built from MATCH_KEY_COMP_LEVELS, so its first capture group is always a
// MatchKeyCompLevel.
const MATCH_KEY_PATTERN = new RegExp(
  `^(${MATCH_KEY_COMP_LEVELS.join('|')})(\\d+)(?:m(\\d+))?$`,
);

/** Normalize for fuzzy title comparison: lowercase, punctuation → spaces. */
function normalizeTitle(value: string): string {
  return ` ${value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ')
    .trim()} `;
}

/** Tokens a video title might use to refer to a match, per comp level. */
function matchTokens(
  compLevel: MatchKeyCompLevel,
  set: number,
  num: number,
): string[] {
  switch (compLevel) {
    case 'qm':
      return [
        `qm${set}`,
        `q${set}`,
        `qual ${set}`,
        `quals ${set}`,
        `qualification ${set}`,
        `qualification match ${set}`,
        `match ${set}`,
      ];
    case 'ef':
      return [
        `ef${set}m${num}`,
        `ef${set} ${num}`,
        `octofinal ${set}`,
        `eighth final ${set}`,
      ];
    case 'qf':
      return [
        `qf${set}m${num}`,
        `qf${set} ${num}`,
        `qf${set}`,
        `quarterfinal ${set}`,
        `quarter final ${set}`,
      ];
    case 'sf':
      // Double-elim (2023+) semifinal keys are also called "Playoff Match N"
      return [
        `sf${set}m${num}`,
        `sf${set} ${num}`,
        `sf${set}`,
        `semifinal ${set}`,
        `semi final ${set}`,
        `playoff ${set}`,
        `playoff match ${set}`,
        `match ${set}`,
      ];
    case 'f':
      return [
        `f${set}m${num}`,
        `f${set} ${num}`,
        `final ${num}`,
        `finals ${num}`,
        `final`,
        `finals`,
      ];
  }
}

/**
 * Whole-word match of a token against a normalized title, allowing optional
 * spaces between letters and digits ("qm10" matches "QM 10" and "Q M 10") but
 * not across words ("sf1 1" matches "SF1-1" but not "SF 11"). Bounded by
 * spaces so "qm1" doesn't match "QM10" and "f1m1" doesn't match "SF1M1".
 */
function titleMentions(title: string, token: string): boolean {
  const words = token
    .split(' ')
    .map((word) => (word.match(/[a-z]+|\d+/g) ?? []).join(' ?'));
  return new RegExp(` ${words.join(' ')} `).test(title);
}

const EVENT_NAME_STOPWORDS = new Set([
  'first',
  'frc',
  'robotics',
  'competition',
  'event',
  'presented',
]);

/**
 * Yellow-flag a suggested match video whose YouTube title doesn't appear to
 * reference the target match or its event. Assistive only — moderators
 * should still watch the video.
 */
export function matchVideoTitleWarning(
  videoTitle: string | null | undefined,
  targetKey: string | null | undefined,
  event?: { name?: string | null; year?: number | null } | null,
): string | undefined {
  if (!videoTitle || !targetKey) return undefined;
  const title = normalizeTitle(videoTitle);
  const [eventKey, matchPart] = targetKey.split('_');
  if (!matchPart) return undefined;
  const parsed = MATCH_KEY_PATTERN.exec(matchPart.toLowerCase());
  if (!parsed) return undefined;
  const [, compLevel, setStr, numStr] = parsed;
  const tokens = matchTokens(
    compLevel as MatchKeyCompLevel,
    Number(setStr),
    Number(numStr ?? '1'),
  );
  const mentionsMatch = tokens.some((token) => titleMentions(title, token));
  if (mentionsMatch) return undefined;

  const eventTokens = new Set<string>();
  if (event?.year) eventTokens.add(String(event.year));
  const eventCode = eventKey.replace(/^\d+/, '');
  if (eventCode.length >= 3) eventTokens.add(eventCode);
  for (const word of normalizeTitle(event?.name ?? '').split(' ')) {
    if (word.length >= 4 && !EVENT_NAME_STOPWORDS.has(word)) {
      eventTokens.add(word);
    }
  }
  const mentionsEvent = [...eventTokens].some((token) =>
    title.includes(` ${token} `),
  );
  if (mentionsEvent) {
    return `Title doesn't mention ${matchPart.toUpperCase()} — verify it shows this match`;
  }
  return "Title doesn't mention this match or event — verify it's the right video";
}

// A single FRC match video runs a few minutes; anything past this without a
// timestamp is almost certainly a full-stream upload
const LONG_VIDEO_THRESHOLD_SECONDS = 20 * 60;

/**
 * Yellow-flag a long suggested video with no timestamp pointing at the
 * match within the stream.
 */
export function matchVideoDurationWarning(
  durationSeconds: number | null | undefined,
  rawVideoId: string,
): string | undefined {
  if (!durationSeconds || durationSeconds <= LONG_VIDEO_THRESHOLD_SECONDS) {
    return undefined;
  }
  const hasTimestamp = /[?&#]t=\d|[?&]start=\d/.test(rawVideoId);
  if (hasTimestamp) return undefined;
  const minutes = Math.round(durationSeconds / 60);
  return `Video is ${minutes} minutes long with no timestamp — looks like a full-stream upload, check that it starts at this match`;
}

/**
 * Whether "add as preferred team image" should default to checked: yes for
 * images when the team has no preferred images yet.
 */
export function defaultSetPreferred(suggestion: {
  candidate_media?: { is_image?: boolean } | null;
  existing_preferred?: unknown[] | null;
}): boolean {
  const isImage = suggestion.candidate_media?.is_image ?? false;
  return isImage && (suggestion.existing_preferred ?? []).length === 0;
}

/**
 * Default expiration for an accepted API write key, mirroring the backend:
 * event end + 7 days while that date is still in the future, never otherwise.
 */
/**
 * Default key lifetime offered when accepting a Trusted API key request.
 * The server counts this from event end or from the grant, whichever is
 * later, so a late-approved key is still usable. Never-expiring keys are a
 * deliberate exception, not the default.
 */
export const DEFAULT_EXPIRATION_DAYS = 7;

// The moderation API answers 403 both for "no review permissions" (the
// normal case for most accounts, which is data, not an error) and for a
// moderator whose sign-in email is unverified (which they need to fix).
export function isNotModeratorResponse(
  status: number | undefined,
  error: unknown,
): boolean {
  if (status !== 403) return false;
  const message =
    typeof error === 'object' && error !== null && 'Error' in error
      ? String((error as { Error: unknown }).Error)
      : '';
  return !message.toLowerCase().includes('verified email');
}

// Prefilled in the API key card's message box. The API sends exactly what the
// client sends, so whatever the moderator sees is what the requester gets.
export const DEFAULT_USER_MESSAGE = 'Thanks for helping make TBA better!';

export function resolveUserMessage(
  overrides: AcceptRequest | undefined,
): string {
  return overrides?.user_message ?? DEFAULT_USER_MESSAGE;
}

export interface RejectDecision {
  key: string;
  /** Emailed to api_auth_access requesters with the verdict. */
  userMessage?: string;
}

// The reject endpoint takes one user_message per request, so rejects that
// carry different messages go out as separate requests.
export function groupRejectsByMessage(
  rejects: RejectDecision[],
): { keys: string[]; userMessage?: string }[] {
  const groups = groupBy(rejects, (r) => r.userMessage?.trim() ?? '');
  return Array.from(groups, ([userMessage, group]) => ({
    keys: group.map((r) => r.key),
    userMessage: userMessage || undefined,
  }));
}
