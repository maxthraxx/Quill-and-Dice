"""The example settings and stories: a new folder gets them all; an update's new ones arrive once each later."""

from quill import stories, worlds


def test_an_updates_new_example_story_arrives_once(monkeypatch, tmp_path):
    examples = tmp_path / "examples"
    examples.mkdir()
    (examples / "the-drowned-bell.md").write_text("# The Drowned Bell\nOld.\n")
    monkeypatch.setattr(stories, "EXAMPLES", examples)
    stories.FOLDER.mkdir(parents=True, exist_ok=True)  # (a folder from before the game kept count: the bell deleted)
    stories.make_folder()
    assert not (stories.FOLDER / "the-drowned-bell.md").exists()  # (stays deleted)
    (examples / "new-case.md").write_text("# New Case\nNew.\n")  # (an update adds one)
    stories.make_folder()
    assert (stories.FOLDER / "new-case.md").exists()
    (stories.FOLDER / "new-case.md").unlink()
    stories.make_folder()
    assert not (stories.FOLDER / "new-case.md").exists()  # (deleted: not put back)
    assert [s.title for s in stories.found()] == []


def test_an_updates_new_example_setting_arrives_once(monkeypatch, tmp_path):
    examples = tmp_path / "examples"
    (examples / "Fantasy").mkdir(parents=True)
    (examples / "Fantasy" / "world.md").write_text("# Fantasy\nThe usual.\n")
    monkeypatch.setattr(worlds, "EXAMPLES", examples)
    worlds.make_folder()  # (a new folder: everything)
    assert (worlds.FOLDER / "Fantasy" / "world.md").exists()
    (examples / "Solace").mkdir()
    (examples / "Solace" / "world.md").write_text("# Solace\nA city.\n")
    worlds.make_folder()
    assert (worlds.FOLDER / "Solace" / "world.md").exists()
    assert sorted(f.world.title for f in worlds.found()) == ["Fantasy", "Solace"]


def test_solace_bay_and_its_story_load_cleanly():
    """The shipped Solace Bay setting and its first story. (The story's problems are counted, never shown: its
    secret parts are spoilers.)"""
    from pathlib import Path
    world, problems = worlds.read(Path(worlds.__file__).parent / "data" / "settings" / "Solace Bay")
    assert problems == []
    assert world.partner and world.hacking and world.guns and len(world.partners) == 4
    detective = world.heroes[0]
    assert [n for n, _ in detective.names] == ["Ruth Calder", "Gideon Brandt", "Rowan Sato"]
    assert detective.classes == ["rogue", "fighter", "monk", "barbarian"]
    text = (Path(stories.__file__).parent / "data" / "stories" / "the-wexley-case.md").read_text(encoding="utf-8")
    story, problems = stories.parse(text, "the-wexley-case.md")
    count = len(problems)
    assert count == 0
    assert story.setting == "Solace Bay" and stories.fits(story, world) and not story.keep_going
    answers = [len(a) for _, a in story.mysteries]
    assert answers == [5]
