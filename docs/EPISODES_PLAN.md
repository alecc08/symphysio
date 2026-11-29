# Symptom episodes, and the one-tap bar

**Status: built on this branch** — the new requirements from the product owner
(2026-11-29). Two changes that look small and are not:

1. **A symptom log is a duration, not a moment.** Logging "Heaviness" means *I am
   hurting now, and this probably applies for the next 4 hours.*
2. **One tap replaces two.** A customizable bar of buttons that log with their
   defaults, sitting above the grid on the Log screen.

Both touch the maths that [INSIGHTS_PLAN.md](INSIGHTS_PLAN.md) spent a whole
phase making honest, so the decisions are written down before the code is read.

---

## 0. What changed in the requirements

| Before | Now |
| --- | --- |
| A symptom log is a point in time; `duration_min` was optional and in practice never filled (0 of 4 prod rows — INSIGHTS_PLAN §1.2 #3) | A symptom log is an **episode**: `occurred_at` + a duration that is always present, **240 min default**, overridable per preset and per log |
| Logging the same symptom twice = two unrelated events | Logging it while the flare is still running means "still hurting": the rows stay separate, the **episode merges** |
| Two taps minimum (tile → preset) | **One tap** for the things you log daily, from a bar you configure |
| A one-tap symptom would have to log the default 5 | A one-tap button carries **the number you set while configuring it** — so it is a chosen number, `severity_default = 0` |

---

## 1. What an episode is

One symptom log is the interval `[occurred_at, occurred_at + duration]`.

**Episode** = the merged union of one symptom's overlapping or touching
intervals. Merged at read time, never stored — the same decision as
INSIGHTS_PLAN §3's "no `episode_id`": a stored episode goes stale on every edit,
and diary-sized data merges in microseconds. The one place that needs it is
`backend/app/episodes.py`, imported by the logging path (so a tap can answer
"until 18:00") and by the analytics (so a day can report burden-hours).

Three consequences that are easy to get wrong:

- **A second tap extends, it does not restart.** Two rows 90 minutes apart with
  4 h each are one 5.5 h episode, not two 4 h flares. Burden-hours and
  episodes/week both read the merged span, so re-tapping cannot inflate either.
- **Onset is what the association maths scores.** A symptom that started *inside*
  `[session + min, session + max]` is a hit. A symptom that was already running
  when the session happened is **not** a hit — it is the reason the exercise may
  have been an adaptation to the flare rather than the cause of it. Episodes make
  that state visible for the first time, so it is counted and printed
  (`already_active_sessions`) rather than silently folded into "hits".
- **Every duration has a provenance flag.** The 4 h default is the app's guess,
  not the person's answer. `symptom_logs.duration_default` says which it was,
  exactly like `severity_default` does for the 5. Any card, toast or export that
  prints an episode length says when the length was assumed.

---

## 2. Schema — `migrations/005_symptom_episodes_and_quick_add.sql`

```sql
-- how long this symptom usually lasts, when the person does not say
ALTER TABLE symptom_definitions ADD COLUMN default_duration_min INTEGER;

-- was the duration on this row chosen, or filled in? (preset default, the
-- one-tap bar, or the backfill below)
ALTER TABLE symptom_logs ADD COLUMN duration_default INTEGER NOT NULL DEFAULT 0;

-- every pre-existing symptom log becomes a 4 h episode (product decision)
UPDATE symptom_logs SET duration_min = 240, duration_default = 1
 WHERE duration_min IS NULL;

CREATE TABLE quick_add_items (
    id            TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_type    TEXT NOT NULL CHECK (event_type IN ('exercise','symptom','context')),
    definition_id TEXT NOT NULL,
    position      INTEGER NOT NULL,
    severity      INTEGER CHECK (severity BETWEEN 1 AND 10),      -- symptoms only
    duration_min  INTEGER CHECK (duration_min BETWEEN 0 AND 100000),
    UNIQUE (user_id, event_type, definition_id)
);
```

Two notes on what is *not* here:

- **No `episode_id`, no materialised episode table.** Same reasoning as §1.
- **No foreign key from `quick_add_items.definition_id`.** SQLite cannot point one
  column at three tables. The API validates the pair (kind + id + owner) on
  every write, definitions are archived rather than deleted so the reference
  cannot dangle, and `GET /catalog/quick-add` reports `definition_archived`
  rather than dropping the row — un-archiving a preset brings its button back.

### The backfill, and the one rule it bends

INSIGHTS_PLAN's habit has been *never backfill a guess* (the `severity_default`
migration wrote 0 and left prod's four rows to be checked by hand). The product
owner asked explicitly for every old symptom log to become a 4 h episode, so the
migration does it — and stamps those rows `duration_default = 1` so nothing
downstream can present an assumed length as a measured one. `DATABASE.md` records
which rows were backfilled and why.

---

## 3. Where a duration comes from

Resolved server-side, in one place (`episodes.resolve_duration`), so a client
that sends nothing cannot create a duration-less row:

| Sent | Stored | `duration_default` |
| --- | --- | --- |
| `duration_min` from a tapped chip, the edit drawer, or a bar button the person configured | that number | `0` — a chosen number |
| `duration_min: null` | the preset's `default_duration_min`, else the instance default **240** | `1` — assumed |
| nothing (a client predating this release) | 240 | `1` — assumed |

`PATCH /logs/symptoms/{id}` with a `duration_min` clears the flag, exactly like a
hand-edited severity does: editing in History is how an assumption becomes a
measurement, and it happens nowhere else.

Per-preset defaults are seeded, not invented: every symptom in the five tracking
profiles now carries a duration that fits the symptom ("Urine Leak" 10 min,
"Heaviness / Dragging" 4 h, "Morning Stiffness" 2 h, "Soreness After Standing"
8 h), because a profile that seeds ten symptoms and lets all ten default to the
same number is throwing away the one thing this change buys.

---

## 4. The one-tap bar

`quick_add_items` is a per-account ordered list of *(kind, preset)* pairs, each
optionally carrying the severity and duration that tap should use.

- **What a tap does.** Exercise → the preset's dose (`default_sets/reps/sec`),
  the same defaults the two-tap path already used. Symptom → the button's
  severity and duration, falling back to the preset's `default_duration_min`,
  then 240. Context → no metric, as today.
- **Configured means chosen.** The severity on a bar button was typed once by
  the person while editing the bar, so it writes `severity_default = 0`. This is
  the only way one-tap symptom logging survives the copy rule in INSIGHTS_PLAN
  §7 ("a default that looks like a choice" is the thing never to ship): the
  number is not the app's 5, it is the person's 6, chosen yesterday.
- **The fallback stays honest.** The duration usually still comes from the
  preset, so the toast says `Heaviness 6/10 · ~4 h` with the tilde, and the row
  carries `duration_default = 1`.
- **Still reversible.** Same 5-second Undo toast as every other log.
- **Still one endpoint per tap.** `POST /logs/{kind}s` with the button's body;
  the bar is a client-side convenience over the existing contract, not a new
  write path.

---

## 5. What the maths may now say

`insights/` changes in three places and nowhere else:

1. **`events.py`** carries `duration_min` / `duration_default` on every event, so
   episodes can be built from the one query it already makes.
2. **`association.py`** scores an **episode onset** inside the lag window instead
   of any symptom row inside it. Consequences, all of them in the honest
   direction: a flare logged twice in one evening is one hit, not two; and a
   symptom that was already running when the session happened is no longer
   counted as following it. The new `already_active_sessions` count is printed
   on the card as *"N of your sessions happened while this symptom was already
   running"*.
3. **`rollup.py`** adds `symptom_episodes` and `symptom_minutes` (burden, clipped
   at local-day boundaries) per day, and `sufficiency` counts **episodes** rather
   than rows — because "enough data" for a duration-based diary is measured in
   flares, not taps.

The seeded-signal test keeps passing unchanged in shape: the planted exercise→
symptom pattern starts episodes inside the window, so onset-scoring still finds
it. The null test gains a case where exposure timing correlates with "this
symptom is *ongoing*" rather than "this symptom *started*" — the confounder this
change exposes — and the maths still prints nothing.

---

## 6. What the person sees

- **Log screen**: the bar across the top, one tap = logged. Under it, the four
  tiles unchanged, for the long tail.
- **A flare that is still running** is visible: the symptom's tile and its bar
  button say `still hurting · until 18:00`, and tapping again logs "still
  hurting" and extends the episode instead of pretending a new one started.
- **History** prints an episode as a span: `14:00 – 18:00 · 4 h`, with a `~` (and
  a "length assumed" note) when `duration_default = 1`.
- **Insights** gains *symptom burden* — hours of symptom per day — beside episode
  counts, because two flares of 20 minutes and one flare of 6 hours are not the
  same day, and the count used to say they were.
- **Settings** edits the bar (add, remove, reorder, set each button's severity
  and duration) and each symptom preset's usual length.

---

## 7. Copy rules added

| Never | Instead |
| --- | --- |
| "4 hours" printed as if it were measured | `~4 h`, and the words "length assumed" wherever `duration_default = 1` |
| a second tap described as a new symptom | "still hurting — until 18:00" |
| a one-tap severity presented as unchosen | it is a chosen number: the person set it on the button |

---

## 8. Tests

- `tests/test_episodes.py` — the merge maths: touching intervals join, a gap
  splits, a later shorter log cannot shrink an episode, burden clipping at local
  midnight, `active_at` boundaries.
- `tests/test_logs.py` — duration resolution table above (preset default, client
  value, old client with nothing), `duration_default` cleared only by an edit,
  the `episode` block in the create response, `GET /logs/symptoms/active`.
- `tests/test_quick_add.py` — PUT/GET round-trip, ordering, per-button severity
  and duration, a severity on a non-symptom button → `422`, an archived preset
  still listed with its flag, one tap through the bar writes the chosen severity
  with `severity_default = 0`.
- `tests/test_association.py` + `tests/test_insights_null.py` — onset scoring,
  the already-active confounder, and the null probe still printing zero.
- Migration test: a database created before 005 comes up with every old symptom
  row at 240 min and `duration_default = 1`.

---

## 9. Decisions

| Question | Decision |
| --- | --- |
| Second tap while still hurting | **extends the episode**; rows stay separate, the merge is computed |
| Severity for a one-tap symptom log | **the number on the button**, set once while configuring → counted as chosen |
| Where the bar lives | **above the grid**, one strip, any kind; tiles stay for the long tail |
| Where 4 h lives | **per symptom preset** (`default_duration_min`), 240 as the fallback |
| Old rows with no duration | **backfilled to 4 h as asked**, stamped `duration_default = 1` so they are never read as measured |
| Does the app know the flare ended | No. An episode ends when its stated length runs out; there is no "it stopped" tap, and no card claims the symptom actually stopped at that minute |
