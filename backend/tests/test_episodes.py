"""The episode maths: merging, extending, clipping, and what counts as assumed.

Pure and clock-free, so the boundary cases are written as numbers rather than as
`now - timedelta(...)`. These are the cases a two-tap point-in-time diary got
wrong: one flare logged twice counting as two, a flare crossing midnight landing
whole on one day, and a length nobody chose being printed as if it were measured.
"""

from __future__ import annotations

from app.episodes import (
    DEFAULT_EPISODE_MINUTES,
    Row,
    active_episodes,
    burden_by_day,
    episodes_for,
    join_episode,
    resolve_duration,
)

DAY = 86_400
# 2026-03-01 00:00:00 UTC: a month with 31 days and no offset games, so the
# arithmetic below reads as clock time.
BASE = 1_772_323_200


def at(hour: int, minute: int = 0, day: int = 0) -> int:
    return BASE + day * DAY + hour * 3600 + minute * 60


def flare(
    hour: int,
    minutes: int,
    *,
    day: int = 0,
    minute: int = 0,
    assumed: bool = False,
    def_id: str = "heaviness",
    name: str = "Heaviness / Dragging",
) -> Row:
    return Row(
        def_id=def_id,
        name=name,
        occurred_at_utc=at(hour, minute, day),
        tz_offset_min=0,
        duration_min=minutes,
        duration_default=assumed,
    )


def test_two_overlapping_logs_are_one_episode() -> None:
    """The whole point: 14:00 + 4 h and 15:30 + 4 h is one 5.5 h flare."""
    spans = episodes_for([flare(14, 240), flare(15, 240, minute=30)])
    assert len(spans) == 1
    assert spans[0].duration_min == 240 + 90
    assert spans[0].logs == 2


def test_a_gap_is_a_gap() -> None:
    """10:00-11:00 then 12:00 is "it came back", not one long flare."""
    spans = episodes_for([flare(10, 60), flare(12, 60)])
    assert [span.duration_min for span in spans] == [60, 60]


def test_touching_intervals_are_the_same_flare() -> None:
    spans = episodes_for([flare(9, 180), flare(12, 60)])  # 12:00 meets 12:00
    assert len(spans) == 1
    assert spans[0].duration_min == 240


def test_a_shorter_later_log_cannot_shrink_the_span() -> None:
    spans = episodes_for([flare(14, 240), flare(16, 10)])
    assert spans[0].ends_at_utc == at(18)


def test_different_symptoms_never_merge() -> None:
    spans = episodes_for(
        [flare(14, 240), flare(14, 30, def_id="leak", name="Urine Leak")]
    )
    assert {span.def_id for span in spans} == {"heaviness", "leak"}


def test_an_assumed_length_makes_the_span_assumed() -> None:
    assert episodes_for([flare(14, 240, assumed=True)])[0].assumed is True
    # A chosen number anywhere in the group is not enough: the span reached its
    # end on the assumed row, so the total is still partly the app's guess.
    mixed = episodes_for([flare(14, 60), flare(15, 240, assumed=True)])
    assert mixed[0].assumed is True
    assert episodes_for([flare(14, 240), flare(15, 30)])[0].assumed is False


def test_active_at_is_closed_at_the_start_and_open_at_the_end() -> None:
    span = episodes_for([flare(14, 240)])[0]
    assert span.active_at(at(14))
    assert span.active_at(at(17, 59))
    assert not span.active_at(at(18))  # the expiry minute is not "still hurting"
    assert not span.active_at(at(13, 59))
    assert [item.def_id for item in active_episodes([span], at(15))] == ["heaviness"]
    assert active_episodes([span], at(19)) == []


def test_burden_is_clipped_at_local_midnight() -> None:
    """22:00 + 4 h is two hours tonight and two hours tomorrow."""
    span = episodes_for([flare(22, 240)])[0]
    assert span.minutes_on_day(span.started_local // DAY) == 120
    assert span.minutes_on_day(span.started_local // DAY + 1) == 120
    counts = burden_by_day([span], span.started_local // DAY, span.started_local // DAY + 1)
    assert sorted(counts.values()) == [(1, 120), (1, 120)]


def test_two_flares_on_one_day_count_once_each_but_add_their_hours() -> None:
    spans = episodes_for([flare(9, 30), flare(15, 30)])
    day = spans[0].started_local // DAY
    assert burden_by_day(spans, day, day) == {day: (2, 60)}


def test_an_episode_spanning_three_days_is_on_all_three() -> None:
    """20:00 for 50 hours is tonight, tomorrow, and the day after."""
    spans = episodes_for([flare(20, 3_000)])
    first = spans[0].started_local // DAY
    days = burden_by_day(spans, first, first + 2)
    assert [count for count, _minutes in days.values()] == [1, 1, 1]
    assert sum(minutes for _count, minutes in days.values()) == 3_000
    # The window is a clamp, not an invitation: asked for one day, it answers for
    # one day, which is what a `days=7` chart needs.
    assert list(burden_by_day(spans, first, first)) == [first]


def test_join_reports_whether_the_flare_was_already_running() -> None:
    prior = [flare(14, 240)]
    again = flare(16, 240)
    joined = join_episode(prior, again)
    assert joined.continuing is True
    assert joined.episode.logs == 2
    assert joined.prior_logs == 1
    assert joined.episode.duration_min == 360  # 14:00 through 20:00


def test_join_after_the_flare_ends_starts_a_new_one() -> None:
    prior = [flare(14, 240)]
    later = flare(19, 240)  # 18:00 expiry, 19:00 start: an hour of gap
    joined = join_episode(prior, later)
    assert joined.continuing is False
    assert joined.episode.logs == 1
    assert joined.episode.started_at_utc == at(19)


def test_resolve_duration_labels_who_answered() -> None:
    # A number the client sent is the person's, unless the client says otherwise.
    assert resolve_duration(90, 240) == (90, 0)
    assert resolve_duration(90, 240, flagged=True) == (90, 1)
    # Nothing sent: the preset's usual length, and nobody asked so it is assumed.
    assert resolve_duration(None, 10) == (10, 1)
    # No opinion anywhere: the product's 4 hours, still flagged.
    assert resolve_duration(None, None) == (DEFAULT_EPISODE_MINUTES, 1)
    assert DEFAULT_EPISODE_MINUTES == 240


def test_a_zero_length_log_is_a_moment_and_still_an_episode() -> None:
    """"It was a moment" is a real answer, and `duration_min = 0` is how it is stored.

    The span is then a point, and a point is never "still hurting": the minute it
    was logged is already the minute the length ran out. That is the honest
    reading, and it is what stops a sneeze from keeping the active-flare card up.
    """
    spans = episodes_for([flare(14, 0)])
    assert spans[0].duration_min == 0
    assert not spans[0].active_at(at(14))
    assert not spans[0].active_at(at(14, 1))


def test_a_row_with_no_duration_is_a_point_not_a_four_hour_claim() -> None:
    """The defensive direction: an unbackfilled row invents no symptom-hours."""
    spans = episodes_for(
        [
            Row(
                def_id="heaviness",
                name="Heaviness / Dragging",
                occurred_at_utc=at(14),
                tz_offset_min=0,
                duration_min=None,
                duration_default=False,
            )
        ]
    )
    assert spans[0].duration_min == 0
    assert spans[0].assumed is False


def test_an_episode_carries_the_offset_of_the_row_that_started_it() -> None:
    """Burden is cut at *local* midnight, so the span has to know the offset.

    The same four hours at UTC and at UTC+1 fall on different local days, and a
    card that ignored the offset would put someone's evening on the wrong date.
    """
    east = Row(
        def_id="back",
        name="Low Back Pain",
        occurred_at_utc=at(22),
        tz_offset_min=60,
        duration_min=240,
        duration_default=False,
    )
    span = episodes_for([east])[0]
    assert span.started_local == at(22) + 60 * 60  # 23:00 local, still day 0
    first = span.started_local // DAY
    counts = burden_by_day([span], first, first + 1)
    assert counts[first][1] == 60  # one hour before local midnight
    assert counts[first + 1][1] == 180  # the rest belongs to tomorrow
