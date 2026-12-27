"""The die on screen for a roll the GM asks for: only a show, landing on the game's own roll."""

import random

import pytest

from quill import gm_tools
from quill.character import premade
from quill.dice import Dice
from quill.state import GameState
from quill.tui.app import DieView, DungeonApp, die_label
from tests.test_tui import check, keys, run

CHECK = {"stat": "insight", "kind": "check", "dc": 12, "adv": 0}


@pytest.fixture
def saves(tmp_path, monkeypatch):
    from quill import state as st
    from quill.gm import GameMaster
    from quill.tui import app as appmod
    folder = tmp_path / "saves"
    monkeypatch.setattr(st, "SAVE_DIR", folder)
    monkeypatch.setattr(appmod, "SAVE_DIR", folder)
    monkeypatch.setattr(appmod, "make_game_master", lambda s, d: GameMaster(s, d, client=None))  # stay offline
    return folder


def shown_die(app, n=-1):
    """What a die in the story shows (n: which one; the newest by default)."""
    view = list(app.query(DieView))[n]
    return f"{view.face.render()}\n{view.words.render()}"


def waiting():
    s = GameState(premade("rogue"), location="Mill")
    s.pending_roll = dict(CHECK)
    s.save()


def test_the_die_says_what_the_roll_is():
    assert die_label(CHECK) == "Wisdom (Insight) check · DC 12"
    save = {"stat": "WIS", "kind": "save", "dc": 14, "adv": 1}
    assert die_label(save) == "Wisdom saving throw · DC 14 · with Advantage"
    assert die_label({"stat": "STR", "kind": "check", "dc": 10, "adv": -1}) == ("Strength check · DC 10 · with "
                                                                                 "Disadvantage")
    assert die_label({**CHECK, "whose": "Pixel"}) == "Wisdom (Insight) check · Pixel rolls · DC 12"


def test_the_die_is_in_the_story_where_the_gm_asked_for_the_roll(saves):
    s = GameState(premade("rogue"), location="Mill")
    s.add_log("gm", "The miller wrings his cap.")
    s.save()
    app, seen = DungeonApp(), []

    def ask(a, reason):
        a.show_events(gm_tools.dispatch(a.state, a.dice, "request_roll", {"kind": "check", "stat": "insight",
                                                                           "dc": 12, "reason": reason})[1])

    def look(a):
        story = [type(w).__name__ for w in a.query_one("#story").children]
        seen.append((shown_die(a, 0), shown_die(a), str(a.query_one("#quick").render()), story))
    run(app, [check(lambda a: ask(a, "is he sad?")), check(lambda a: ask(a, "is the miller lying?")), check(look)])
    first, die, quick, story = seen[0]
    assert story[-2:] == ["DieView", "DieView"]  # (in the story, where the GM asked)
    assert "not rolled" in first  # (the GM asked for another instead)
    assert "press Ctrl+R to roll" in die and "/check" not in die and "is the miller lying?" in die
    assert "Wisdom (Insight) check · DC 12" in die
    assert "Ctrl+R" not in quick and "Insight" not in quick  # (only the die says it)
    assert app.state.log[-1]["kind"] == "die" and app.state.log[-1]["die"]["why"] == "is the miller lying?"


def test_a_die_that_was_never_rolled_says_so(saves):
    waiting()
    app, seen = DungeonApp(), []

    def cancel(a):
        a.show_events(gm_tools.dispatch(a.state, a.dice, "cancel_roll", {})[1])
        a.refresh_panels()
    run(app, [check(cancel), check(lambda a: seen.append(shown_die(a)))])
    assert "not rolled" in seen[0] and "Ctrl+R" not in seen[0] and not app.state.pending_roll


@pytest.mark.parametrize("mode", ["on roll", "always", "still"])
def test_the_die_lands_on_the_real_roll_and_keeps_its_colour(saves, monkeypatch, mode):
    monkeypatch.setenv("QUILL_DICE", mode)
    waiting()
    app, seen = DungeonApp(dice=Dice(random.Random(5))), []

    async def watch(app, pilot):  # (while it waits: changing numbers only with "always")
        faces = set()
        for _ in range(6):
            faces.add(app.die.get("face"))
            await pilot.pause(0.15)
        seen.append(len(faces - {None}))

    run(app, [watch, keys("ctrl+r"), check(lambda a: seen.append(a.die.get("phase"))),
              lambda app, pilot: pilot.pause(1.2), check(lambda a: seen.append(dict(a.die))),
              check(lambda a: seen.append(shown_die(a)))])
    spins, phase, landed, shown = seen
    assert (spins > 1) == (mode == "always")
    assert phase == ("landed" if mode == "still" else "rolling")
    face = int(app.state.log[-1]["text"].split("1d20 [")[1].split("]")[0])  # (the game's own roll)
    assert landed["phase"] == "landed" and landed["face"] == face
    assert landed["ok"] == ("SUCCESS" in app.state.log[-1]["text"]) and not app.state.pending_roll
    assert ("SUCCESS" if landed["ok"] else "FAIL") in shown and f"{face:>2}" in shown
    again, later = DungeonApp(), []  # (the landed die stays in the story, and in the save)
    run(again, [check(lambda a: later.append(shown_die(a)))])
    assert later[0] == shown


def test_the_spinning_die_never_uses_the_games_dice(saves, monkeypatch):
    monkeypatch.setenv("QUILL_DICE", "always")
    waiting()
    rng = random.Random(9)
    app = DungeonApp(dice=Dice(rng))
    before = rng.getstate()
    run(app, [lambda app, pilot: pilot.pause(0.8)])  # (spinning the whole time)
    assert rng.getstate() == before and app.state.pending_roll
