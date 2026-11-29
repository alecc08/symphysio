/* One shared "log it now, offer Undo" path for every tap-to-log surface. */

import { useCallback } from "react";

import { ApiError, api } from "../api/client";
import type { EventType } from "../api/types";
import { useI18n } from "../i18n";
import { useToast } from "../state/toast";
import { formatters, localTzOffsetMin } from "./time";

const toneByType = { exercise: "physio", symptom: "symptom", context: "relief" } as const;

export interface QuickLogger {
  log: (
    event: "exercise" | "symptom" | "context",
    body: Record<string, unknown>,
    label: string,
  ) => Promise<boolean>;
  remove: (type: EventType, id: string, label: string) => Promise<void>;
}

export function useQuickLog(onLogged?: () => void): QuickLogger {
  const toast = useToast();
  const { t, tag } = useI18n();

  const log = useCallback(
    async (event: "exercise" | "symptom" | "context", body: Record<string, unknown>, label: string) => {
      const payload = { ...body, tz_offset_min: localTzOffsetMin() };
      try {
        const created =
          event === "exercise"
            ? await api.logExercise(payload)
            : event === "symptom"
              ? await api.logSymptom(payload)
              : await api.logContext(payload);
        // A symptom tap is an interval, so the toast says what the interval did.
        // `continuing` is the part that matters: a second tap on a running flare is
        // "still hurting", and a toast that says "logged" teaches the person that
        // they have a new symptom when they do not.
        const episode = created.episode;
        const flareClause = episode
          ? episode.continuing
            ? ` · ${t("quick.flareStill", { time: formatters(tag).clock(episode.ends_at_utc) })}`
            : ` · ${t("quick.flareUntil", { time: formatters(tag).clock(episode.ends_at_utc) })}`
          : "";
        toast.show({
          label: `${label}${flareClause}`,
          tone: toneByType[event],
          undo: () => void api.deleteLog(event, created.id).then(() => onLogged?.()),
        });
        onLogged?.();
        return true;
      } catch (error) {
        toast.show({
          label: error instanceof ApiError ? error.message : t("quick.saveFailed"),
          tone: "danger",
        });
        return false;
      }
    },
    [toast, onLogged, t, tag],
  );

  const remove = useCallback(
    async (type: EventType, id: string, label: string) => {
      try {
        await api.deleteLog(type, id);
        toast.show({ label, tone: "danger" });
        onLogged?.();
      } catch {
        toast.show({ label: t("history.deleteFailed"), tone: "danger" });
      }
    },
    [toast, onLogged, t],
  );

  return { log, remove };
}
