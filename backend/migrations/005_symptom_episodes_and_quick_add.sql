-- Symphysio 005: symptom episodes, and the one-tap bar.
--
-- Two product requirements (2026-11-29), one of them a change of shape:
--
--   A symptom log is no longer a moment. Logging "Heaviness" at 14:00 means
--   "I am hurting now, and this probably applies for the next 4 hours", so a
--   row is an interval and its length is always known.
--
--   And one tap should be enough for the things a person logs every day.
--
-- The reasoning, and the things deliberately not added, are in
-- docs/EPISODES_PLAN.md.

-- 1. How long this symptom usually lasts, when the person does not say. Nullable
--    rather than DEFAULT 240 on purpose: NULL means "no opinion on this preset,
--    use the instance default", which is different from a number somebody chose,
--    and Settings has to be able to tell the two apart. Presets seeded by a
--    tracking profile get real per-symptom values (app/profiles.py).
ALTER TABLE symptom_definitions ADD COLUMN default_duration_min INTEGER;

-- 2. Provenance of the duration, in the same shape as 003's severity_default.
--    The 4 h default is the app's guess; a chip the person tapped is their
--    answer. Averaging the two without saying which is which is the mistake this
--    column exists to prevent, and it matters more now that durations are always
--    written: after this file, every symptom row has a length and some of those
--    lengths are assumed.
ALTER TABLE symptom_logs ADD COLUMN duration_default INTEGER NOT NULL DEFAULT 0;

-- 3. Existing rows become 4-hour episodes.
--
--    This is the one place the repo bends its own rule. INSIGHTS_PLAN §4.1
--    refused to backfill severity, because guessing a number a person never gave
--    invents the measurement the analytics are built on. A duration is a weaker
--    claim than a severity — it describes the shape of an entry, not its
--    intensity — and the product owner asked for it explicitly, so the diary
--    gains whole episodes instead of an "unknown duration" hole in every chart.
--    The rows are stamped duration_default = 1, which is what keeps the backfill
--    honest: no card, toast or export may present these 4 hours as measured, and
--    they can be listed at any time with
--      SELECT COUNT(*) FROM symptom_logs WHERE duration_default = 1;
UPDATE symptom_logs SET duration_min = 240, duration_default = 1
 WHERE duration_min IS NULL;

-- 4. The one-tap bar: an ordered, per-account strip of buttons that log with
--    defaults. One row per button, any kind of preset mixed in one list.
--
--    `severity` and `duration_min` are the button's own numbers, and both count
--    as *chosen*: they were typed while configuring the bar, so a one-tap log
--    writes severity_default = 0 and duration_default = 0. A button that carries
--    no length falls through to the preset's usual duration, and that one stays
--    flagged as the app's guess.
--
--    No foreign key on definition_id: SQLite cannot point one column at three
--    definition tables. The API validates (kind, id, owner) on every write, and
--    definitions are archived rather than deleted, so a button cannot dangle —
--    it is reported as `definition_archived` and kept, so un-archiving a preset
--    brings its button back rather than having silently eaten it.
CREATE TABLE quick_add_items (
    id            TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_type    TEXT NOT NULL CHECK (event_type IN ('exercise', 'symptom', 'context')),
    definition_id TEXT NOT NULL,
    position      INTEGER NOT NULL,
    severity      INTEGER CHECK (severity BETWEEN 1 AND 10),
    duration_min  INTEGER CHECK (duration_min BETWEEN 0 AND 100000)
);
CREATE INDEX idx_quick_add_user ON quick_add_items(user_id, position);
CREATE UNIQUE INDEX uq_quick_add_def ON quick_add_items(user_id, event_type, definition_id);

-- 5. No episode table, no episode_id, no index on (symptom_id, duration_min).
--    Episodes are the merged union of one symptom's intervals, computed at read
--    time from the (user_id, symptom_id, occurred_at_utc DESC) index 001 already
--    has; a stored episode would go stale on every edit and every new log.
