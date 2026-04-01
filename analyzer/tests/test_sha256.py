from analyzer.algorithms.sha256 import compute_state_hash, detect_stall


def test_same_state_produces_same_hash() -> None:
    state = {"agent_id": "planner", "op": "llm_call", "output": "do this"}
    h1 = compute_state_hash(state)
    h2 = compute_state_hash(state)
    assert h1 == h2


def test_different_state_produces_different_hash() -> None:
    s1 = {"agent_id": "a", "op": "llm_call", "output": "result A"}
    s2 = {"agent_id": "a", "op": "llm_call", "output": "result B"}
    assert compute_state_hash(s1) != compute_state_hash(s2)


def test_stall_detected_after_three_repeated_hashes() -> None:
    hashes = ["abc123", "abc123", "abc123"]
    assert detect_stall(hashes, threshold=3) is True


def test_no_stall_with_unique_hashes() -> None:
    hashes = ["abc", "def", "ghi"]
    assert detect_stall(hashes, threshold=3) is False
