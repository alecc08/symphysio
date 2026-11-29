"""What a symptom *episode* is: the merged span of one symptom's overlapping logs.

A symptom log is an interval, not a moment: logging "Heaviness" at 14:00 means
"I am hurting now, and this probably applies for the next 4 hours". Two taps 90
minutes apart are therefore **one** 5.5-hour flare, not two 4-hour ones — and
every reader of the diary has to merge the same way, or it double-counts burden,
inflates "episodes per week", and turns "this symptom was already running when I
did the squat" into "the squat was followed by the squat's symptom".

One module decides the merge, because three callers need it and they must not
drift: the logging path (so a tap can answer "still hurting — until 18:00"), the
History feed (so an entry prints its span), and the analytics (onset scoring,
burden-minutes, episodes per day).

Pure Python: no SQL, no FastAPI, no reading the clock — every time is passed in.
Episodes are **computed, never stored**, the same decision as docs/INSIGHTS_PLAN
§3's "no `episode_id`": a stored episode goes stale on every edit and every new
log, and diary-sized data merges in microseconds.

Two rules worth stating, because a reader would otherwise guess them:

* **Touching intervals merge, a gap does not.** A log at 18:00 continuing a span
  that ends at 18:00 is the same flare. A 20-minute gap is a gap — that is the
  difference between "still hurting" and "it came back", and a merge tolerance
  would decide the question silently.
* **An episode's length is only as honest as its rows.** If the row that set the
  end carried `duration_default = 1`, the length is the app's assumption, and
  `Episode.assumed` carries that out to whatever copy prints it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

MINUTE_SECONDS = 60
DAY_SECONDS = 86_400

#: The answer to "how long is this symptom running?" when nobody said. 240 is a
#: product decision (2026-11-29): a flare you are logging is one you are living
#: through now, and 4 h is the window the product owner wants that guess to use.
#: It is a *fallback* — a preset's `default_duration_min` and the number on a
#: one-tap button both win over it — and the row says which happened.
DEFAULT_EPISODE_MINUTES = 240

#: Longest duration the API accepts (`schemas.DurationMin`), used as the scan
#: radius when loading the rows an episode might join with. Anything outside it
#: cannot overlap by construction, so the window is exact rather than a guess.
MAX_EPISODE_MINUTES = 100_000


class SymptomRow(Protocol):
    """The fields `episodes_for` reads. `insights.events.Event` satisfies it."""

    kind: str
    def_id: str
    name: str
    occurred_at_utc: int
    tz_offset_min: int
    duration_min: int | None
    duration_default: bool


@dataclass(frozen=True)
class Episode:
    """One symptom's merged span, and how many rows went into it."""

    def_id: str
    name: str
    started_at_utc: int
    ends_at_utc: int
    logs: int
    #: True when the length came from a default rather than a tapped number —
    #: the duration equivalent of `severity_default`, and the reason the UI can
    #: print `~4 h` instead of claiming a measurement.
    assumed: bool
    #: The offset the starting row was written with, so a span can be cut into
    #: local days (burden) or shown on a clock without re-deriving a timezone.
    tz_offset_min: int

    @property
    def duration_min(self) -> int:
        return max(0, (self.ends_at_utc - self.started_at_utc)) // MINUTE_SECONDS

    @property
    def started_local(self) -> int:
        return self.started_at_utc + self.tz_offset_min * MINUTE_SECONDS

    @property
    def ends_local(self) -> int:
        return self.ends_at_utc + self.tz_offset_min * MINUTE_SECONDS

    def active_at(self, when_utc: int) -> bool:
        """Is this flare still running at `when_utc`?

        Closed at the start, open at the end: the minute you log is hurting, the
        minute the length runs out is not — and a card that said "still hurting"
        at the exact expiry would be a card that never stops saying it.
        """
        return self.started_at_utc <= when_utc < self.ends_at_utc

    def minutes_on_day(self, day_index: int) -> int:
        """Minutes of this episode that fall inside local day `day_index`.

        Burden has to be clipped at local midnight: a flare from 22:00 to 02:00
        is two hours tonight and two hours tomorrow, and putting all four hours
        on the start date is how "yesterday was awful" leaks into today.
        """
        day_start = day_index * DAY_SECONDS
        low = max(self.started_local, day_start)
        high = min(self.ends_local, day_start + DAY_SECONDS)
        return max(0, (high - low)) // MINUTE_SECONDS

    def as_dict(self) -> dict[str, object]:
        return {
            "started_at_utc": self.started_at_utc,
            "ends_at_utc": self.ends_at_utc,
            "duration_min": self.duration_min,
            "logs": self.logs,
            "duration_assumed": self.assumed,
        }


def resolve_duration(
    requested: int | None,
    preset_default: int | None,
    flagged: bool = False,
) -> tuple[int, int]:
    """Decide the duration to store, and whether it was chosen.

    Returns `(duration_min, duration_default)`. A number the client sent stays a
    number the person gave, unless the client says it filled it in itself (the
    drawer pre-selecting the preset's length is honest about that); no number
    means the preset's usual length, and no preset opinion means 240 — either way
    flagged, because nobody answered.
    """
    if requested is None:
        value = preset_default if preset_default is not None else DEFAULT_EPISODE_MINUTES
        return value, 1
    return requested, 1 if flagged else 0


@dataclass(frozen=True)
class Row:
    """A symptom log, for callers holding a plain row rather than an `Event`."""

    def_id: str
    name: str
    occurred_at_utc: int
    tz_offset_min: int
    duration_min: int | None = None
    duration_default: bool = False
    kind: str = "symptom"


def _span(row: SymptomRow) -> tuple[int, int]:
    start = row.occurred_at_utc
    # A row with no duration is a *point*, not a 4-hour claim. Migration 005
    # backfilled the ones that existed, so this only fires on a hand-written row
    # — and the defensive direction is the one that cannot invent symptom-hours.
    return start, start + (row.duration_min or 0) * MINUTE_SECONDS


def _episode(rows: Sequence[SymptomRow]) -> Episode:
    first = rows[0]
    return Episode(
        def_id=first.def_id,
        name=first.name,
        started_at_utc=min(row.occurred_at_utc for row in rows),
        ends_at_utc=max(_span(row)[1] for row in rows),
        logs=len(rows),
        # Any assumed length in the group makes the span partly an assumption:
        # the union is only as measured as the row that stretched it furthest.
        assumed=any(row.duration_default for row in rows),
        tz_offset_min=first.tz_offset_min,
    )


def episodes_for(rows: Sequence[SymptomRow]) -> list[Episode]:
    """Merge a batch of logs into episodes, one symptom at a time.

    Non-symptom rows are skipped, which lets the analytics pass the same event
    list it already loads for everything else.
    """
    by_definition: dict[str, list[SymptomRow]] = {}
    for row in rows:
        if row.kind == "symptom":
            by_definition.setdefault(row.def_id, []).append(row)

    merged: list[Episode] = []
    for items in by_definition.values():
        ordered = sorted(items, key=lambda row: (row.occurred_at_utc, _span(row)[1]))
        group: list[SymptomRow] = []
        group_end = 0
        for row in ordered:
            start, end = _span(row)
            if group and start > group_end:
                merged.append(_episode(group))
                group = []
                group_end = end
            else:
                group_end = max(group_end, end)
            group.append(row)
        if group:
            merged.append(_episode(group))
    merged.sort(key=lambda episode: (episode.started_at_utc, episode.ends_at_utc))
    return merged


@dataclass(frozen=True)
class Join:
    """What a tap does to the timeline.

    `continuing` is the state the person actually meant by tapping a symptom that
    is already running: the flare did not start now, it is still hurting. The
    client needs it to say so in the toast, and the analytics need it to refuse
    to read that tap as a new episode following a session.
    """

    episode: Episode
    continuing: bool
    prior_logs: int


def join_episode(prior: Sequence[SymptomRow], new: Row) -> Join:
    """Merge one new log with the logs that came before it, for one symptom.

    `prior` must be the symptom's logs inside `scan_window` of `new` — outside
    that radius nothing can overlap, by construction rather than by taste.
    """
    before = [item for item in episodes_for(prior) if item.def_id == new.def_id]
    after = episodes_for([*prior, new])
    episode = next(
        item
        for item in after
        if item.def_id == new.def_id
        and item.started_at_utc <= new.occurred_at_utc <= item.ends_at_utc
    )
    return Join(
        episode=episode,
        continuing=any(item.active_at(new.occurred_at_utc) for item in before),
        prior_logs=episode.logs - 1,
    )


def active_episodes(episodes: Sequence[Episode], when_utc: int) -> list[Episode]:
    """Flares still running at `when_utc` — the "still hurting" list."""
    return [episode for episode in episodes if episode.active_at(when_utc)]


def scan_window(when_utc: int, radius_min: int = MAX_EPISODE_MINUTES) -> tuple[int, int]:
    """The `(from, to)` log range an episode at `when_utc` could possibly join.

    Exact rather than a guessed lookback: the API refuses durations longer than
    `radius_min`, so a row outside it cannot touch this one.
    """
    pad = radius_min * MINUTE_SECONDS
    return when_utc - pad, when_utc + pad


def burden_by_day(
    episodes: Sequence[Episode], first_day: int, last_day: int
) -> dict[int, tuple[int, int]]:
    """Per local day: how many flares were running, and for how many minutes.

    Two 30-minute flares and one 3-hour flare are the same *count* and very
    different days, which is the whole reason burden exists next to the count.
    A flare crossing midnight is split at midnight, and one spanning several
    days is counted on each day it was actually running.
    """
    out: dict[int, tuple[int, int]] = {}
    for episode in episodes:
        start_day = episode.started_local // DAY_SECONDS
        end_day = episode.ends_local // DAY_SECONDS
        for day in range(max(start_day, first_day), min(end_day, last_day) + 1):
            minutes = episode.minutes_on_day(day)
            if minutes == 0 and day != start_day:
                continue
            running, total = out.get(day, (0, 0))
            out[day] = (running + 1, total + minutes)
    return out
