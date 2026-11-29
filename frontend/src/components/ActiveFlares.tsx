/* The flares that are still running right now.

   A symptom log is an interval, so the app knows something the entry list does not
   show: this person is probably still hurting. Surfacing that on the Log screen is
   what turns "how long did it last" into something they can act on — and it is the
   one place the honest wording really matters, because an open flare's end time is
   the app's assumption, not a measurement.

   One row per symptom, merged server-side: three taps about one sore back are one
   flare, and the row says `3 taps` rather than implying three episodes.
*/

import { useCallback, useEffect, useState } from "react";

import { api } from "../api/client";
import type { ActiveSymptom } from "../api/types";
import { durationLabel, untilLabel, type Translate } from "../lib/timeLabels";
import { formatters } from "../lib/time";
import { useI18n } from "../i18n";

/** One flare in words: where it ends, when it started, how long it claims, and how
 *  many taps it came from. The `~` on the length says the end is assumed. */
export function flareCaption(row: ActiveSymptom, t: Translate, tag: string): string {
  const minutes = Math.round((row.ends_at_utc - row.started_at_utc) / 60);
  const parts = [
    untilLabel(row.ends_at_utc, t, tag),
    `${formatters(tag).clock(row.started_at_utc)} →`,
    durationLabel(minutes, t, row.duration_assumed),
  ];
  if (row.logs > 1) parts.push(t("flare.taps", { count: row.logs }));
  return parts.filter(Boolean).join(" · ");
}

export function ActiveFlares({ revision }: { revision: number }) {
  const { t, tag } = useI18n();
  const [rows, setRows] = useState<ActiveSymptom[]>([]);

  const reload = useCallback(() => {
    void api
      .activeSymptoms()
      .then(setRows)
      .catch(() => setRows([]));
  }, []);

  // `revision` changes whenever something is logged, which is also when the set of
  // running flares changes. Nothing polls: a flare that merely expires is not worth
  // a timer, and the next interaction picks it up.
  useEffect(reload, [reload, revision]);

  if (rows.length === 0) return null;

  return (
    <section className="mb-4" aria-label={t("flare.title")}>
      <h2 className="mb-1.5 text-xs font-bold tracking-wide text-muted uppercase">
        {t("flare.title")}
      </h2>
      <ul className="flex flex-col gap-2">
        {rows.map((row) => (
          <li
            key={row.symptom_id}
            className="rounded-2xl border border-symptom/25 bg-symptom-soft px-3 py-2.5"
          >
            <span className="text-sm font-bold text-ink">{row.name}</span>
            <p className="mt-0.5 text-xs font-semibold text-symptom-ink tabular-nums">
              {flareCaption(row, t, tag)}
            </p>
          </li>
        ))}
      </ul>
    </section>
  );
}
