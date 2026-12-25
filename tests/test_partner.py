"""The hero's partner, in a setting that has them: a second hero made with the first, who levels with them and
that the player plays too. The sheet on the left is who acts (F3 or /partner flips it). At 0 HP a partner is only
knocked out, never dying."""

import shutil

from quill import actions, commands, gm_tools, worlds
from quill.character import premade
from quill.dice import Dice
from quill.gm import user_blocks
from quill.state import GameState
from tests.test_engine import Scripted
from tests.test_worlds import MARCHES

PARTNERS = ("\n## Ready-made partners\n### Wisp\nScholar, Marcher, Archivist (they/them)\n"
            "Abilities: STR 8, DEX 14, CON 13, INT 15, WIS 12, CHA 10\nA voice in a lantern that remembers every "
            "book it was ever read.\n")


def partnered_world(tmp_path):
    folder = tmp_path / "Partnered Marches"
    shutil.copytree(MARCHES, folder)
    world = (folder / "world.md").read_text().replace("\n", "\nPartner: yes\n", 1)
    (folder / "world.md").write_text(world)
    (folder / "heroes.md").write_text((folder / "heroes.md").read_text() + PARTNERS)
    found, problems = worlds.read(folder)
    assert problems == []
    return found


def pair(tmp_path):
    world = partnered_world(tmp_path)
    s = GameState(worlds.make_hero(world.heroes[0]))
    s.partner = worlds.make_hero(world.partners[0])
    worlds.begin(s, world)
    return s


def test_a_setting_says_its_heroes_have_partners(tmp_path):
    world = partnered_world(tmp_path)
    assert world.partner and world.blurb.startswith("A land of fog")  # (the Partner line isn't in the blurb)
    wisp = world.partners[0]
    assert (wisp.name, wisp.cls, wisp.pronouns) == ("Wisp", "wizard", "they/them")
    assert world.heroes[0].name == "Mara Vell"
    assert world.as_saved()["partner"] is True
    folder = tmp_path / "Partnered Marches"
    (folder / "world.md").write_text((folder / "world.md").read_text().replace("Partner: yes\n", ""))
    _, problems = worlds.read(folder)
    assert any("doesn't say \"Partner: yes\"" in p for p in problems)


def test_the_sheet_showing_is_who_acts_and_the_save_keeps_them_straight(tmp_path):
    s = pair(tmp_path)
    assert s.character.name == "Mara Vell" and s.the_partner.name == "Wisp" and s.hero.name == "Mara Vell"
    out = commands.handle(s, Dice(), "/partner")
    assert "You're playing [b]Wisp[/b], your partner" in out.events[0].text
    assert s.acting == "partner" and s.character.name == "Wisp" and s.hero.name == "Mara Vell"
    assert s.save_path().name.startswith("mara-vell")  # (the game is still the hero's)
    s.save()
    back = GameState.load(s.save_path())
    assert back.acting == "partner" and back.character.name == "Wisp" and back.hero.name == "Mara Vell"
    assert back.to_dict()["character"]["name"] == "Mara Vell" and back.to_dict()["partner"]["name"] == "Wisp"
    with back.acting_as("hero"):
        assert back.character.name == "Mara Vell"
    assert back.character.name == "Wisp"
    commands.handle(back, Dice(), "/partner")
    assert back.acting == "hero" and back.character.name == "Mara Vell"


def test_no_partner_no_flip_and_not_in_a_fight(tmp_path):
    lone = GameState(premade())
    assert commands.handle(lone, Dice(), "/partner").events[0].kind == "error"
    s = pair(tmp_path)
    gm_tools.dispatch(s, Dice(Scripted([10] * 10)), "start_combat", {"enemies": [{"kind": "wolf"}]})
    out = commands.handle(s, Dice(), "/partner")
    assert out.events[0].kind == "error" and "each one's turn" in out.events[0].text and s.acting == "hero"


def test_the_gms_tools_are_the_heros_unless_they_say_for_partner(tmp_path):
    s = pair(tmp_path)
    commands.handle(s, Dice(), "/partner")  # (playing Wisp: the GM's tools still mean the hero)
    gm_tools.dispatch(s, Dice(), "change_inventory", {"item": "rope", "qty": 1, "reason": "found"})
    assert s.hero.find_item("rope").qty == 2 and not s.the_partner.find_item("rope")
    gm_tools.dispatch(s, Dice(), "change_inventory", {"item": "grave salt", "qty": 1, "reason": "a gift",
                                                      "for_partner": True})
    assert s.the_partner.find_item("holy water") and s.acting == "partner"  # (and still playing Wisp)


def test_a_partner_at_0_hp_is_knocked_out_never_dying(tmp_path):
    s = pair(tmp_path)
    text, events = gm_tools.dispatch(s, Dice(Scripted([6] * 20)), "damage_player",
                                     {"dice": "200", "reason": "a falling bell", "for_partner": True})
    wisp = s.the_partner
    assert wisp.hp == 0 and not wisp.death.dead and wisp.death.stable and "unconscious" in wisp.conditions
    assert any("Wisp is knocked out!" in e.text for e in events) and "never dying" in text
    gm_tools.dispatch(s, Dice(), "damage_player", {"dice": "5", "reason": "kicked", "for_partner": True})
    assert wisp.death.failures == 0 and not wisp.death.dead
    events = actions.long_rest(s, Dice())  # (they come round, and rest with the hero)
    assert wisp.hp == wisp.hp_max and "unconscious" not in wisp.conditions
    assert any("Wisp comes round with 1 HP" in e.text for e in events)
    assert any("Wisp rests too" in e.text for e in events)


def test_resting_together_moves_the_clock_once(tmp_path):
    s = pair(tmp_path)
    s.hero.hp, s.the_partner.hp = 5, 3
    s.the_partner.slots_used[0] = 1
    start = s.clock
    actions.long_rest(s, Dice())
    assert s.clock == start + 8 * 60 and s.last_long_rest == s.clock
    assert s.hero.hp == s.hero.hp_max and s.the_partner.hp == s.the_partner.hp_max
    assert s.the_partner.slots_used[0] == 0


def test_the_partner_levels_up_with_the_hero(tmp_path):
    s = pair(tmp_path)
    events = actions.gain_xp(s, 2000, "a hard fight")
    assert s.hero.level == 4 and s.the_partner.level == 4 and s.the_partner.xp == s.hero.xp
    assert any("Wisp[/b] grows with you" in e.text for e in events)


def test_the_partner_makes_the_roll_the_gm_asks_them_for(tmp_path):
    s = pair(tmp_path)  # (Mara: INT 10; Wisp: INT 15 and a wizard's Arcana)
    _, events = gm_tools.dispatch(s, Dice(), "request_roll", {"kind": "check", "stat": "arcana", "dc": 30,
                                                              "who": "Wisp", "reason": "read the sigil"})
    assert s.pending_roll["who"] == "partner" and "from Wisp" in events[0].text and s.acting == "hero"
    with s.acting_as("partner"):
        wisp_bonus = s.character.skill_bonus("arcana")
    out = commands.handle(s, Dice(Scripted([10])), "/check")
    assert any(f"{10 + wisp_bonus}" in e.text for e in out.events) and s.acting == "hero" and not s.pending_roll


def test_the_gm_sees_both_sheets_and_who_the_player_is_playing(tmp_path):
    s = pair(tmp_path)
    commands.handle(s, Dice(), "/partner")
    blocks, _ = user_blocks(s, None, "I read the book", None)
    sheet = blocks[0]["text"]
    assert sheet.index("Mara Vell") < sheet.index("THE HERO'S PARTNER") < sheet.index("Wisp")
    state = next(b["text"] for b in blocks if b["text"].startswith("<state>"))
    assert "The player is playing Wisp (the partner) now" in state


def test_a_new_hero_in_a_world_with_partners_makes_one_too(monkeypatch, tmp_path):
    from quill import state as st
    from quill.gm import GameMaster
    from quill.tui import app as appmod
    from tests.test_tui import check, keys, name_hero, run
    monkeypatch.setattr(appmod, "make_game_master", lambda s, d: GameMaster(s, d, client=None))
    monkeypatch.setattr(st, "SAVE_DIR", tmp_path / "saves")
    monkeypatch.setattr(appmod, "SAVE_DIR", tmp_path / "saves")
    partnered_world(tmp_path)
    shutil.copytree(tmp_path / "Partnered Marches", worlds.make_folder() / "Partnered Marches")
    shutil.copytree(MARCHES, worlds.FOLDER / "The Grey Marches")
    seen = []
    app = appmod.DungeonApp()
    run(app, [keys("1"),  # Partnered Marches (before The Grey Marches)
              keys("1"), name_hero("Mara Vell"), keys("2"),  # (no stories: the heroes; she/her)
              check(lambda a: seen.append((a.screen.title_text, a.screen.options))),
              keys("1"), name_hero("Wisp"), keys("3"),  # (they/them)
              check(lambda a: seen.append(a.query_one(appmod.CharacterSheet).border_title)),
              keys("f3"),
              check(lambda a: seen.append(a.query_one(appmod.CharacterSheet).border_title))])
    assert seen[0] == ("🤝 Choose Mara Vell's partner", ["Scholar: Wisp", "Build your own partner", "Cancel"])
    s = app.state
    assert s.hero.name == "Mara Vell" and s.the_partner.name == "Wisp" and s.the_partner.pronouns == "they/them"
    assert s.the_partner.level == s.hero.level == 3 and s.world["partner"]
    assert seen[1:] == ["Hero", "Partner"] and s.acting == "partner"
