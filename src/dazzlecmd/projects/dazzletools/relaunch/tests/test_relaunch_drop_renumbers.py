"""drop rm closes the gap and takes the removed member's records with it (0.13.17)."""

import pytest

import relaunch
import relaunch_claims as rc
import relaunch_cli_io as io
import relaunch_launch as rl
import relaunch_store as rs
import relaunch_trust as trust


@pytest.fixture(autouse=True)
def world(monkeypatch, tmp_path):
    alive = {4242: True, 5151: True}
    tabs = {"now": rc.Tab(4242, "cmd.exe", 1, "test")}
    monkeypatch.setattr(rc, "default_liveness", lambda a: alive.get(a.get("pid"), False))
    monkeypatch.setattr(rc, "default_boot", lambda: 1000.0)
    monkeypatch.setattr(rc, "current_tab", lambda pid=None: tabs["now"])
    monkeypatch.setattr(io, "is_console", lambda: False)
    relaunch.main(["new", "m"])
    for label in ("a", "b", "c", "d"):
        (tmp_path / label).mkdir()
        relaunch.main(["m", "add", str(tmp_path / label), "--label", label])
    return type("W", (), {"tabs": tabs, "tmp": tmp_path})


def roster():
    return [(m["id"], m["label"]) for m in rs.load_set("m")["members"]]


def claims():
    return sorted((c["member_id"], c["anchor"]["pid"]) for c in rc.load_claims() if c["set"] == "m")


def test_removing_closes_the_gap():
    assert relaunch.main(["m", "drop", "rm", "2"]) == 0
    assert roster() == [(1, "a"), (2, "c"), (3, "d")]
    relaunch.main(["m", "add", "--label", "e", "--", "python", "-c", "pass"])
    assert roster()[-1] == (4, "e")                       # the next number is 4, not 5


def test_several_at_once_by_number_and_label():
    assert relaunch.main(["m", "drop", "rm", "1", "c"]) == 0
    assert roster() == [(1, "b"), (2, "d")]


def test_the_removed_members_claim_goes_with_it(world, capsys):
    relaunch.main(["m", "claim", "b"])                      # this tab holds b (2)
    relaunch.main(["m", "drop", "rm", "2"])
    assert claims() == []
    relaunch.main(["m"])
    assert "0 claimed" in capsys.readouterr().out


def test_claims_of_members_that_moved_down_follow_them(world):
    world.tabs["now"] = rc.Tab(5151, "cmd.exe", 2, "other")
    relaunch.main(["m", "claim", "d"])                      # the other tab holds d (4)
    world.tabs["now"] = rc.Tab(4242, "cmd.exe", 1, "test")
    relaunch.main(["m", "drop", "rm", "2"])
    assert claims() == [(3, 5151)]                          # d is 3 now, still held by that tab
    assert rs.find_member(rs.load_set("m"), "3")["label"] == "d"


def test_history_and_approval_follow_and_the_removed_ones_are_dropped(world):
    relaunch.main(["m", "add", "--label", "cmd", "--", "python", "-c", "pass"])   # 5, approved
    relaunch.main(["m", "claim", "b"])
    relaunch.main(["m", "release"])
    relaunch.main(["m", "drop", "rm", "2"])
    doc = rs.load_set("m")
    assert trust.is_trusted(doc, rs.find_member(doc, "cmd"))                     # cmd is 4 now
    assert "2" not in rc.load_history()["opened"].get("m", {})                   # b's history is gone


def test_launch_record_follows(world):
    relaunch.main(["m", "add", "--detach", "--label", "ed", "--", "python", "-c", "pass"])   # 5
    rl.record_launched("m", 5, 1000.0)
    relaunch.main(["m", "drop", "rm", "1"])
    assert rl.launched_this_boot("m", 4, 1000.0) and not rl.launched_this_boot("m", 5, 1000.0)


def test_an_orphaned_claim_from_before_the_fix_is_cleared_not_inherited(world, capsys):
    # simulate 0.13.16: a member removed while held left its claim behind
    relaunch.main(["m", "claim", "b"])                      # this tab holds 2
    doc = rs.load_set("m")
    rs.remove_member(doc, "2")                              # old behaviour: no renumber, claim kept
    rs.save_set(doc)
    relaunch.main(["m"])
    assert "0 claimed" in capsys.readouterr().out           # roster ignores the orphan
    relaunch.main(["m", "drop", "rm", "1"])                 # 3 -> 2: must not inherit the orphan on 2
    assert claims() == []


def test_an_old_gap_closes_on_the_next_removal(world):
    doc = rs.load_set("m")
    rs.remove_member(doc, "2")                              # a gap left before 0.13.17: 1, 3, 4
    rs.save_set(doc)
    relaunch.main(["m", "add", "--label", "e", "--", "python", "-c", "pass"])   # old rule gave it 5
    relaunch.main(["m", "drop", "rm", "e"])
    assert roster() == [(1, "a"), (2, "c"), (3, "d")]


def test_a_tab_holding_a_removed_member_can_claim_again(world, capsys):
    relaunch.main(["m", "claim", "b"])
    doc = rs.load_set("m")
    rs.remove_member(doc, "2")
    rs.save_set(doc)
    assert relaunch.main(["m", "claim"]) == 0               # no "no member 2" error
    assert claims() == [(1, 4242)]
