"""A setting's limits on who heroes and partners can be: "Hero classes: Fighter, Rogue" and "Hero species: Human"
(say, a world where only partners use magic), and the same for partners."""

import json
import shutil

from quill import creation, naming, worlds
from quill.state import GameState
from tests.test_partner import PARTNERS
from tests.test_worlds import MARCHES


def limited(tmp_path, lines, partner=True):
    folder = tmp_path / "Limited Marches"
    shutil.copytree(MARCHES, folder)
    head = ("Partner: yes\n" if partner else "") + lines
    (folder / "world.md").write_text((folder / "world.md").read_text().replace("\n", "\n" + head, 1))
    if partner:
        (folder / "heroes.md").write_text((folder / "heroes.md").read_text() + PARTNERS)
    return worlds.read(folder)


def offered(step, who):
    """The options a creation step shows (without Back), for a hero or a partner."""
    seen = []

    def ask(title, body, options):
        seen.append(options[:-1])
        return len(options) - 1  # (Back: just looking)
    c = {"who": who}
    went = step(c, ask, None)
    return seen[0] if seen else c, went


def test_a_setting_limits_its_heroes_classes_and_species(tmp_path):
    world, problems = limited(tmp_path, "Hero classes: Fighter, Rogue, Hunter\nHero species: Marcher\n")
    assert problems == [], problems
    assert world.only == {"hero": {"class": ["fighter", "rogue", "ranger"], "species": ["human"]}}
    saved = world.as_saved()
    assert saved["only"]["hero"]["species"] == ["human"]
    s = GameState(worlds.make_hero(world.heroes[0]))
    worlds.begin(s, world)
    back = GameState.from_dict(json.loads(json.dumps(s.to_dict())))
    assert back.world["only"] == saved["only"]


def test_wrong_lines_are_explained(tmp_path):
    _, problems = limited(tmp_path / "a", "Hero classes: Fighter, Rogue\n")  # (Mara Vell is a Hunter)
    assert any("Mara Vell: a hero here can't be a Hunter" in p and "Sellsword, Cutpurse" in p
               for p in problems), problems
    _, problems = limited(tmp_path / "b", "Partner classes: Fighter\n")  # (Wisp is a Scholar)
    assert any("Wisp: a partner here can't be a Scholar" in p for p in problems), problems
    _, problems = limited(tmp_path / "c", "Partner classes: Fighter, Scholar\n", partner=False)
    assert any("doesn't say \"Partner: yes\"" in p for p in problems), problems
    _, problems = limited(tmp_path / "d", "Hero classes: Fighter, Netrunner\n")
    assert any("Netrunner" in p for p in problems), problems
    _, problems = limited(tmp_path / "e", "Hero classes: Hunter, Monk\n")
    assert any("Monk is listed as Not in this world" in p for p in problems), problems


def test_building_a_hero_offers_only_what_heroes_can_be_but_a_partner_anything(tmp_path):
    world, problems = limited(tmp_path, "Hero classes: Fighter, Rogue, Hunter\nHero species: Marcher\n")
    assert problems == []
    naming.use(world.as_saved())
    try:
        classes, _ = offered(creation._class, "hero")
        assert sorted(classes) == ["Cutpurse", "Hunter", "Sellsword"], classes
        c, went = offered(creation._species, "hero")
        assert went is None and c["species"] == "human"  # (only human: nothing to ask)
        partner_classes, _ = offered(creation._class, "partner")
        assert "Scholar" in partner_classes or "More ▶" in partner_classes
        species, _ = offered(creation._species, "partner")
        assert len(species) > 1
    finally:
        naming.use(None)


def test_the_gm_is_told_the_limits(tmp_path):
    world, _ = limited(tmp_path, "Hero classes: Fighter, Rogue, Hunter\nHero species: Marcher\n")
    s = GameState(worlds.make_hero(world.heroes[0]))
    worlds.begin(s, world)
    text = worlds.gm_text(s)
    assert "heroes can only be these (D&D names): classes fighter, rogue, ranger; species human" in text


MODELS = ("\n## Partner models\n- Human = Standard model: an all-rounder\n- Halfling = Pocket model: small and "
          "lucky\n")


def test_partner_models_rename_a_species_for_partners_only(tmp_path):
    folder = tmp_path / "Model Marches"
    shutil.copytree(MARCHES, folder)
    (folder / "world.md").write_text((folder / "world.md").read_text().replace("\n", "\nPartner: yes\n", 1))
    partners = PARTNERS.replace("Scholar, Marcher, Archivist", "Scholar, Pocket model, Archivist")
    (folder / "heroes.md").write_text((folder / "heroes.md").read_text() + MODELS + partners)
    world, problems = worlds.read(folder)
    assert problems == [], problems
    assert world.models["halfling"] == ["Pocket model", "small and lucky"]
    wisp = world.partners[0]
    assert wisp.species == "halfling" and wisp.partner
    s = GameState(worlds.make_hero(world.heroes[0]))
    s.partner = worlds.make_hero(wisp)
    worlds.begin(s, world)
    assert s.partner.is_partner and not s.character.is_partner
    assert s.partner.summary_line.startswith("Pocket model Scholar 3")
    assert "Pocket model traits" in s.partner.gm_sheet()
    assert not s.character.summary_line.startswith("Standard")  # (Mara is a Marcher: a hero keeps the species)
    assert "halfling = Pocket model (small and lucky)" in worlds.gm_text(s)
    back = GameState.from_dict(json.loads(json.dumps(s.to_dict())))
    assert back.partner.is_partner and back.partner.summary_line.startswith("Pocket model")
    naming.use(world.as_saved())
    try:
        species, _ = offered(creation._species, "partner")
        assert "Pocket model" in species and "Standard model" in species
        hero_species, _ = offered(creation._species, "hero")
        assert "Pocket model" not in hero_species and "Hillfolk" in hero_species
    finally:
        naming.use(None)


def test_partner_models_are_checked(tmp_path):
    folder = tmp_path / "Bad Models"
    shutil.copytree(MARCHES, folder)
    (folder / "heroes.md").write_text((folder / "heroes.md").read_text() + "\n## Partner models\n- Robot = Tin "
                                      "model\n- Dwarf = Security model\n")
    _, problems = worlds.read(folder)
    assert any("Robot" in p for p in problems) and any("Partner: yes" in p for p in problems), problems


VERSIONS = ("\n### Ruth Calder (she/her) / Gideon Brandt (he/him) / Rowan Sato (they/them)\n"
            "Cutpurse or Sellsword or Hunter, Marcher, Gravedigger\n"
            "Hunter abilities: STR 12, DEX 15, CON 13, INT 10, WIS 14, CHA 8\n"
            "A detective with not much to do.\n")


def versioned(tmp_path, extra=VERSIONS):
    folder = tmp_path / "Versioned Marches"
    shutil.copytree(MARCHES, folder)
    (folder / "heroes.md").write_text((folder / "heroes.md").read_text() + extra)
    return worlds.read(folder)


def test_a_ready_made_hero_with_a_name_for_each_pronoun_and_a_choice_of_class(tmp_path):
    world, problems = versioned(tmp_path)
    assert problems == [], problems
    h = world.heroes[-1]
    assert h.names == [["Ruth Calder", "she/her"], ["Gideon Brandt", "he/him"], ["Rowan Sato", "they/them"]]
    assert h.classes == ["rogue", "fighter", "ranger"] and h.name == "Ruth Calder"
    assert h.class_abilities["ranger"]["DEX"] == 15 and h.class_abilities["rogue"]["DEX"] == 15  # (the game's own)
    gideon = worlds.make_hero(h, who=1, cls="fighter")
    assert (gideon.name, gideon.pronouns, gideon.cls) == ("Gideon Brandt", "he/him", "fighter")
    assert gideon.abilities["STR"] >= 15  # (a fighter's usual scores)
    rowan = worlds.make_hero(h, "Ro", who=2, cls="ranger")
    assert (rowan.name, rowan.pronouns, rowan.abilities["WIS"]) == ("Ro", "they/them", 14)
    plain = worlds.make_hero(world.heroes[0])
    assert plain.name == "Mara Vell" and plain.pronouns == "she/her"  # (the old way still works)


def test_versions_are_checked(tmp_path):
    _, problems = versioned(tmp_path / "a", VERSIONS.replace("or Hunter", "or Monk"))
    assert any("monk is listed as Not in this world" in p for p in problems), problems
    _, problems = versioned(tmp_path / "b", VERSIONS.replace("Hunter abilities", "Wizard abilities"))
    assert any("isn't one of their classes" in p for p in problems), problems
    _, problems = versioned(tmp_path / "c", VERSIONS.replace("DEX 15, CON 13", "DEX 18, CON 13"))
    assert any("(for Ranger)" in p for p in problems), problems


def test_the_app_asks_the_pronouns_then_the_class(monkeypatch, tmp_path):
    from quill import state as st
    from quill import stories
    from quill.gm import GameMaster
    from quill.tui import app as appmod
    from tests.test_tui import check, keys, name_hero, run
    monkeypatch.setattr(appmod, "make_game_master", lambda s, d: GameMaster(s, d, client=None))
    monkeypatch.setattr(st, "SAVE_DIR", tmp_path / "saves")
    monkeypatch.setattr(appmod, "SAVE_DIR", tmp_path / "saves")
    monkeypatch.setattr(worlds, "EXAMPLES", worlds.Path(worlds.__file__).parent / "data" / "settings")
    folder = worlds.make_folder() / "The Grey Marches"
    shutil.copytree(MARCHES, folder)
    (folder / "heroes.md").write_text((folder / "heroes.md").read_text() + VERSIONS)
    stories.make_folder()
    seen = []
    app = appmod.DungeonApp()
    look = check(lambda a: seen.append((a.screen.title_text, a.screen.options)))
    run(app, [keys("3"), look, keys("2"),  # (the Grey Marches: no stories for it, so its heroes; the detective)
              look, keys("2"), look, keys("2"), name_hero("Gideon Brandt")])
    assert seen[0][1][1] == "Gravedigger: Ruth / Gideon / Rowan"
    assert seen[1] == ("👤 Who are they?", ["Ruth Calder (she/her)", "Gideon Brandt (he/him)",
                                            "Rowan Sato (they/them)", "◀ Back"])
    assert seen[2][0] == "⚔ Which class?" and seen[2][1][:3] == ["Cutpurse", "Sellsword", "Hunter"]
    ch = app.state.character
    assert (ch.name, ch.pronouns, ch.cls) == ("Gideon Brandt", "he/him", "fighter")


def test_a_partner_models_versions_are_asked_without_the_fantasy():
    seen = []

    def ask(title, body, options):
        seen.append((title, body, options))
        return 0
    assert creation._lineage(ask, "elf", "Scout model") == "drow"
    assert seen[-1][0] == "🤖 Scout model"
    assert seen[-1][2][:3] == ["Night", "Extra program", "Fast"]
    assert "1. Night: darkvision out to 120 feet." in seen[-1][1]
    assert "3. Fast: moves faster (35 ft speed)." in seen[-1][1]
    assert not any("Elf" in o or "Drow" in o for o in seen[-1][2]) and "Elf" not in seen[-1][1]
    assert creation._lineage(ask, "tiefling", "Grey") == "abyssal"
    assert seen[-1][2][:3] == ["Malware build", "Drain build", "Overheat build"]
    assert "poison" in seen[-1][1] and "Toxin" not in seen[-1][1] and "Decay" not in seen[-1][1]
    assert creation._lineage(ask, "dragonborn", "Burst") == "black"  # (acid: one question, no colours)
    assert "burst" in seen[-1][1] and seen[-1][0] == "🤖 Burst model" and len(seen) == 3
    assert creation._lineage(ask, "goliath", "Heavy") == "cloud" and "built in" in seen[-1][1]


def test_a_partner_models_traits_are_told_as_a_machines():
    from quill import commands
    from quill.character import build_character
    naming.use({"models": {"elf": ["Scout", "sees in the dark"], "dragonborn": ["Burst", "bursts"]}})
    try:
        scores = {"STR": 8, "DEX": 14, "CON": 13, "INT": 15, "WIS": 12, "CHA": 10}
        byte = build_character("Byte", "elf", "wizard", scores, level=5, background="sage", lineage="drow")
        byte.is_partner = True
        text = commands.features_text(byte)
        assert "Version (Night)" in text and "Hard to take over" in text and "Elven" not in text
        hero = build_character("Ana", "elf", "wizard", scores, level=5, background="sage", lineage="drow")
        assert "Elven Lineage (Drow)" in commands.features_text(hero)  # (a hero keeps the species' own)
        zap = build_character("Zap", "dragonborn", "wizard", scores, level=5, background="sage", lineage="blue")
        zap.is_partner = True
        text = commands.features_text(zap)
        assert "Burst type (Lightning)" in text and "wings" not in text and "ancestry" not in text
    finally:
        naming.use(None)


def test_a_world_can_have_its_own_word_for_partners(tmp_path):
    from quill import commands
    from quill.dice import Dice
    world, problems = limited(tmp_path, "Partner name: Familiar\n")
    assert problems == [] and world.partner_name == "Familiar"
    s = GameState(worlds.make_hero(world.heroes[0]))
    s.partner = worlds.make_hero(world.partners[0])
    worlds.begin(s, world)
    try:
        assert naming.in_text("Choose your partner. PARTNER. Partners help.") == \
            "Choose your Familiar. FAMILIAR. Familiars help."
        assert naming.in_text("F3 or /partner flips back; for_partner true") == "F3 or /partner flips back; " \
                                                                                 "for_partner true"
        commands.handle(s, Dice(), "/familiar")  # (the world's word works as the command too)
        assert s.acting == "partner"
        assert "Here partners are called Familiars" in worlds.gm_text(s)
        back = GameState.from_dict(json.loads(json.dumps(s.to_dict())))
        assert back.world["partner_name"] == "Familiar"
    finally:
        naming.use(None)
    assert naming.in_text("your partner") == "your partner"  # (a world without one: unchanged)
    _, problems = limited(tmp_path / "b", "Partner name: two words\n")
    assert any("should be one word" in p for p in problems), problems


def test_a_setting_can_rename_subclasses(tmp_path):
    folder = tmp_path / "Sub Marches"
    shutil.copytree(MARCHES, folder)
    (folder / "heroes.md").write_text((folder / "heroes.md").read_text().replace(
        "## Backgrounds", "## Subclasses\n- Hunter = Fog-stalker\n- Life = Lamp-keeper\n\n## Backgrounds", 1))
    world, problems = worlds.read(folder)
    assert problems == [], problems
    s = GameState(worlds.make_hero(world.heroes[0]))  # (Mara Vell: a Hunter (ranger) of the Hunter subclass)
    worlds.begin(s, world)
    try:
        assert "(Fog-stalker)" in s.character.summary_line
        assert "subclass: life domain = Lamp-keeper" in worlds.gm_text(s)
    finally:
        naming.use(None)
    (folder / "heroes.md").write_text((folder / "heroes.md").read_text().replace("Life = ", "Necromancy = "))
    _, problems = worlds.read(folder)
    assert any("subclass called" in p for p in problems), problems


def test_hero_magic_no_turns_a_heros_magic_initiate_into_skilled(tmp_path):
    from quill.character import build_character
    world, problems = limited(tmp_path, "Hero magic: no\nBackground question: What did you do before the war?\n")
    assert problems == [] and world.hero_magic is False
    s = GameState(worlds.make_hero(world.heroes[0]))
    worlds.begin(s, world)
    scores = {"STR": 15, "DEX": 14, "CON": 13, "INT": 12, "WIS": 10, "CHA": 8}
    try:
        hero = build_character("A", "human", "fighter", scores, level=3, background="acolyte")
        assert "magic initiate (cleric)" not in hero.feats and hero.spells == []
        plain = build_character("B", "human", "fighter", scores, level=3, background="soldier")
        assert len(hero.skill_profs) == len(plain.skill_profs) + 3  # (Skilled twice: human and background)
        mate = build_character("C", "human", "cleric", scores, level=3, background="acolyte", who="partner")
        assert "magic initiate (cleric)" in mate.feats  # (partners keep their magic)
        seen = []
        creation._background({"who": "hero"}, lambda title, body, options: seen.append(body), None)
        assert seen[0].startswith("What did you do before the war?") and "feat Magic Initiate" not in seen[0]
        back = GameState.from_dict(json.loads(json.dumps(s.to_dict())))
        assert back.world["hero_magic"] is False
        assert back.world["background_question"] == "What did you do before the war?"
    finally:
        naming.use(None)
    assert "magic initiate (cleric)" in build_character("D", "human", "fighter", scores, background="acolyte").feats
    _, problems = limited(tmp_path / "b", "Background question: no question mark\n")
    assert any("should be a question" in p for p in problems), problems


def test_a_ready_made_hero_can_have_a_label():
    from pathlib import Path
    world, problems = worlds.read(Path(worlds.__file__).parent / "data" / "settings" / "Solace Bay")
    assert problems == []
    hero = world.heroes[0]
    assert hero.label == "Investigator" and hero.background == "criminal"


def test_a_setting_can_rename_skills(tmp_path):
    from quill import commands, rules
    folder = tmp_path / "Skill Marches"
    shutil.copytree(MARCHES, folder)
    (folder / "heroes.md").write_text((folder / "heroes.md").read_text().replace(
        "## Backgrounds", "## Skills\n- Arcana = Tech: how machines work.\n\n## Backgrounds", 1))
    world, problems = worlds.read(folder)
    assert problems == [], problems
    s = GameState(worlds.make_hero(world.heroes[0]))
    worlds.begin(s, world)
    try:
        assert rules.titled("arcana") == "Tech"
        assert rules.resolve_stat("tech") == ("skill", "arcana") == rules.resolve_stat("arcana")
        text = commands._skill_or_ability(s, "tech")
        assert "Tech" in text and "How machines work." in text and "magic" not in text
        assert "skill: arcana = Tech" in worlds.gm_text(s)
    finally:
        naming.use(None)
    assert rules.titled("arcana") == "Arcana"
    (folder / "heroes.md").write_text((folder / "heroes.md").read_text().replace("Arcana = ", "Hacking = "))
    _, problems = worlds.read(folder)
    assert any("skill called" in p for p in problems), problems


def test_a_partner_background_has_its_own_name_and_question(tmp_path):
    folder = tmp_path / "Trained Marches"
    shutil.copytree(MARCHES, folder)
    (folder / "world.md").write_text((folder / "world.md").read_text().replace(
        "\n", "\nPartner: yes\nPartner background question: What was it made for?\n", 1))
    (folder / "heroes.md").write_text((folder / "heroes.md").read_text().replace(
        "## Backgrounds", "## Partner backgrounds\n- Soldier = Guard training: made to protect.\n\n## Backgrounds", 1)
        + PARTNERS)
    world, problems = worlds.read(folder)
    assert problems == [] and world.partner_backgrounds == {"soldier": ["Guard training", "made to protect."]}
    s = GameState(worlds.make_hero(world.heroes[0]))
    worlds.begin(s, world)
    try:
        seen = []
        creation._background({"who": "partner"}, lambda title, body, options: seen.append((body, options)), None)
        assert seen[0][0].startswith("What was it made for?")
        assert "Guard training: made to protect. Raises" in seen[0][0]
        assert "Guard training" in seen[0][1]
        creation._background({"who": "hero"}, lambda title, body, options: seen.append((body, options)), None)
        assert "Guard training" not in seen[1][0] and "What was it made for?" not in seen[1][0]
        from quill.character import build_character
        mate = build_character("C", "human", "fighter", {"STR": 15, "DEX": 14, "CON": 13, "INT": 12, "WIS": 10,
                                                         "CHA": 8}, background="soldier", who="partner")
        mate.is_partner = True
        assert mate.summary_line.endswith("· Guard training")
        assert "- soldier = Guard training (made to protect)" in worlds.gm_text(s)
        back = GameState.from_dict(json.loads(json.dumps(s.to_dict())))
        assert back.world["partner_backgrounds"]["soldier"][0] == "Guard training"
    finally:
        naming.use(None)


def test_a_setting_can_swap_starting_gear():
    from pathlib import Path

    from quill.character import build_character
    world, problems = worlds.read(Path(worlds.__file__).parent / "data" / "settings" / "Solace Bay")
    assert problems == [] and world.swaps["quiver"] == ["", 0] and world.swaps["arrows"] == ["bullets", 30]
    s = GameState(worlds.make_hero(world.heroes[0]))
    worlds.begin(s, world)
    scores = {"STR": 15, "DEX": 14, "CON": 13, "INT": 12, "WIS": 10, "CHA": 8}
    try:
        ruth = worlds.make_hero(world.heroes[0], cls="rogue")  # (the swap gives her a handgun: no second one)
        names = [i.name for i in ruth.inventory]
        assert names.count("handgun") == 1 and ruth.find_item("bullets").qty == 30
        assert not {"shortbow", "arrows", "quiver"} & set(names)
        tracker = build_character("T", "elf", "ranger", scores, level=3, background="soldier", who="partner")
        assert tracker.weapon == "revolver" and "revolver" in tracker.masteries and "longbow" not in tracker.masteries
        assert tracker.find_item("bullets").qty == 60  # (the class's arrows and the background's)
        assert "shortbow becomes handgun" in worlds.gm_text(s) and "quiver becomes nothing" in worlds.gm_text(s)
        back = GameState.from_dict(json.loads(json.dumps(s.to_dict())))
        assert back.world["swaps"]["longbow"] == ["revolver", 0]
    finally:
        naming.use(None)
    assert build_character("R", "human", "rogue", scores).find_item("shortbow")  # (plain D&D: the bow)


def test_a_swap_needs_gear_the_game_knows(tmp_path):
    folder = tmp_path / "Swap Marches"
    shutil.copytree(MARCHES, folder)
    gear = folder / "gear.md"
    gear.write_text((gear.read_text() if gear.exists() else "# Gear\n") + "\n## Swaps\n- Shortbow = Laser gun\n")
    _, problems = worlds.read(folder)
    assert any("Laser gun" in p for p in problems), problems


def test_solace_bays_programs_have_its_own_names_and_a_models_label():
    import re
    from pathlib import Path

    from quill import commands
    from quill.dice import Dice
    world, problems = worlds.read(Path(worlds.__file__).parent / "data" / "settings" / "Solace Bay")
    assert problems == []
    s = GameState(worlds.make_hero(world.partners[0]))  # (Vector: a Logic model, so a forest gnome underneath)
    worlds.begin(s, world)
    try:
        assert naming.shown("Mage Hand") == "Remote Grab" and naming.real("counter-hack", "spell") == "counterspell"
        text = re.sub(r"\[/?[^\]]*\]", "", "\n".join(e.text for e in commands.handle(s, Dice(), "/spells").events))
        assert "Remote Grab" in text and "(Logic model, Animal link" in text and "Gnome" not in text
    finally:
        naming.use(None)
