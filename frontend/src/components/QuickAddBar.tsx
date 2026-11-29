/* The one-tap strip, and the sheet that decides what sits on it.

   A symptom or exercise logged every day should not need a drawer opened, a
   number picked and a tile found. The strip is one horizontal row above the four
   tiles: every button posts immediately with the defaults that button carries.
   That is the honest trade — the person chose those numbers once, in the editor,
   rather than choosing them again on every tap.

   What it deliberately is not: a replacement for the tiles. The tiles hold the
   long tail and let a number be changed for this one entry; the strip holds the
   handful of things this person taps without looking. An archived preset keeps its
   button, flagged, so un-archiving brings the button back instead of the bar having
   silently eaten it.
*/

import { useCallback, useEffect, useState } from "react";

import { api } from "../api/client";
import type { QuickAddItem } from "../api/types";
import { durationLabel, FALLBACK_EPISODE_MINUTES, type Translate } from "../lib/timeLabels";
import { useQuickLog } from "../lib/useQuickLog";
import { useI18n } from "../i18n";
import { useToast } from "../state/toast";
import { QuickAddEditor } from "./QuickAddEditor";

/** The severity a symptom button falls back to when the editor left it unset. It
 *  is sent with `severity_default: true`, so the row still says nobody answered. */
export const FALLBACK_SEVERITY = 5;

/** Mirrors `schemas.QUICK_ADD_LIMIT`: the server refuses a longer bar, and the
 *  editor says so rather than truncating what was typed. */
export const BAR_LIMIT = 12;

interface LogTarget {
  kind: "exercise" | "symptom" | "context";
  body: Record<string, unknown>;
}

/** What one tap sends.

    A symptom button's severity is *chosen* — it was typed while configuring the
    bar — so it is sent without the default flag. A button with no severity falls
    back to 5 and flags it, because then nobody answered. The length is only sent
    when the button carries one; otherwise the preset's usual duration applies
    server-side and the row records that as assumed. */
export function bodyFor(item: QuickAddItem): LogTarget {
  if (item.event_type === "symptom") {
    const chosen = item.severity != null;
    return {
      kind: "symptom",
      body: {
        symptom_id: item.definition_id,
        severity: item.severity ?? FALLBACK_SEVERITY,
        severity_default: !chosen,
        ...(item.duration_min == null ? {} : { duration_min: item.duration_min }),
      },
    };
  }
  if (item.event_type === "exercise") {
    return { kind: "exercise", body: { exercise_id: item.definition_id } };
  }
  return { kind: "context", body: { context_id: item.definition_id } };
}

export function QuickAddBar({ onLogged }: { onLogged: () => void }) {
  const { t } = useI18n();
  const toast = useToast();
  const { log } = useQuickLog();
  const [items, setItems] = useState<QuickAddItem[] | null>(null);
  const [editing, setEditing] = useState(false);

  const reload = useCallback(() => {
    void api
      .quickAdd()
      .then(setItems)
      .catch(() => setItems([]));
  }, []);

  useEffect(reload, [reload]);

  /** One tap, one entry. The bar itself is not re-read: a tap cannot change which
   *  buttons exist, and a request per tap on a phone on hotel wifi is a slower next
   *  tap for nothing. */
  const tapped = async (item: QuickAddItem) => {
    const target = bodyFor(item);
    if (await log(target.kind, target.body, item.definition_name ?? "")) onLogged();
  };

  if (items === null) return null;

  return (
    <>
      <section className="mb-4" aria-label={t("quickAdd.title")}>
        <div className="mb-1.5 flex items-baseline justify-between">
          <h2 className="text-xs font-bold tracking-wide text-muted uppercase">
            {t("quickAdd.title")}
          </h2>
          <button
            type="button"
            onClick={() => setEditing(true)}
            className="text-xs font-bold text-physio-ink underline decoration-dotted"
          >
            {t("quickAdd.edit")}
          </button>
        </div>

        {items.length === 0 ? (
          <button
            type="button"
            onClick={() => setEditing(true)}
            className="w-full rounded-2xl border border-dashed border-line bg-card px-3 py-3 text-start text-sm font-semibold text-muted"
          >
            {t("quickAdd.empty")}
          </button>
        ) : (
          <div className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1">
            {items.map((item) => (
              <button
                key={item.id}
                type="button"
                disabled={item.definition_archived}
                onClick={() => void tapped(item)}
                className={`flex min-w-[7.5rem] shrink-0 flex-col gap-1 rounded-2xl border px-3 py-2.5 text-start active:shadow-none ${
                  item.definition_archived
                    ? "border-line bg-canvas opacity-60"
                    : "border-line bg-card shadow-sm"
                }`}
              >
                <span className="text-sm leading-tight font-bold text-ink">
                  {item.definition_name ?? t("quickAdd.missingPreset")}
                </span>
                <span className="text-[0.7rem] leading-tight font-semibold text-muted">
                  {item.definition_archived
                    ? t("quickAdd.archived")
                    : buttonCaption(item, t)}
                </span>
              </button>
            ))}
          </div>
        )}
      </section>

      {editing ? (
        <QuickAddEditor
          initial={items}
          onClose={() => setEditing(false)}
          onSaved={(saved) => {
            setItems(saved);
            setEditing(false);
            reload();
            onLogged();
          }}
          onError={(message) =>
            toast.show({ label: message || t("quickAdd.saveFailed"), tone: "danger" })
          }
        />
      ) : null}
    </>
  );
}

/** The small line under a button: what that one tap will record. Printed rather
 *  than assumed, because "one tap" is only honest if it says which numbers the tap
 *  is standing in for. */
function buttonCaption(item: QuickAddItem, t: Translate): string {
  if (item.event_type === "symptom") {
    const severity =
      item.severity == null
        ? t("quickAdd.severityDefault")
        : t("metric.severity", { score: item.severity });
    const length = durationLabel(
      item.duration_min ?? FALLBACK_EPISODE_MINUTES,
      t,
      item.duration_min == null,
    );
    return `${severity} · ${length}`;
  }
  if (item.event_type === "exercise") return t("quickAdd.usesPresetDose");
  return t("quickAdd.contextTap");
}
