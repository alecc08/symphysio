/* The words around the timestamps: "3 h ago", "skipped", "severity 5/10 (default)".

   Split out of `time.ts` because these need the dictionary, and keeping the
   arithmetic file free of it means the file with the date maths has exactly one
   reason to change. `describeMetric` prints what a row *measured*, and the
   wording matters clinically: a severity left on the drawer's default is not a
   number the person chose, and history says which (see docs/INSIGHTS_PLAN.md).
*/

import type { MessageKey } from "../i18n/en";
import { DAY, HOUR, MINUTE, formatters } from "./time";

export type Translate = (key: MessageKey, params?: Record<string, string | number>) => string;

/** The product's fallback episode length, in minutes. The server owns this number
 *  (`app/episodes.py`) and is the one that writes it; this copy exists only so the
 *  UI can say "usually ~4 h" before it knows what the preset thinks. A preset with
 *  its own `default_duration_min` always wins, and the row records which happened.
 */
export const FALLBACK_EPISODE_MINUTES = 240;

/** "just now", "12 min", "3 h", "22 avr." — the same ladder in either language. */
export function relativeLabel(
  atUtc: number,
  t: Translate,
  tag: string,
  nowUtc: number = Math.floor(Date.now() / 1000),
): string {
  const delta = nowUtc - atUtc;
  if (delta < 90) return t("time.justNow");
  if (delta < HOUR * 6) return t("time.minutesAgo", { count: Math.round(delta / MINUTE) });
  if (delta < DAY) return t("time.hoursAgo", { count: Math.round(delta / HOUR) });
  if (delta < DAY * 7) return t("time.daysAgo", { count: Math.round(delta / DAY) });
  return formatters(tag).monthDay(new Date(atUtc * 1000).toISOString().slice(0, 10));
}

export interface TimeChip {
  label: string;
  offsetSeconds: number | null;
}

/** Retroactive logging strip: Now, -15m, -1h, -3h, Custom. */
export function timeChips(t: Translate): TimeChip[] {
  return [
    { label: t("time.now"), offsetSeconds: 0 },
    { label: t("time.minus15m"), offsetSeconds: -15 * MINUTE },
    { label: t("time.minus1h"), offsetSeconds: -HOUR },
    { label: t("time.minus3h"), offsetSeconds: -3 * HOUR },
    { label: t("time.custom"), offsetSeconds: null },
  ];
}

export interface MetricRow {
  event_type: string;
  sets_done: number | null;
  reps_done: number | null;
  duration_sec: number | null;
  duration_min: number | null;
  primary_metric: number | null;
  severity: number | null;
  intensity: number | null;
  severity_default?: number | null;
  duration_default?: number | null;
}

/** An episode length in words: `50 min`, `4 h`, `1 h 20 min`.
 *
 *  `assumed` puts a `~` in front of it and nothing else: when the length is the
 *  preset's usual duration rather than a number somebody tapped, the copy must not
 *  read as a measurement. The tilde is the same in both languages, so it is not a
 *  translation — it is the difference between an answer and a guess.
 */
export function durationLabel(minutes: number, t: Translate, assumed = false): string {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  const body =
    hours === 0
      ? t("duration.minShort", { count: minutes })
      : rest === 0
        ? t("duration.hourShort", { count: hours })
        : t("duration.hourMinShort", { hours, minutes: rest });
  return assumed ? `~${body}` : body;
}

/** "until 18:00" — where a running flare ends, on this device's clock. */
export function untilLabel(endsAtUtc: number, t: Translate, tag: string): string {
  return t("flare.until", { time: formatters(tag).clock(endsAtUtc) });
}

/** One line describing what a log entry recorded, in the reader's language. */
export function describeMetric(item: MetricRow, t: Translate): string {
  const parts: string[] = [];
  if (item.event_type === "exercise" && item.sets_done === 0) {
    // "Did not do it today" is a record of keeping track, not a dose of zero.
    parts.push(t("metric.skipped"));
  } else if (item.sets_done != null && item.reps_done != null) {
    parts.push(t("metric.setsReps", { sets: item.sets_done, reps: item.reps_done }));
  } else if (item.reps_done != null) {
    parts.push(t("metric.reps", { count: item.reps_done }));
  } else if (item.sets_done != null) {
    parts.push(t("metric.sets", { count: item.sets_done }));
  }
  if (item.duration_sec != null) parts.push(t("metric.seconds", { count: item.duration_sec }));
  if (item.event_type === "symptom" && item.duration_min != null) {
    // A symptom row is an interval, and the wording says whose number it is: the
    // `~` marks a length the app assumed (the preset's usual duration, or the 4 h
    // the pre-episode diary was backfilled with).
    parts.push(
      item.duration_default === 1
        ? t("metric.forAssumed", { length: durationLabel(item.duration_min, t, true) })
        : t("metric.for", { length: durationLabel(item.duration_min, t) }),
    );
  } else if (item.duration_min != null) {
    parts.push(t("metric.minutes", { count: item.duration_min }));
  }
  if (item.event_type === "symptom" && item.severity != null) {
    parts.push(
      item.severity_default === 1
        ? t("metric.severityDefault", { score: item.severity })
        : t("metric.severity", { score: item.severity }),
    );
  }
  if (item.event_type === "exercise" && item.primary_metric != null) {
    parts.push(t("metric.effort", { score: item.primary_metric }));
  }
  if (item.event_type === "context" && item.intensity != null) {
    parts.push(t("metric.intensity", { score: item.intensity }));
  }
  return parts.join(" · ");
}
