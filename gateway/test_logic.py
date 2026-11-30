from logic import (
    AwaitingVision, Capture, Command, Config, Event, Fill, Idle, Lid, Machine, Motion,
    Slot, Tick, Unlocked, Vision, is_alarm, step, tilt_deg,
)

CFG = Config(full_pct=85, relock_seconds=30, vision_timeout=20)


def feed(m, *timed_events):
    """Feed (time, event) pairs; return the final machine and all actions in order."""
    actions = []
    for now, event in timed_events:
        m, out = step(m, event, now, CFG)
        actions += out
    return m, actions


def awaiting(fill=0.0):
    m, _ = feed(Machine(), (0, Fill(fill)), (1, Slot(True)))
    return m


def unlocked():
    m, _ = feed(awaiting(), (2, Vision(True)))
    return m


def test_slot_rising_edge_captures_and_waits_for_vision():
    m, actions = feed(Machine(), (1, Slot(True)))
    assert actions == [Capture()]
    assert m.state == AwaitingVision(since=1)


def test_held_slot_does_not_capture_again():
    m, actions = feed(awaiting(), (3, Slot(True)), (4, Vision(False)), (5, Slot(True)), (6, Tick()))
    assert actions == [Event("denied_no_match")]
    assert isinstance(m.state, Idle)


def test_slot_released_and_presented_again_captures_again():
    _, actions = feed(awaiting(), (3, Vision(False)), (4, Slot(False)), (5, Slot(True)))
    assert actions == [Event("denied_no_match"), Capture()]


def test_match_and_not_full_unlocks():
    m, actions = feed(awaiting(fill=40), (2, Vision(True)))
    assert actions == [Command("unlock"), Event("unlocked")]
    assert m.state == Unlocked(since=2, lid_opened=False)


def test_no_match_denies_and_stays_locked():
    m, actions = feed(awaiting(), (2, Vision(False)))
    assert actions == [Event("denied_no_match")]
    assert isinstance(m.state, Idle)


def test_full_box_denies_even_on_match():
    m, actions = feed(awaiting(fill=90), (2, Vision(True)))
    assert actions == [Event("denied_full")]
    assert isinstance(m.state, Idle)


def test_exactly_full_threshold_denies():
    _, actions = feed(awaiting(fill=85), (2, Vision(True)))
    assert actions == [Event("denied_full")]


def test_fill_update_while_waiting_applies_to_the_decision():
    _, actions = feed(awaiting(fill=10), (1.5, Fill(95)), (2, Vision(True)))
    assert actions == [Event("denied_full")]


def test_lid_open_then_close_after_unlock_locks():
    m, actions = feed(unlocked(), (3, Lid(True)), (4, Lid(False)))
    assert actions == [Command("lock"), Event("locked")]
    assert isinstance(m.state, Idle)


def test_unlocked_box_stays_unlocked_while_lid_is_open_past_relock_time():
    m, actions = feed(unlocked(), (3, Lid(True)), (100, Tick()))
    assert actions == []
    assert m.state == Unlocked(since=2, lid_opened=True)


def test_lid_closed_reading_before_opening_does_not_lock():
    _, actions = feed(unlocked(), (3, Lid(False)))
    assert actions == []


def test_no_lid_open_within_relock_seconds_locks():
    m, actions = feed(unlocked(), (32, Tick()), (33, Tick()))
    assert actions == [Command("lock"), Event("locked")]
    assert isinstance(m.state, Idle)


def test_relock_waits_for_the_full_timeout():
    _, actions = feed(unlocked(), (31.9, Tick()))
    assert actions == []


def test_vision_timeout_returns_to_idle():
    m, actions = feed(awaiting(), (10, Tick()), (21, Tick()))
    assert actions == [Event("vision_timeout")]
    assert isinstance(m.state, Idle)


def test_late_vision_after_timeout_is_ignored():
    m, actions = feed(awaiting(), (21, Tick()), (22, Vision(True)))
    assert actions == [Event("vision_timeout")]
    assert isinstance(m.state, Idle)


def test_stale_vision_in_idle_is_ignored():
    m, actions = feed(Machine(), (1, Vision(True)))
    assert actions == []
    assert isinstance(m.state, Idle)


def test_stale_vision_while_unlocked_is_ignored():
    m, actions = feed(unlocked(), (3, Vision(False)))
    assert actions == []
    assert m.state == Unlocked(since=2, lid_opened=False)


def test_motion_rising_edge_gives_exactly_one_theft_alarm():
    _, actions = feed(
        Machine(), (1, Motion(False)), (2, Motion(True)), (3, Motion(True)), (4, Motion(True))
    )
    assert actions == [Event("theft_alarm")]


def test_motion_alarm_fires_again_after_clearing():
    _, actions = feed(Machine(), (1, Motion(True)), (2, Motion(False)), (3, Motion(True)))
    assert actions == [Event("theft_alarm"), Event("theft_alarm")]


def test_theft_alarm_does_not_change_unlock_state():
    m, actions = feed(unlocked(), (3, Motion(True)))
    assert actions == [Event("theft_alarm")]
    assert m.state == Unlocked(since=2, lid_opened=False)


def test_tilt_deg_known_vectors():
    assert tilt_deg((0, 0, 1), (0, 0, 1)) == 0
    assert abs(tilt_deg((0, 0, 1), (0, 1, 0)) - 90) < 1e-9
    assert abs(tilt_deg((1, 0, 1), (0, 0, 1)) - 45) < 1e-9
    assert abs(tilt_deg((0, 0, -1), (0, 0, 1)) - 180) < 1e-9


def test_tilt_deg_of_a_dead_sensor_is_zero_not_an_error():
    assert tilt_deg((0, 0, 0), (0, 0, 1)) == 0


def test_alarm_rule():
    rest = (0.0, 0.0, 1.0)
    assert not is_alarm((0.0, 0.0, 1.0), rest, CFG)
    assert not is_alarm((0.1, 0.0, 1.0), rest, CFG)
    assert is_alarm((0.5, 0.0, 0.87), rest, CFG)  # ~30 deg tilt at about 1 g
    assert is_alarm((0.0, 0.0, 1.5), rest, CFG)  # lift: no tilt, 0.5 g extra
    assert is_alarm((0.0, 0.0, 0.5), rest, CFG)  # drop
