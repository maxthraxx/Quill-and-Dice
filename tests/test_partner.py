"""The hero's partner, in a setting that has them: a second hero made with the first, who levels with them and
that the player plays too. The sheet on the left is who acts (F3 or /partner flips it). At 0 HP a partner is only
knocked out, never dying."""

import shutil

from quill import actions, commands, gm_tools, worlds
from quill.character import premade
from quill.dice import Dice
from quill.gm import user_blocks
from quill.state import GameState
from quill.tui.app import die_label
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
    gm_tools.dispatch(s, Dice(), "request_roll", {"kind": "check", "stat": "arcana", "dc": 30,
                                                  "who": "Wisp", "reason": "read the sigil"})
    assert s.pending_roll["who"] == "partner" and "Wisp rolls" in die_label(s.pending_roll) and s.acting == "hero"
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


# ── Stage B: the partner's own turns in fights ──────────────────────────────

def fight(s, *faces):
    """A fight with a goblin: Mara first, then Wisp, then the goblin (unless the dice say otherwise)."""
    from quill import combat
    d = Dice(Scripted(list(faces) + [10] * 40))
    events = combat.start_combat(s, d, [{"kind": "goblin", "range": "far"}])
    return d, events


def test_the_partner_takes_their_own_turns(tmp_path):
    s = pair(tmp_path)
    d, events = fight(s, 20, 15, 1)  # (initiative: Mara 20, Wisp 15, the goblin 1)
    enc = s.encounter
    assert [c.id for c in enc.combatants][:2] == ["player", "partner"] and enc.partner().name == "Wisp"
    assert any("Wisp's initiative" in e.text for e in events)
    assert enc.current().id == "player" and s.character.name == "Mara Vell" and s.acting == "hero"
    enc.action_used = True  # (Mara has acted)
    out = commands.handle(s, d, "/end")
    assert s.encounter.current().id == "partner" and s.character.name == "Wisp" and s.acting == "partner"
    assert not s.encounter.action_used  # (Wisp's own action)
    assert any("Wisp's turn" in e.text for e in out.events)
    assert commands.handle(s, d, "/partner").events[0].kind == "error" and s.acting == "partner"  # (the turn decides)
    s.encounter.bonus_used = True
    commands.handle(s, d, "/end")  # (the goblin's turn, then Mara's again)
    assert s.encounter.current().id == "player" and s.acting == "hero"
    assert not s.encounter.bonus_used and s.encounter.other["bonus_used"] is True


def test_a_fight_with_a_partner_is_sized_for_two(tmp_path):
    s = pair(tmp_path)
    alone = GameState(premade())
    assert s.fight_budget()[0][1] == 2 * alone.fight_budget()[0][1] and "partner" in s.fight_budget()[1]
    assert s.enemy_limit() == 9


def test_knocked_out_in_a_fight_they_sit_it_out_and_get_up_after(tmp_path):
    from quill import combat
    s = pair(tmp_path)
    d, _ = fight(s, 20, 15, 1)
    with s.acting_as("partner"):
        events = actions.damage_player(s, d, 500)
    assert s.the_partner.hp == 0 and not s.the_partner.death.dead and any("knocked out" in e.text for e in events)
    s.encounter.action_used = True
    commands.handle(s, d, "/end")  # (Wisp's turn is skipped: the goblin's, then Mara's)
    assert s.encounter.current().id == "player" and s.encounter.partner().status == "down"
    assert s.the_partner.death.failures == 0
    events = combat.end_combat(s, "victory")
    assert s.acting == "hero" and s.the_partner.hp == 1 and "unconscious" not in s.the_partner.conditions
    assert any("Wisp comes round with 1 HP" in e.text for e in events)


def test_on_the_partners_turn_the_gms_tools_are_theirs(tmp_path):
    s = pair(tmp_path)
    d, _ = fight(s, 20, 15, 1)
    s.encounter.action_used = True
    commands.handle(s, d, "/end")
    hero_hp, wisp_hp = s.hero.hp, s.the_partner.hp
    gm_tools.dispatch(s, d, "damage_player", {"dice": "3", "reason": "a falling stone"})
    assert s.the_partner.hp == wisp_hp - 3 and s.hero.hp == hero_hp and s.acting == "partner"
    gm_tools.dispatch(s, d, "heal_player", {"dice": "1", "reason": "a draught"})
    assert s.the_partner.hp == wisp_hp - 2


def test_a_save_mid_fight_keeps_each_ones_turn(tmp_path):
    s = pair(tmp_path)
    d, _ = fight(s, 20, 15, 1)
    s.encounter.action_used = True
    commands.handle(s, d, "/end")
    s.encounter.bonus_used = True  # (Wisp's bonus action, on Wisp's turn)
    s.save()
    back = GameState.load(s.save_path())
    assert back.acting == "partner" and back.character.name == "Wisp" and back.encounter.current().id == "partner"
    assert back.encounter.bonus_used and not back.encounter.action_used
    assert back.encounter.other["action_used"] is True  # (Mara's, set aside)
    with back.acting_as("hero"):
        assert back.encounter.action_used and not back.encounter.bonus_used


def test_monsters_go_for_the_partner_too(tmp_path):
    from quill import combat
    s = pair(tmp_path)
    fight(s, 20, 15, 1)
    s.hero.hp = 0  # (Mara down: the goblin can only go for Wisp)
    assert combat._goes_for_partner(s, Dice(), s.encounter.enemies()[0])
    s.hero.hp = 10
    rolls = {combat._goes_for_partner(s, Dice(Scripted([n])), s.encounter.enemies()[0]) for n in (1, 2)}
    assert rolls == {True, False}  # (one in two: Mara or Wisp)


def test_on_the_partners_turn_the_gm_can_still_mean_the_hero(tmp_path):
    s = pair(tmp_path)
    d, _ = fight(s, 20, 15, 1)
    s.encounter.action_used = True
    commands.handle(s, d, "/end")
    hero_hp = s.hero.hp
    gm_tools.dispatch(s, d, "damage_player", {"dice": "2", "reason": "a dart from the dark", "for_partner": False})
    assert s.hero.hp == hero_hp - 2 and s.acting == "partner"


# ── Telling it about the partner, their creatures, their turns ──────────────

def test_what_happens_to_the_one_not_being_played_is_told_about_them():
    from quill.voice import told_about
    line = "⚠ You are prone. You're on the ground. Attacks against you have advantage. You drop and fall."
    assert told_about(line, "Wisp", "they/them") == ("⚠ Wisp is prone. They're on the ground. Attacks against "
                                                       "them have advantage. They drop and fall.")
    assert told_about(line, "Wisp", "she/her") == ("⚠ Wisp is prone. She is on the ground. Attacks against her "
                                                     "have advantage. She drops and falls.")
    assert told_about("Bite vs your AC 12 · HIT", "Wisp", "xe/xem") == "Bite vs Wisp's AC 12 · HIT"
    assert told_about("You can't move or act.", "Wisp", "she/her") == "Wisp can't move or act."


def test_a_monster_going_for_the_partner_tells_it_about_them(tmp_path):
    from quill import combat
    s = pair(tmp_path)
    d, _ = fight(s, 20, 15, 1)
    goblin = s.encounter.enemies()[0]
    goblin.range = "close"
    d.rng.faces[:] = [20] + [6] * 10  # (a hit)
    with s.acting_as("partner"):
        events = combat._about_partner(s, combat.monster_turn(s, d, goblin))
    text = " ".join(e.text for e in events)
    assert "Wisp's AC" in text and " your " not in text.lower() and s.the_partner.hp < s.the_partner.hp_max


def test_on_the_partners_turn_what_the_gm_does_to_the_hero_is_told_about_them(tmp_path):
    s = pair(tmp_path)
    d, _ = fight(s, 20, 15, 1)
    s.encounter.action_used = True
    commands.handle(s, d, "/end")  # (Wisp's turn: the sheet showing is Wisp's)
    _, events = gm_tools.dispatch(s, d, "set_condition", {"condition": "prone", "active": True, "for_partner": False})
    text = " ".join(e.text for e in events)
    assert "prone" in s.hero.conditions and "Mara Vell is prone" in text and "You are" not in text


def test_whatever_would_kill_a_hero_only_knocks_a_partner_out(tmp_path):
    s = pair(tmp_path)
    with s.acting_as("partner"):
        events = actions._exhaustion(s, 6)
        assert s.character.exhaustion == 5 and s.character.hp == 0 and not s.character.death.dead
        assert any("knocked out" in e.text for e in events)
        s.character.hp = 5
        events = actions.drain_max_hp(s, 500, "A wight's Life Drain")
        assert not s.character.death.dead and s.character.hp == 0 and s.character.hp_max == 1
        s.character.death.dead = True  # (anything else, ever: never gone for good)
    assert not s.the_partner.death.dead and s.the_partner.hp == 0


def test_the_partners_creatures_fight_right_after_them_and_are_theirs(tmp_path):
    from quill import combat
    s = pair(tmp_path)
    s.the_partner.summons = [{"spell": "giant insect", "name": "Giant Wasp", "kind": "giant insect", "slot": 4,
                              "choice": "wasp", "hp": 30, "until": None}]
    d, _ = fight(s, 20, 15, 1)
    order = [c.id for c in s.encounter.combatants]
    wasp = next(a for a in s.encounter.allies() if a.name == "Giant Wasp")
    assert order.index(wasp.id) == order.index("partner") + 1 and wasp.flags["summoned"][2] == "partner"
    assert s.acting == "hero"
    combat.damage_ally(s, d, wasp, 500, "fire")
    assert wasp.status == "dead" and s.the_partner.summons == []


def test_until_your_next_turn_means_the_next_turn_of_whoever_did_it(tmp_path):
    from quill import combat
    s = pair(tmp_path)
    d, _ = fight(s, 20, 15, 1)
    s.encounter.action_used = True
    commands.handle(s, d, "/end")  # (Wisp's turn)
    goblin = s.encounter.enemies()[0]
    goblin.hp = goblin.hp_max = 500
    combat._flag(s, goblin, "dazzle", "end")  # (Color Spray's: until the end of Wisp's next turn)
    assert goblin.flags["dazzle"][2] == "partner"
    s.encounter.action_used = True
    commands.handle(s, d, "/end")  # (the goblin's turn, then Mara's)
    assert s.acting == "hero"
    s.encounter.action_used = True
    commands.handle(s, d, "/end")  # (the end of Mara's turn doesn't end it)
    assert s.acting == "partner" and "dazzle" in goblin.flags
    s.encounter.action_used = True
    commands.handle(s, d, "/end")  # (the end of Wisp's does)
    assert "dazzle" not in goblin.flags


def test_a_world_and_its_ready_made_heroes_can_say_what_gear_they_start_with(tmp_path):
    folder = tmp_path / "Partnered Marches"
    partnered_world(tmp_path)
    world_md = (folder / "world.md").read_text().replace("Partner: yes\n", "Partner: yes\nStarting gear: Hooded "
                                                          "Lantern, 2 Torches\n")
    (folder / "world.md").write_text(world_md)
    heroes = (folder / "heroes.md").read_text().replace("Abilities: STR 8,", "Gear: rope x2\nAbilities: STR 8,")
    (folder / "heroes.md").write_text(heroes)
    world, problems = worlds.read(folder)
    assert problems == [] and world.gear == [("hooded lantern", 1), ("torch", 2)]
    wisp = world.partners[0]
    assert wisp.gear == [("rope", 2)] and "rope" not in wisp.backstory.lower()
    plain = worlds.make_hero(world.heroes[0])  # (Mara's own kit: no hooded lantern)
    s = GameState(worlds.make_hero(world.heroes[0]))
    s.partner = worlds.make_hero(wisp)
    worlds.begin(s, world)
    torches = plain.find_item("torch").qty if plain.find_item("torch") else 0
    assert not plain.find_item("hooded lantern") and s.hero.find_item("hooded lantern")
    assert s.hero.find_item("torch").qty == torches + 2 and s.the_partner.find_item("hooded lantern")
    assert s.the_partner.find_item("rope").qty >= 2
    (folder / "world.md").write_text(world_md.replace("2 Torches", "Revolver, Vorpal Sword, Moon Rocks"))
    s.hero.items = []
    _, problems = worlds.read(folder)
    assert any("modern gun" in p for p in problems) and any("too rare" in p for p in problems)
    assert any("doesn't know any gear called \"Moon Rocks\"" in p for p in problems)


# ── Upgrades: a partner is code ─────────────────────────────────────────────

def test_each_upgrade_is_the_feat_it_copies_and_comes_out_cleanly(tmp_path, monkeypatch):
    from quill import upgrades
    s = pair(tmp_path)
    wisp = s.the_partner
    assert upgrades.slots(wisp) == 2 and wisp.level == 3
    monkeypatch.setattr(actions, "ask_choice", lambda title, body, options: 0)  # (slots full: out goes the first)
    with s.acting_as("partner"):
        hp, init = wisp.hp_max, sum(v for _, v in wisp.initiative_parts())
        for item in ("toughness module", "Reflex Module", "firewall module (Constitution)", "targeting module",
                     "focus module", "night vision module", "program module (cleric)", "toughness module"):
            wisp.add_item(upgrades.label(*upgrades.upgrade_of(item)))
        out = upgrades.install(s, "toughness module")
        assert wisp.hp_max == hp + 6 and wisp.has_feat("tough") and "6 more max HP" in out[0].text
        upgrades.install(s, "reflex module")
        assert sum(v for _, v in wisp.initiative_parts()) == init + wisp.prof and wisp.has_feat("alert")
        assert "tough" not in wisp.feats  # (the feats are the upgrades', not their own)
        out = upgrades.install(s, "firewall module (con)")  # (out goes the Toughness Module, and its HP)
        assert "Toughness Module removed" in out[0].text and wisp.hp_max == hp and not wisp.has_feat("tough")
        assert "CON" in wisp.save_profs and "Constitution saving throws" in out[1].text
        wisp.sanitize()
        assert "CON" in wisp.save_profs  # (a save keeps it)
        upgrades.install(s, "targeting module")  # (out goes the Reflex Module)
        assert wisp.upgrades == ["firewall module (con)", "targeting module"] and not wisp.has_feat("alert")
        upgrades.install(s, "focus module")  # (out goes the Firewall: the save goes with it)
        assert "CON" not in wisp.save_profs and wisp.has_feat("war caster") and wisp.has_feat("archery")
        refused = upgrades.install(s, "program module (cleric)")  # (a Sage: Magic Initiate (Wizard) already)
        assert refused[0].kind == "error" and "one is all anyone gets" in refused[0].text
        wisp.feats.remove("magic initiate (wizard)")
        spells = list(wisp.spells)
        upgrades.install(s, "program module (cleric)")  # (out goes the Targeting Module)
        assert {"guidance", "sacred flame", "bless"} <= set(wisp.spells) and wisp.uses_left("magic initiate") == 1
        upgrades.install(s, "night vision module")  # (out goes the Focus Module)
        assert wisp.darkvision == 60 and not wisp.has_feat("war caster")
        upgrades.install(s, "toughness module")  # (out goes the Program Module, and its spells)
        assert wisp.upgrades == ["night-vision module", "toughness module"] and wisp.spells == spells
        assert wisp.hp_max == hp + 6


def test_upgrade_files_are_gear_the_gm_and_settings_know():
    from quill import upgrades
    from quill.data import equipment as E
    assert "+2 max HP" in E.describe("toughness module") and "skill" in E.describe("skill module (stealth)")
    assert worlds._gear("firewall module (wisdom)") == ("firewall module (wis)", [])
    assert upgrades.shown("firewall module (wis)") == "Firewall Module (WIS)"
    assert upgrades.upgrade_of("program module (bard)") is None and upgrades.upgrade_of("skill module (x)") is None


def test_a_toughness_module_keeps_giving_at_each_level_up(tmp_path, monkeypatch):
    from quill import upgrades
    s, plain = pair(tmp_path), pair(tmp_path / "plain")
    s.the_partner.add_item("toughness module")
    with s.acting_as("partner"):
        upgrades.install(s, "toughness module")
    monkeypatch.setattr(actions, "ask_choice", lambda title, body, options: len(options) - 1)  # (the usual picks)
    for game in (s, plain):
        actions.gain_xp(game, 2700 - game.hero.xp)  # (level 4, the partner too)
    assert s.the_partner.level == plain.the_partner.level == 4
    assert s.the_partner.hp_max - plain.the_partner.hp_max == 2 * 4  # (2 for every level, this one too)


def test_on_the_partners_turn_the_gm_is_told_it_is_theirs_and_how_they_are(tmp_path):
    s = pair(tmp_path)
    d, _ = fight(s, 20, 15, 1)
    s.encounter.action_used = True
    commands.handle(s, d, "/end")  # (Wisp's turn)
    s.character.hp -= 5
    blocks, _ = user_blocks(s, None, "I cast a spell", None)
    state = next(b["text"] for b in blocks if b["text"].startswith("<state>"))
    assert "Wisp's turn (the partner): player's turn (action free" in state and "Mara Vell's turn" not in state
    assert state.index("PC: Mara Vell") < state.index("PARTNER: Wisp") and "HP 15/20" in state


def test_enemies_named_by_the_gm_keep_their_names(tmp_path):
    from quill import combat
    s = pair(tmp_path)
    combat.start_combat(s, Dice(), [{"kind": "program", "name": "Security Drone", "custom": {"hp": 10}},
                                    {"kind": "program", "name": "Glitch", "custom": {"hp": 10}}])
    names = [e.name for e in s.encounter.enemies()]
    ids = [e.id for e in s.encounter.enemies()]
    assert sorted(names) == ["Glitch", "Security Drone"] and len(set(ids)) == 2
