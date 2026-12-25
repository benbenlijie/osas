"""Owner-provided acceptance tests for parallelcoord.py (P1-5 multi-agent coordination)."""

import pytest

import parallelcoord


def task(id, write_set, depends_on=()):
    return {"id": id, "write_set": list(write_set), "depends_on": list(depends_on)}


def worker(id, task_id, write_set, expires_at):
    return {"id": id, "task_id": task_id, "write_set": list(write_set), "expires_at": expires_at}


def candidate(id="w3", task_id="t3", write_set=("c.py",), ttl=30.0):
    return {"id": id, "task_id": task_id, "write_set": list(write_set), "ttl": ttl}


def test_parallel_groups_serializes_write_conflicts_and_respects_dependencies():
    tasks = [
        task("A", ["x.py"]),
        task("B", ["y.py"]),
        task("C", ["x.py"], ["A"]),
        task("D", ["z.py"], ["A"]),
        task("E", ["y.py"], ["B", "C"]),
    ]
    assert parallelcoord.parallel_groups(tasks) == [["A", "B"], ["C", "D"], ["E"]]
    assert parallelcoord.parallel_groups([task("A", []), task("B", [])]) == [["A", "B"]]
    assert parallelcoord.parallel_groups([]) == []


def test_parallel_groups_dependency_chain_and_cycle_detection():
    chain = [task("A", ["a"]), task("B", ["b"], ["A"]), task("C", ["c"], ["B"])]
    assert parallelcoord.parallel_groups(chain) == [["A"], ["B"], ["C"]]
    with pytest.raises(ValueError):
        parallelcoord.parallel_groups([task("A", ["a"], ["B"]), task("B", ["b"], ["A"])])
    with pytest.raises(ValueError):
        parallelcoord.parallel_groups([task("A", ["a"], ["missing"])])
    with pytest.raises(ValueError):
        parallelcoord.parallel_groups([task("A", ["a"], ["A"])])


@pytest.mark.parametrize(
    "bad_tasks",
    [
        "tasks",
        None,
        [{"id": "A", "write_set": []}],
        [task("", ["a"])],
        [task("A", ["a"]), task("A", ["b"])],
        [task("A", ["a", "a"])],
        [task("A", [""])],
        [{"id": "A", "write_set": "a", "depends_on": []}],
        [task("A", ["a"], ["A"])],
        [task("A", ["a"], []) | {"extra": 1}],
        [task("A", ["a"]), task("B", ["b"], ["A", "A"])],
    ],
)
def test_parallel_groups_rejects_invalid_tasks(bad_tasks):
    with pytest.raises(ValueError):
        parallelcoord.parallel_groups(bad_tasks)


def test_admit_worker_enforces_capacity_write_isolation_and_leases():
    active = [
        worker("w1", "t1", ["a.py"], 150.0),
        worker("w2", "t2", ["b.py"], 150.0),
    ]
    assert parallelcoord.admit_worker(active, candidate(), capacity=3, now=100.0) == {
        "allowed": True, "reason": None, "with": [], "shared": []}
    cap = parallelcoord.admit_worker(active, candidate("w3", "t3", ["c.py"]), capacity=2, now=100.0)
    assert cap == {"allowed": False, "reason": "capacity", "with": [], "shared": []}
    # Expired workers do not consume capacity or block writes.
    expired = [
        worker("w1", "t1", ["a.py"], 90.0),
        worker("w2", "t2", ["b.py"], 150.0),
    ]
    ok = parallelcoord.admit_worker(expired, candidate("w3", "t3", ["a.py"]), capacity=2, now=100.0)
    assert ok == {"allowed": True, "reason": None, "with": [], "shared": []}
    conflict = parallelcoord.admit_worker(active, candidate("w3", "t3", ["b.py", "a.py"]), capacity=3, now=100.0)
    assert conflict == {
        "allowed": False, "reason": "write_conflict", "with": ["w1", "w2"], "shared": ["a.py", "b.py"]}
    dup = parallelcoord.admit_worker(active, candidate("w1", "t3", ["c.py"]), capacity=3, now=100.0)
    assert dup == {"allowed": False, "reason": "duplicate_worker", "with": [], "shared": []}


@pytest.mark.parametrize(
    "bad",
    [
        {"capacity": 0},
        {"capacity": True},
        {"now": -1},
        {"now": True},
        {"candidate": candidate(ttl=0)},
        {"candidate": candidate(ttl=True)},
        {"candidate": candidate(write_set=[""])},
        {"candidate": candidate(id="")},
        {"candidate": candidate() | {"extra": 1}},
        {"active_workers": [worker("w1", "t1", ["a"], 100.0) | {"extra": 1}]},
        {"active_workers": "not-list"},
    ],
)
def test_admit_worker_rejects_invalid_inputs(bad):
    active = [worker("w1", "t1", ["a.py"], 150.0)]
    args = {"active_workers": active, "candidate": candidate(), "capacity": 2, "now": 100.0} | bad
    with pytest.raises(ValueError):
        parallelcoord.admit_worker(**args)


def delivery(task_id, worker_id="w1", verified=True):
    return {"task_id": task_id, "worker": worker_id, "verified": verified}


def test_merge_gate_requires_verified_deliveries_and_owner_approval():
    ds = [delivery("t1"), delivery("t2", "w2")]
    assert parallelcoord.merge_gate(ds, {"t1": True, "t2": True}) == {"decision": "accept", "reasons": []}
    out = parallelcoord.merge_gate(ds, {"t1": True})
    assert out == {"decision": "escalate", "reasons": ["owner_approval_required"]}
    out = parallelcoord.merge_gate([delivery("t1", verified=False), delivery("t2", "w2")], {"t1": True, "t2": True})
    assert out == {"decision": "reject", "reasons": ["unverified_delivery"]}
    # Unverified takes precedence over missing approval: no auto-merge either way.
    out = parallelcoord.merge_gate([delivery("t1", verified=False)], {})
    assert out["decision"] == "reject" and "unverified_delivery" in out["reasons"]
    with pytest.raises(ValueError):
        parallelcoord.merge_gate(ds, {"t1": True, "t2": 1})
    with pytest.raises(ValueError):
        parallelcoord.merge_gate(ds, {"other": True})
    with pytest.raises(ValueError):
        parallelcoord.merge_gate([delivery("t1"), delivery("t1")], {"t1": True})
    with pytest.raises(ValueError):
        parallelcoord.merge_gate([], {})
    for bad in (None, "x", [{"task_id": "t1"}]):
        with pytest.raises(ValueError):
            parallelcoord.merge_gate(bad, {})
