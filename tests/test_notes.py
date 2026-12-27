"""The player's own notes (/notes, F4): saved with the hero, only for the player, never sent to the GM."""

import pytest

from quill import commands
from quill.character import premade
from quill.dice import Dice
from quill.gm import user_blocks
from quill.state import NOTES_MAX, GameState
from quill.tui.app import DungeonApp, NotesPrompt
from tests.test_tui import check, keys, run, type_command

CLUE = "The miller lied about the night of the fire."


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


def test_notes_are_saved_with_the_hero():
    s = GameState(premade())
    s.notes = CLUE + "\nAsk the ferryman."
    assert GameState.from_dict(s.to_dict()).notes == s.notes
    d = s.to_dict()
    del d["notes"]  # (an older save)
    assert GameState.from_dict(d).notes == ""
    d["notes"] = ["not text"]
    assert GameState.from_dict(d).notes == ""
    d["notes"] = "x" * (NOTES_MAX + 50)
    assert len(GameState.from_dict(d).notes) == NOTES_MAX


def test_notes_a_line_adds_it_without_showing_it():
    s = GameState(premade())
    out = commands.handle(s, Dice(), "/notes " + CLUE)
    assert s.notes == CLUE and all(CLUE not in e.text for e in out.events)  # (the log can reach a GM as a recap)
    commands.handle(s, Dice(), "/note  Ask   the ferryman.")
    assert s.notes == CLUE + "\nAsk the ferryman."
    s.notes = "x" * (NOTES_MAX - 3)
    out = commands.handle(s, Dice(), "/notes one more line")
    assert out.events[0].kind == "error" and len(s.notes) == NOTES_MAX - 3
    assert not out.narrate and not out.ask_gm


def test_the_gm_never_sees_the_notes():
    s = GameState(premade())
    s.notes = CLUE
    blocks, _ = user_blocks(s, None, "I look around.", None)
    assert all(CLUE not in b["text"] for b in blocks) and CLUE not in s.summary_for_gm()


def test_f4_opens_the_notes_and_esc_saves_them(saves):
    GameState(premade("rogue"), location="Mill").save()
    app, seen = DungeonApp(), []

    async def write(app, pilot):
        box = app.screen.query_one("#notes")
        box.text = CLUE
        box.move_cursor(box.document.end)
        await pilot.press("enter", *"Ask")

    run(app, [keys("f4"), check(lambda a: seen.append(isinstance(a.screen, NotesPrompt))), write,
              keys("escape"), check(lambda a: seen.append(isinstance(a.screen, NotesPrompt))),
              type_command("/notes"), check(lambda a: seen.append(a.screen.query_one("#notes").text)),
              keys("escape")])
    assert seen[:2] == [True, False] and app.state.notes == CLUE + "\nAsk" and seen[2] == app.state.notes
    assert GameState.load(next(saves.glob("*.json"))).notes == CLUE + "\nAsk"


def test_notes_can_be_written_while_the_gm_is_talking(saves):
    GameState(premade("rogue"), location="Mill").save()
    app = DungeonApp()

    def talking(a):
        a.busy = True

    run(app, [check(talking), type_command("/notes " + CLUE), keys("f4"),
              check(lambda a: setattr(a, "seen", isinstance(a.screen, NotesPrompt))), keys("escape")])
    assert app.state.notes == CLUE and app.seen
