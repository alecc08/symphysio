/* What sits on the one-tap bar, in tap order.

   One sheet, one Save: adding, removing and reordering are all the same call
   because the bar's order *is* the list's index (`PUT /catalog/quick-add` replaces
   the whole thing). A partial API would need three endpoints and still leave the
   ordering ambiguous.

   Each symptom button carries its own severity and length. They are chosen
   numbers — typed here, once — which is why a one-tap log writes them without the
   "this was the default" flag. A button that leaves the length unset keeps the
   preset's usual duration, and that one stays flagged as assumed.
*/

import { useState } from "react";

import { api } from "../api/client";
import type {
  ContextDefinition,
  EventType,
  ExerciseDefinition,
  QuickAddDraft,
  QuickAddItem,
  SymptomDefinition,
} from "../api/types";
import { useI18n } from "../i18n";
import { useCatalog } from "../state/catalog";
import { DurationChips } from "./SeverityScale";
import { Sheet } from "./Sheet";
import { ChevronDownIcon, ChevronUpIcon, CloseIcon, PlusIcon } from "./icons/Ui";
import { BAR_LIMIT } from "./QuickAddBar";

/** A row while it is being edited: the saved fields plus what the sheet needs to
 *  label and validate it. */
interface Draft {
  event_type: EventType;
  definition_id: string;
  severity: number | null;
  duration_min: number | null;
  name: string;
  archived: boolean;
}

function toDraft(item: QuickAddItem): Draft {
  return {
    event_type: item.event_type,
    definition_id: item.definition_id,
    severity: item.severity,
    duration_min: item.duration_min,
    name: item.definition_name ?? item.definition_id,
    archived: item.definition_archived,
  };
}

export function QuickAddEditor({
  initial,
  onClose,
  onSaved,
  onError,
}: {
  initial: QuickAddItem[];
  onClose: () => void;
  onSaved: (items: QuickAddItem[]) => void;
  onError: (message: string) => void;
}) {
  const catalog = useCatalog();
  const { t } = useI18n();
  const [rows, setRows] = useState<Draft[]>(initial.map(toDraft));
  const [picking, setPicking] = useState(false);
  const [busy, setBusy] = useState(false);

  const presetFor = (row: Draft) => {
    if (row.event_type === "symptom")
      return catalog.symptoms.find((item) => item.id === row.definition_id) ?? null;
    if (row.event_type === "exercise")
      return catalog.exercises.find((item) => item.id === row.definition_id) ?? null;
    return catalog.contexts.find((item) => item.id === row.definition_id) ?? null;
  };

  const update = (index: number, patch: Partial<Draft>) =>
    setRows((current) => current.map((row, at) => (at === index ? { ...row, ...patch } : row)));

  const move = (index: number, delta: number) =>
    setRows((current) => {
      const target = index + delta;
      if (target < 0 || target >= current.length) return current;
      const next = [...current];
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });

  const add = (event_type: EventType, definition_id: string, name: string) => {
    setRows((current) =>
      current.length >= BAR_LIMIT || current.some((row) => row.definition_id === definition_id)
        ? current
        : [...current, { event_type, definition_id, severity: null, duration_min: null, name, archived: false }],
    );
    setPicking(false);
  };

  async function save() {
    setBusy(true);
    const payload: QuickAddDraft[] = rows.map((row) => ({
      event_type: row.event_type,
      definition_id: row.definition_id,
      ...(row.event_type === "symptom" && row.severity != null ? { severity: row.severity } : {}),
      ...(row.event_type === "symptom" && row.duration_min != null
        ? { duration_min: row.duration_min }
        : {}),
    }));
    try {
      const saved = await api.saveQuickAdd(payload);
      onSaved(saved.items);
    } catch (error) {
      onError(error instanceof Error ? error.message : "");
    } finally {
      setBusy(false);
    }
  }

  const candidates: { event_type: EventType; id: string; name: string }[] = [
    ...catalog.exercises.map((item) => ({
      event_type: "exercise" as const,
      id: item.id,
      name: item.name,
    })),
    ...catalog.symptoms.map((item) => ({
      event_type: "symptom" as const,
      id: item.id,
      name: item.name,
    })),
    ...catalog.contexts.map((item) => ({
      event_type: "context" as const,
      id: item.id,
      name: item.name,
    })),
  ].filter((item) => !rows.some((row) => row.definition_id === item.id));

  return (
    <Sheet
      title={t("quickAdd.editorTitle")}
      subtitle={t("quickAdd.editorNote")}
      tone="physio"
      onClose={onClose}
    >
      {rows.length === 0 ? (
        <p className="text-sm text-muted">{t("quickAdd.noneYet")}</p>
      ) : (
        <ol className="flex flex-col gap-3">
          {rows.map((row, index) => (
            <li key={row.definition_id} className="rounded-2xl border border-line bg-canvas p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-bold text-ink">{row.name}</span>
                <span className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => move(index, -1)}
                    disabled={index === 0}
                    aria-label={t("quickAdd.moveUp", { name: row.name })}
                    className="rounded-lg border border-line bg-card p-1.5 text-muted disabled:opacity-40"
                  >
                    <ChevronUpIcon className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    onClick={() => move(index, 1)}
                    disabled={index === rows.length - 1}
                    aria-label={t("quickAdd.moveDown", { name: row.name })}
                    className="rounded-lg border border-line bg-card p-1.5 text-muted disabled:opacity-40"
                  >
                    <ChevronDownIcon className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    onClick={() => setRows((current) => current.filter((_, at) => at !== index))}
                    aria-label={t("quickAdd.removeAria", { name: row.name })}
                    className="rounded-lg border border-line bg-card p-1.5 text-trigger"
                  >
                    <CloseIcon className="h-4 w-4" />
                  </button>
                </span>
              </div>

              {row.archived ? (
                <p className="mt-1 text-xs font-semibold text-trigger">{t("quickAdd.archived")}</p>
              ) : null}

              {row.event_type === "symptom" ? (
                <>
                  <div className="mt-2 text-xs font-semibold text-muted">{t("severity.label")}</div>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {Array.from({ length: 10 }, (_, number) => number + 1).map((score) => (
                      <button
                        key={score}
                        type="button"
                        aria-pressed={row.severity === score}
                        onClick={() =>
                          update(index, { severity: row.severity === score ? null : score })
                        }
                        className={`h-9 w-9 rounded-lg border text-sm font-bold tabular-nums ${
                          row.severity === score
                            ? "border-symptom bg-symptom text-white"
                            : "border-line bg-card text-muted"
                        }`}
                      >
                        {score}
                      </button>
                    ))}
                  </div>
                  <p className="mt-1 text-xs leading-snug text-faint">
                    {row.severity == null
                      ? t("quickAdd.severityUnsetNote")
                      : t("quickAdd.severityChosenNote")}
                  </p>
                  <DurationChips
                    value={row.duration_min}
                    presetMin={symptomPresetMin(presetFor(row))}
                    onChange={(minutes) => update(index, { duration_min: minutes })}
                  />
                </>
              ) : (
                <p className="mt-1 text-xs text-muted">{t("quickAdd.usesPresetDose")}</p>
              )}
            </li>
          ))}
        </ol>
      )}

      <button
        type="button"
        onClick={() => setPicking((open) => !open)}
        aria-expanded={picking}
        disabled={rows.length >= BAR_LIMIT}
        className="mt-3 flex w-full items-center justify-center gap-2 rounded-2xl border border-dashed border-line bg-card py-2.5 text-sm font-bold text-muted disabled:opacity-50"
      >
        <PlusIcon className="h-4 w-4" />
        {t("quickAdd.addPreset")}
      </button>

      {picking ? (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {candidates.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => add(item.event_type, item.id, item.name)}
              className="rounded-full border border-line bg-card px-3 py-1.5 text-xs font-semibold"
            >
              {item.name}
            </button>
          ))}
        </div>
      ) : null}

      <p className="mt-3 text-xs leading-snug text-faint">
        {t("quickAdd.limit", { count: BAR_LIMIT })}
        {rows.length >= BAR_LIMIT ? ` ${t("quickAdd.limitReached")}` : ""}
      </p>

      <div className="mt-4 grid grid-cols-2 gap-2.5">
        <button
          type="button"
          onClick={onClose}
          className="rounded-2xl border border-line bg-card px-3 py-3 text-sm font-bold text-muted"
        >
          {t("common.cancel")}
        </button>
        <button
          type="button"
          onClick={() => void save()}
          disabled={busy}
          className="rounded-2xl bg-physio px-3 py-3 text-sm font-bold text-white disabled:opacity-50"
        >
          {t("common.save")}
        </button>
      </div>
    </Sheet>
  );
}

/** The preset's own usual episode length, when the row is a symptom whose preset
 *  has an opinion. Exercise and context presets have none, so the drawer shows the
 *  product fallback instead. */
function symptomPresetMin(
  preset: SymptomDefinition | ExerciseDefinition | ContextDefinition | null,
): number | null {
  if (!preset || !("default_duration_min" in preset)) return null;
  return preset.default_duration_min;
}
