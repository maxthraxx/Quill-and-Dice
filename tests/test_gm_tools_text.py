"""Wording of what the GM's tools show the player."""

from quill import gm_tools
from quill.character import premade
from quill.dice import Dice
from quill.state import GameState
from tests.test_tactics import texts


def test_a_roll_request_goes_to_the_die_not_the_story():
    """The die on screen shows the roll the GM asked for, so the story doesn't say it again."""
    s = GameState(premade("rogue"))
    _, events = gm_tools.dispatch(s, Dice(), "request_roll",
                                  {"kind": "check", "stat": "persuasion", "dc": 15, "reason": "to calm the guard"})
    assert texts(events).strip() == "" and "Waiting for the player to roll" in events[-1].gm
    assert s.pending_roll["stat"] == "persuasion" and s.pending_roll["reason"] == "to calm the guard"
