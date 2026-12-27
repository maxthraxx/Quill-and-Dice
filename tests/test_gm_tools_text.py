"""Wording of what the GM's tools show the player."""

from quill import gm_tools
from quill.character import premade
from quill.dice import Dice
from quill.state import GameState
from tests.test_tactics import texts


def test_a_roll_request_says_an_before_a_vowel():
    """Found in a playtest: "The GM asks for a Intimidation check"."""
    shown = {}
    for stat in ("intimidation", "athletics", "persuasion"):
        _, events = gm_tools.dispatch(GameState(premade("rogue")), Dice(), "request_roll",
                                      {"kind": "check", "stat": stat, "dc": 15, "reason": "x"})
        shown[stat] = texts(events)
    assert "asks for an Intimidation check" in shown["intimidation"]
    assert "asks for an Athletics check" in shown["athletics"]
    assert "asks for a Persuasion check" in shown["persuasion"]


def test_money_is_given_as_money_not_as_a_thing_to_carry():
    """Found in a playtest: in a world whose coins are Credits, the GM gave "credits" as an item."""
    from quill import naming
    s = GameState(premade("rogue"))
    naming.use({"money": {"gp": "Credits"}})
    try:
        for name in ("credits", "50 Credits", "credit", "gold pieces", "coins"):
            _, events = gm_tools.dispatch(s, Dice(), "change_inventory", {"item": name, "qty": 1})
            assert "is money, not an item" in texts(events), name
        assert not any(naming.is_money(i.name) for i in s.character.inventory)
        gm_tools.dispatch(s, Dice(), "change_inventory", {"item": "crowbar", "qty": 1})
        assert s.character.find_item("crowbar")
    finally:
        naming.use(None)
