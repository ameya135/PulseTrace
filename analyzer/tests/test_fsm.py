from analyzer.algorithms.fsm import SessionFSM, SessionState


def test_initial_state_is_active() -> None:
    fsm = SessionFSM()
    assert fsm.state == SessionState.ACTIVE


def test_quality_drop_transitions_to_degrading() -> None:
    fsm = SessionFSM()
    fsm.on_quality_drop()
    assert fsm.state == SessionState.DEGRADING


def test_stall_from_degrading() -> None:
    fsm = SessionFSM()
    fsm.on_quality_drop()
    fsm.on_stall_detected()
    assert fsm.state == SessionState.STALLED


def test_recovery_path() -> None:
    fsm = SessionFSM()
    fsm.on_quality_drop()
    fsm.on_quality_recover()
    assert fsm.state == SessionState.RECOVERING
