"""The whole saved game, plus the compact summary sent to the GM."""

from __future__ import annotations

import contextlib
import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import settings
from .character import Character, clean_pronouns
from .data import items as I
from .encounter import Encounter


def _minutes_left(left: int) -> str:
    """'1h 05m left' or '3 minutes left'."""
    h, m = divmod(max(0, left), 60)
    return f"{h}h {m:02d}m left" if h else f"{m} minute{'s' if m != 1 else ''} left"


def _data_dir() -> Path:
    """The player's own folder for the game's files: ~/.local/share/quill-and-dice on Linux, Application Support
    on a Mac, AppData on Windows. Not next to the code: an installed game's folder can be replaced by an update."""
    try:
        from platformdirs import user_data_dir
    except ImportError:  # (textual brings it, so this is only a fallback)
        return Path.home() / ".local" / "share" / "quill-and-dice"
    return Path(user_data_dir("quill-and-dice", appauthor=False))


NOTES_MAX = 5000  # characters in the player's notes (/notes): a couple of pages
GIVEN = ".examples-given"  # (in a settings or stories folder: the examples it has had, one name a line)


def _fingerprint(path: Path) -> str:
    """What's in a file, or a folder's files (a setting), as a short hash: the same text, the same hash."""
    import hashlib
    h = hashlib.sha256()
    files = sorted(p for p in path.rglob("*") if p.is_file() and "__pycache__" not in p.parts) if path.is_dir() \
        else [path] if path.is_file() else []
    for f in files:
        h.update(f.relative_to(path).as_posix().encode() if path.is_dir() else b"")
        h.update(f.read_bytes())
    return h.hexdigest()[:16]


def copy_examples(folder: Path, examples: list[Path], new: bool, before: tuple[str, ...], copy) -> None:
    """Put the game's examples in a player's folder: all of them the first time; then any an update adds (each
    once: one the player deletes stays deleted), and a new version of one the player hasn't changed (their own
    edits are never overwritten). before: the examples there were before the game kept count, which a folder made
    then has had. copy(example, where): copies one in."""
    record = folder / GIVEN
    given: dict[str, str] = {}  # example -> the fingerprint of the version copied in ("": not known)
    try:
        if record.exists():
            for line in record.read_text(encoding="utf-8").splitlines():
                name, _, mark = line.partition("\t")
                if name:
                    given[name] = mark
        elif not new:
            given = dict.fromkeys(before, "")
        for example in examples:
            mine, theirs = folder / example.name, _fingerprint(example)
            if example.name not in given:
                if not mine.exists():
                    copy(example, mine)
                given[example.name] = _fingerprint(mine)
                continue
            if not mine.exists():
                continue  # (deleted: it stays deleted)
            now = _fingerprint(mine)
            if now == theirs:
                given[example.name] = now  # (the same as the game's: up to date)
            elif given[example.name] and now == given[example.name]:  # (unchanged since copied: the new version)
                copy(example, mine)
                given[example.name] = _fingerprint(mine)
        record.write_text("".join(f"{n}\t{m}\n" for n, m in sorted(given.items())), encoding="utf-8")
    except OSError:
        pass


# Where games are saved: the saves folder in the player's data folder, wherever the game is started from or
# installed. The saves setting picks another folder.
SAVE_DIR = Path(settings.get("saves") or _data_dir() / "saves").expanduser()
# Where saves used to be kept (the saves folder next to the code): the game moves any it finds there, once.
OLD_SAVE_DIR = Path(__file__).resolve().parent.parent / "saves"
LOG_LIMIT = 300
# Emoji newer than Unicode 11 that the game used to write into the story, and what it writes now: browsers and older
# terminals measure them differently, which shifts the text after them. Saves from before the change are converted.
NEWER_EMOJI = str.maketrans({"\U0001FA99": "💰", "\U0001FAD9": "🏺", "\U0001FAD0": "🍇",  # coin, jar, blueberries
                             "\U0001FAA8": "🗿", "\U0001FA93": "⚔", "\U0001FAE5": "👤"})  # rock, axe, dotted face


def move_old_saves() -> tuple[list[str], list[str]]:
    """Move everything in the old saves folder into SAVE_DIR: (the names moved, the names left where they were).

    Nothing is ever overwritten: a file whose name is already taken in SAVE_DIR stays in the old folder, which
    is removed once it's empty. Only for the normal saves folder; a folder picked in the settings is left alone.
    """
    old, new = OLD_SAVE_DIR, SAVE_DIR
    moved: list[str] = []
    left: list[str] = []
    if settings.get("saves") or not old.is_dir():
        return moved, left
    try:
        if old.resolve() == new.resolve():
            return moved, left
        new.mkdir(parents=True, exist_ok=True)
        files = sorted(f for f in old.iterdir() if f.is_file())
    except OSError:
        return moved, left
    for f in files:
        target = new / f.name
        try:
            if target.exists():
                left.append(f.name)
                continue
            shutil.move(str(f), str(target))  # (a copy and then a delete, if the folders are on different disks)
            moved.append(f.name)
        except OSError:
            left.append(f.name)
    with contextlib.suppress(OSError):
        old.rmdir()  # (only if it's empty now)
    return moved, left


def save_path_for(name: str) -> Path:
    """Where a hero called this is saved: saves/<name-as-a-slug>.json."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower())[:60].strip("-") or "hero"  # (file names have a length limit)
    return SAVE_DIR / f"{slug}.json"


@dataclass
class Companion:
    """An NPC travelling with the player, who fights beside them. Their HP carries over between fights."""
    name: str
    kind: str  # a monster stat block (e.g. "tough"), or a made-up kind when custom stats are given
    hp: int
    hp_max: int
    custom: dict | None = None  # stats for a creature not in the monster list
    aid: int = 0  # extra max HP from the Aid spell
    prayed: bool = False  # healed by Prayer of Healing since the last long rest
    inspired: int = 0  # a Bardic Inspiration die from the hero (its size), until used or the next rest
    order: str = ""  # the hero's standing order in a fight: "" (as they like), focus, guard, hold or back
    target: str = ""  # for focus: the enemy they go for (its name), until it falls
    played: bool = False  # the player plays their turns in a fight (/control), instead of the game

    @property
    def down(self) -> bool:
        return self.hp <= 0


ORDERS = {  # a companion's standing orders in a fight, until the hero changes them
    "": "fights as they like (your target if they can reach it, otherwise the weakest enemy)",
    "focus": "goes for {target} until it's down",
    "guard": "guards you: goes for whoever attacks you",
    "hold": "stands their ground: strikes anything that comes within reach, and doesn't chase",
    "back": "stays back, out of the fight",
}


def order_text(c: Companion) -> str:
    """A companion's order in words: "goes for the goblin archer until it's down"."""
    return ORDERS.get(c.order, ORDERS[""]).format(target=c.target or "their target")


QUEST_NOTES = 30  # diary entries kept for each quest (the oldest go first)
QUEST_NOTE_MAX = 200


@dataclass
class Quest:
    title: str
    status: str = "active"  # active | completed | failed
    notes: list[str] = field(default_factory=list)  # the quest diary (/quests): "Day 3: Found chalk wards."

    def add_note(self, day: int, text: str) -> None:
        text = " ".join(str(text or "").split())[:QUEST_NOTE_MAX]
        if text:
            self.notes = (self.notes + [f"Day {day}: {text}"])[-QUEST_NOTES:]



ATTITUDES = ("friendly", "indifferent", "hostile")  # (2024 rules: Indifferent is where everyone starts)


@dataclass
class NPC:
    """How a named character in the story feels about the player, kept by the game so it lasts: the GM changes
    it when the player gives them reason, and it gives Advantage or Disadvantage on checks to influence them."""
    name: str
    attitude: str = "indifferent"  # friendly | indifferent | hostile
    why: str = ""  # the latest reason, in a few words ("you saved her brother")
    pronouns: str = ""  # "she/her", "it/its"...: given by the GM, or rolled by the game (meet_person); "" if unknown
    betrayed: bool = False  # the player betrayed them (the GM's call, set_attitude): never Friendly again
    dead: bool = False  # killed in a fight with the player (they were the enemy's person): they stay dead
    # The player brought them into the story (the GM says so when it adds them: "my old friend steps out of the
    # trees"), or they're from the hero's backstory: story only, they never join or fight. Never cleared.
    player_named: bool = False

    @property
    def standing(self) -> str:
        """How they stand with the player, for the GM: "hostile, betrayed", "friendly", "dead"."""
        return "dead" if self.dead else self.attitude + (", betrayed" if self.betrayed else "")

    @property
    def shown(self) -> str:
        """The name as it starts a line: "the miller's son" -> "The miller's son" (kept as the GM wrote it)."""
        return self.name[:1].upper() + self.name[1:]


def _story(saved) -> dict:
    """A saved story, if it has what the game needs (a hand-edited one that doesn't is left out: a random adventure)."""
    if not (isinstance(saved, dict) and isinstance(saved.get("title"), str) and isinstance(saved.get("guide"), str)):
        return {}
    s = {k: saved.get(k, "") for k in ("title", "file", "levels", "blurb", "guide", "quest")}
    s = {k: v if isinstance(v, str) else "" for k, v in s.items()}
    s["end"] = "stop" if saved.get("end") == "stop" else "keep going"
    s["over"] = saved.get("over") is True
    s["people"] = [{"name": p["name"], "attitude": p.get("attitude") if p.get("attitude") in ATTITUDES else
                    "indifferent", "pronouns": p.get("pronouns") if isinstance(p.get("pronouns"), str) else ""}
                   for p in saved.get("people") or [] if isinstance(p, dict) and isinstance(p.get("name"), str)]
    s["mysteries"] = [{"question": m["question"], "answer": m.get("answer") if isinstance(m.get("answer"), str)
                       else ""} for m in saved.get("mysteries") or []
                      if isinstance(m, dict) and isinstance(m.get("question"), str)]
    return s


def _secrets(saved) -> list:
    """The GM's saved secrets that are in the shape the game writes (a hand-edited one that isn't is left out)."""
    return [{"name": x["name"], "answer": x["answer"], "revealed": x.get("revealed") is True}
            for x in saved or [] if isinstance(x, dict) and isinstance(x.get("name"), str) and x["name"].strip()
            and isinstance(x.get("answer"), str) and x["answer"].strip()] if isinstance(saved, list) else []


def _world(saved) -> dict:
    """A saved setting, if it's in the shape the game writes (a hand-edited one that isn't is left out: Fantasy)."""
    from .naming import KINDS
    if not (isinstance(saved, dict) and isinstance(saved.get("title"), str)):
        return {}
    w = {k: saved.get(k) if isinstance(saved.get(k), str) else "" for k in ("title", "folder", "blurb", "guide")}
    w["renames"] = [{"kind": r["kind"], "old": r["old"], "new": r["new"],
                     "note": r.get("note") if isinstance(r.get("note"), str) else "",
                     "also": [a for a in r.get("also") or [] if isinstance(a, str)]}
                    for r in saved.get("renames") or [] if isinstance(r, dict) and r.get("kind") in KINDS
                    and isinstance(r.get("old"), str) and isinstance(r.get("new"), str) and r["new"].strip()]
    removed = saved.get("removed") if isinstance(saved.get("removed"), dict) else {}
    w["removed"] = {k: [n for n in v if isinstance(n, str)] for k, v in removed.items()
                    if k in KINDS and isinstance(v, list)}
    money = saved.get("money") if isinstance(saved.get("money"), dict) else {}
    w["money"] = {k: v for k, v in money.items() if k in ("gp", "sp", "cp") and isinstance(v, str) and v.strip()}
    told = saved.get("descriptions") if isinstance(saved.get("descriptions"), dict) else {}
    w["descriptions"] = {k: {n: d[:1000] for n, d in list(v.items())[:400] if isinstance(n, str) and isinstance(d, str)}
                         for k, v in told.items() if k in ("gear", "spell", "feature") and isinstance(v, dict)}
    said = saved.get("words") if isinstance(saved.get("words"), dict) else {}
    w["words"] = {k: v for k, v in list(said.items())[:40] if isinstance(k, str) and isinstance(v, str)
                  and re.fullmatch(r"[a-z][a-z' -]{0,29}", k) and re.fullmatch(r"[A-Za-z][A-Za-z' -]{0,29}", v)}
    lineages = saved.get("lineages") if isinstance(saved.get("lineages"), dict) else {}
    w["lineages"] = {k: [x for x in v if isinstance(x, str)] for k, v in lineages.items()
                     if isinstance(k, str) and isinstance(v, list)}
    w["partner"] = saved.get("partner") is True
    called = saved.get("partner_name")
    w["partner_name"] = called if isinstance(called, str) and re.fullmatch(r"[A-Za-z][A-Za-z'-]{1,23}", called) else ""
    w["hero_magic"] = saved.get("hero_magic") is not False
    asked = saved.get("background_question")
    w["background_question"] = asked[:120] if isinstance(asked, str) and asked.endswith("?") else ""
    asked = saved.get("partner_question")
    w["partner_question"] = asked[:120] if isinstance(asked, str) and asked.endswith("?") else ""
    trained = saved.get("partner_backgrounds") if isinstance(saved.get("partner_backgrounds"), dict) else {}
    w["partner_backgrounds"] = {k: [str(v[0])[:40], str(v[1])[:200]] for k, v in trained.items()
                                if isinstance(k, str) and isinstance(v, list) and len(v) == 2}
    swaps = saved.get("swaps") if isinstance(saved.get("swaps"), dict) else {}
    w["swaps"] = {k: [str(v[0])[:60], max(0, min(100, int(v[1])))] for k, v in swaps.items()
                  if isinstance(k, str) and isinstance(v, list) and len(v) == 2 and isinstance(v[1], int)}
    w["hacking"] = saved.get("hacking") is True
    w["guns"] = saved.get("guns") is True
    w["hackers"] = [h for h in saved.get("hackers") or [] if isinstance(h, str)] if isinstance(
        saved.get("hackers"), list) else []
    models = saved.get("models") if isinstance(saved.get("models"), dict) else {}
    w["models"] = {k: [v[0], v[1]] for k, v in models.items() if isinstance(k, str) and isinstance(v, list)
                   and len(v) == 2 and all(isinstance(x, str) for x in v) and v[0].strip()}
    only = saved.get("only") if isinstance(saved.get("only"), dict) else {}
    w["only"] = {who: {k: [n for n in v if isinstance(n, str)] for k, v in kinds.items()
                       if k in ("class", "species") and isinstance(v, list)}
                 for who, kinds in only.items() if who in ("hero", "partner") and isinstance(kinds, dict)}
    return w


def _systems(saved) -> dict:
    """The hacked systems from a save, as the game writes them (a hand-edited one that isn't is left out)."""
    from .hacking import FAILS, LEVELS
    out = {}
    for key, s in (saved.items() if isinstance(saved, dict) else []):
        if not (isinstance(key, str) and isinstance(s, dict) and s.get("level") in LEVELS
                and isinstance(s.get("name"), str)):
            continue
        need = LEVELS[s["level"]][1]
        num = (lambda v, top: max(0, min(top, v)) if isinstance(v, int) and not isinstance(v, bool) else 0)
        out[key[:60]] = {"name": s["name"][:60], "level": s["level"], "wins": num(s.get("wins"), need - 1),
                         "fails": num(s.get("fails"), FAILS), "open": s.get("open") is True,
                         "locked": num(s.get("locked"), 10 ** 6), "cashed": s.get("cashed") is True}
    return dict(list(out.items())[:200])


def _tidy(npc: NPC) -> NPC:
    """A person from a save, with hand-edited pronouns cleaned up (or dropped)."""
    npc.pronouns = clean_pronouns(npc.pronouns) if npc.pronouns else ""
    return npc


@dataclass
class GameState:
    character: Character
    encounter: Encounter | None = None
    quests: list[Quest] = field(default_factory=list)
    npcs: list[NPC] = field(default_factory=list)  # oldest change first
    companions: list[Companion] = field(default_factory=list)
    location: str = "Unknown"
    day: int = 1
    minutes: int = 8 * 60  # time of day, minutes after midnight
    pending_roll: dict | None = None  # a check/save the GM asked for
    log: list[dict] = field(default_factory=list)  # story entries for the TUI
    gm_history: list[dict] = field(default_factory=list)  # the conversation with Claude
    story_summary: str = ""  # recap of older story, once the history is compacted
    gm_usage: dict = field(default_factory=dict)  # token totals for the cost readout
    gm_session_id: str | None = None  # Claude CLI session, when playing through the CLI login
    gm_connection: str = ""  # where the GM's memory of this story lives: "api", "cli", "gemini", "local",
    # "chatgpt", "openrouter", or "" (not yet)
    gemini_history: list[dict] = field(default_factory=list)  # the conversation with Gemini (its own format)
    local_history: list[dict] = field(default_factory=list)  # with a local model or OpenRouter (OpenAI format)
    chatgpt_history: list[dict] = field(default_factory=list)  # the conversation with ChatGPT (Responses items)
    gm_prefix: str = ""  # fingerprint of the GM's instructions and actions its saved thinking was made with (API)
    last_long_rest: int | None = None  # when the last long rest ended (minutes since day 1 began)
    cover: bool = False  # the GM says there are places to hide here (darkness, thick brush, crates...)
    in_water: bool = False  # the GM says the hero is in water here (an aboleth's curse lets them heal only there)
    # What the GM has handed out in its current reply (gold, XP, items), so its limits hold for the whole reply,
    # not just each tool call. Not saved: it starts empty with each reply.
    gm_reply: dict = field(default_factory=dict, repr=False)
    # Companions who left since the last long rest: {name: {"hp": n, "prayed": bool}}, so one who leaves and
    # comes back doesn't return fully healed or get Prayer of Healing again.
    former_companions: dict = field(default_factory=dict)
    replies: int = 0  # how many replies the GM has started, for limits over several replies
    xp_awards: list = field(default_factory=list)  # recent award_xp, as [reply, amount] (see gm_tools.REPLY_WINDOW)
    treasure: list = field(default_factory=list)  # recent gold and magic found, as [reply, gp, magic items]
    # The written story this hero is playing (stories.begin), or {} for a random adventure: its title, the GM's
    # guide, its people, the mysteries' answers (picked in secret), how it ends, and whether it's over.
    story: dict = field(default_factory=dict)
    # The setting (world) this hero lives in (worlds.begin), or {} for plain Fantasy: its title, the GM's guide,
    # its names for things and what isn't in it. A copy, so editing the setting's folder doesn't change this game.
    world: dict = field(default_factory=dict)
    # The GM's hidden notebook (notebook.py): secrets it has decided, as {"name", "answer", "revealed"}, so a
    # mystery it makes up stays the same. Sent to the GM every turn, never shown to the player.
    secrets: list = field(default_factory=list)
    notes: str = ""  # the player's own notes (/notes): saved with the hero, never sent to the GM
    systems: dict = field(default_factory=dict)  # what's been hacked: name -> its security and how far in (hacking)
    # The hero's partner, in a setting that has them: a second hero, made with the first, who levels with them. Out
    # of a save, `character` is whoever the player is acting as (the sheet on screen): acting is "hero" or
    # "partner", and while it's "partner" the two swap places (see act_as). Saved the right way round.
    partner: Character | None = None
    acting: str = "hero"

    # ── Hero and partner ────────────────────────────────────────────────────
    @property
    def hero(self) -> Character:
        """The player's hero, whoever they're acting as."""
        return self.partner if self.acting == "partner" and self.partner else self.character

    @property
    def the_partner(self) -> Character | None:
        """The hero's partner (None if this game has none), whoever the player is acting as."""
        return self.character if self.acting == "partner" else self.partner

    def act_as(self, who: str) -> None:
        """Act as the hero or the partner: `character` becomes them (the sheet, commands, rolls)."""
        if who not in ("hero", "partner") or who == self.acting or (who == "partner" and not self.partner):
            return
        self.character, self.partner = self.partner, self.character
        self.acting = who
        if self.encounter:  # (and in a fight, their turn's actions, reactions, cover...)
            self.encounter.swap_heroes()
        mate = self.the_partner
        if mate and mate.death.dead:  # (a partner is never gone for good, whatever got them: knocked out)
            mate.death.reset()
            mate.death.stable = True
            mate.hp = 0
            if "unconscious" not in mate.conditions:
                mate.conditions.append("unconscious")

    def follow_turn(self) -> None:
        """In a fight, act as whoever's turn it is: the partner on theirs, the hero otherwise."""
        enc = self.encounter
        if enc and enc.combatants:
            self.act_as("partner" if enc.current().id == "partner" else "hero")

    @contextlib.contextmanager
    def acting_as(self, who: str):
        """For a moment, act as the hero or the partner (the GM's tools are the hero's), then as before."""
        was = self.acting
        self.act_as(who)
        try:
            yield self.character
        finally:
            self.act_as(was)

    # ── Time ────────────────────────────────────────────────────────────────
    @property
    def clock(self) -> int:
        """Minutes since the start of day 1."""
        return (self.day - 1) * 24 * 60 + self.minutes

    def advance(self, minutes: int) -> None:
        total = self.minutes + max(0, minutes)
        self.day += total // (24 * 60)
        self.minutes = total % (24 * 60)

    @property
    def time_str(self) -> str:
        h, m = divmod(self.minutes, 60)
        part = ("Night" if h < 5 else "Morning" if h < 12 else "Afternoon" if h < 17
                else "Evening" if h < 21 else "Night")
        return f"Day {self.day}, {part} ({h:02d}:{m:02d})"

    # ── Story log ───────────────────────────────────────────────────────────
    def add_log(self, kind: str, text: str) -> None:
        self.log.append({"kind": kind, "text": text})
        del self.log[:-LOG_LIMIT]

    def fight_budget(self) -> tuple[tuple[int, int, int], str]:
        """The party's 2024 XP budget (Low, Moderate, High) and who's counted. Companions count as half a hero, and a
        partner as a whole one."""
        from . import rules
        helpers = [c for c in self.companions if not c.down]
        partner = 1 if self.the_partner and self.the_partner.hp > 0 else 0
        who = (f"level {self.hero.level} hero" + (" + partner" if partner else "")
               + (f" + {len(helpers)} companion{'s' if len(helpers) > 1 else ''}" if helpers else ""))
        return rules.xp_budget(self.hero.level, 1 + partner + 0.5 * len(helpers)), who

    def enemy_limit(self) -> int:
        """The most enemies that can fight at once: 6 against a hero alone, 3 more for each companion who can
        still fight, never more than 12. A crowd is deadlier than its XP suggests against a small party."""
        partner = 3 if self.the_partner and self.the_partner.hp > 0 else 0  # (a partner: like a companion, or more)
        return min(6 + partner + 3 * sum(1 for c in self.companions if not c.down), 12)

    def spell_time_left(self) -> str:
        """How long the concentration spell has left, e.g. '7 rounds left' or '42 minutes left'."""
        c, enc = self.character, self.encounter
        if enc and c.concentration_turn is not None:
            n = c.concentration_turn - enc.player_turns
            if n <= 10:  # a minute or less: count rounds
                return f"{n} round{'s' if n != 1 else ''} left"
        if c.concentration_until is None:
            return ""
        left = max(0, c.concentration_until - self.clock)
        h, m = divmod(left, 60)
        return f"{h}h {m:02d}m left" if h else f"{m} minute{'s' if m != 1 else ''} left"

    def condition_note(self, c: str) -> str:
        """How a condition ends, e.g. ' (2 more rounds; a DC 13 CON save ends it)', or '' if it has no timer."""
        t = self.character.condition_timers.get(c)
        if not t:
            return ""
        bits = []
        if t.get("rounds"):
            bits.append(f"{t['rounds']} more round{'s' if t['rounds'] != 1 else ''}")
        if t.get("until") is not None:
            left = max(0, t["until"] - self.clock)
            h, m = divmod(left, 60)
            bits.append(f"{h}h {m:02d}m more" if h else f"{m} more minute{'s' if m != 1 else ''}")
        if t.get("save"):
            bits.append(f"a DC {t['dc']} {t['save']} save at the end of your turn ends it")
        return f" ({'; '.join(bits)})"

    # ── GM context ──────────────────────────────────────────────────────────
    def quest_for(self, title: str = "") -> Quest | None:
        """The quest with this title (any case); with no title, the only active quest, if there's just one."""
        if title:
            return next((q for q in self.quests if q.title.lower() == title.strip().lower()), None)
        active = [q for q in self.quests if q.status == "active"]
        return active[0] if len(active) == 1 else None

    def person(self, name: str) -> NPC | None:
        """The person on the People list by this name (any case, with or without "the"), or None."""
        want = re.sub(r"^the\s+", "", " ".join(str(name).split()).lower())
        return next((n for n in self.npcs if re.sub(r"^the\s+", "", n.name.lower()) == want), None) if want else None

    def summary_for_gm(self) -> str:
        """A few compact lines of what changes from turn to turn. The rest is in Character.gm_sheet()."""
        c = self.character
        xp = f"XP {c.xp}/{c.xp_next}" if c.xp_next else f"XP {c.xp}"
        lines = [f"PC: {c.name}, {c.summary_line}. HP {c.hp}/{c.hp_max}"
                 + (f" (+{c.temp_hp} temp)" if c.temp_hp else "") + f", AC {c.ac}. {xp}."]
        status = [x + self.condition_note(x) for x in c.conditions]
        if c.exhaustion:
            status = [x for x in status if x != "exhaustion"] + [f"exhaustion {c.exhaustion}"]
        if c.grappled_by:
            status.append(f"held by {c.grappled_by.get('name', 'something')}")
        enc = self.encounter
        gulp = enc.get(enc.swallowed_by) if enc and enc.swallowed_by else None
        if gulp:
            status.append(f"swallowed by {gulp.name} (can only attack it)")
        if "hidden" in c.effects:
            status.append("hidden")
        if c.armor_warning():
            status.append(f"armor trouble: {c.armor_warning()}")
        if status:
            lines.append("Conditions: " + ", ".join(status))
        extras = [f"{n} {left}/{mx}" for n, left, mx in c.resources()]
        extras.append("Heroic Inspiration: " + ("yes" if c.heroic_inspiration else "no"))
        if extras:
            lines.append("Features: " + ", ".join(extras))
        if c.concentration:
            left = self.spell_time_left()
            lines.append(f"Concentrating on: {c.concentration}" + (f" ({left})" if left else ""))
        active = [e for e in c.effects if e != "hidden" and e != c.concentration]
        if active:
            lines.append(f"Active effects: {', '.join(active)}")
        if c.potions:
            lines.append("From potions: " + "; ".join(f"{e} ({I.potion_effect_text(e)}; "
                                                      f"{_minutes_left(until - self.clock)})"
                                                      for e, until in c.potions.items()))
        if not self.encounter:
            (low, moderate, high), who = self.fight_budget()
            lines.append(f"Fight XP budget ({who}): Low {low}, Moderate {moderate}, High {high}; "
                         f"at most {self.enemy_limit()} enemies at once")
        lines.append(f"Where: {self.location}. {self.time_str}."
                     + (" There are places to hide here." if self.cover else ""))
        if self.encounter:
            enc = self.encounter
            def foe(e):
                cover = [f"{e.cover} cover"] if e.cover and e.range == "far" else []
                where = "far, in the air" if e.aloft else e.range
                stuck = ["attached to the player"] if "attached" in e.flags else []
                stuck += [f"{e.multiattack} heads"] if "multiple heads" in e.traits else []
                stuck += [f"{e.flags['images'][1]} mirror images"] if "images" in e.flags else []
                bits = [e.health_word()] + ([where] + cover + e.conditions + stuck if e.active else [])
                return f"{e.name} ({', '.join(bits)})"
            foes = "; ".join(foe(e) for e in enc.enemies())
            if enc.is_player_turn and enc.partner():  # (the hero and their partner take turns of their own)
                turn = f"{self.character.name}'s turn ({'the partner' if self.acting == 'partner' else 'the hero'}): "
            else:
                turn = ""
            if enc.is_player_turn:
                act = "free" if not enc.action_used else (f"{enc.attacks_left} attack left" if enc.attacks_left else "used")
                turn += (f"player's turn (action {act}, bonus {'used' if enc.bonus_used else 'free'}, "
                        f"move {'free' if enc.moves_left > 0 else 'used'}"
                        + (", disengaged" if enc.disengaged else "") + ")")
            elif enc.playing:
                turn = (f"{enc.current().name}'s turn, played by the player (companion attack, ready or end_turn "
                        f"for what they say; {enc.ally_attacks} attack{'s' if enc.ally_attacks != 1 else ''} left)")
            else:
                turn = f"{enc.current().name}'s turn"
            if enc.player_cover:
                turn += f"; the player is in {enc.player_cover} cover"
            water = ", underwater" if enc.underwater else ""
            lines.append(f"COMBAT round {enc.round}{water}, {turn}: {foes}")
        if self.companions:
            allies = {a.name: a for a in self.encounter.allies()} if self.encounter else {}
            def mate(c):
                a = allies.get(c.name)
                hp, mx = (a.hp, a.hp_max) if a else (c.hp, c.hp_max)
                order = f", order: {order_text(c)}" if c.order else ""
                order += ", the player plays their turns" if c.played else ""
                return f"{c.name} ({c.kind}, {hp}/{mx} HP" + (", down" if hp <= 0 else "") + order + ")"
            lines.append("Companions: " + "; ".join(mate(c) for c in self.companions))
        if self.character.summons:  # (Giant Insect, Animate Dead...: they obey the hero)
            lines.append("Summoned, obeying the PC: " + "; ".join(
                f"{e['name']} ({e['spell']}, {e['hp']} HP" + (", while the PC concentrates" if e["until"] is None
                                                             else "") + ")" for e in self.character.summons))
        active = [q.title for q in self.quests if q.status == "active"]
        if active:
            lines.append("Quests: " + "; ".join(active))
        if self.npcs:
            lines.append("People (their pronouns, and attitude toward the player): " + "; ".join(
                f"{n.name}" + (f" ({n.pronouns})" if n.pronouns else "") + f": {n.standing}"
                + (f" ({n.why})" if n.why else "") for n in self.npcs))
        if self.secrets:
            from .notebook import gm_text
            lines.append(gm_text(self))
        def tag(i):  # (a magic item: attuned, or still waiting to be)
            data = I.ITEMS.get((I.find(i.name) or ("", ""))[0], {})
            most = f", {c.charges_left(i.name)}/{data['charges']} charges" if data.get("charges") else ""
            return f" (attuned{most})" if i.name in c.attuned else f" (needs attunement{most})" if data.get(
                "attune") else f" ({most[2:]})" if most else ""
        gear = ", ".join(f"{i.name}" + (f" x{i.qty}" if i.qty > 1 else "") + tag(i) + (f" ({i.note})" if i.note
                                                                                    else "") for i in c.inventory)
        lines.append(f"Gear: {gear}; {c.gold_str}")
        slots = ", ".join(f"L{i + 1} {c.slots_left(i + 1)}/{m}" for i, m in enumerate(c.slots_max) if m)
        if slots:
            lines.append(f"Spell slots left: {slots}")
        if self.pending_roll:
            p = self.pending_roll
            lines.append(f"Waiting on player roll: {p['stat']} {p['kind']} DC {p['dc']}")
        return "\n".join(lines)

    # ── Persistence ─────────────────────────────────────────────────────────
    def to_dict(self) -> dict:
        acting = self.acting
        with self.acting_as("hero"):  # (saved the right way round: the hero, their fight, then the partner)
            return self._as_dict(acting)

    def _as_dict(self, acting: str) -> dict:
        return {
            "version": 1,
            "character": self.character.to_dict(),
            "partner": self.partner.to_dict() if self.partner else None, "acting": acting,
            "encounter": self.encounter.to_dict() if self.encounter else None,
            "quests": [asdict(q) for q in self.quests],
            "npcs": [asdict(n) for n in self.npcs],
            "companions": [asdict(c) for c in self.companions],
            "location": self.location, "day": self.day, "minutes": self.minutes,
            "pending_roll": self.pending_roll, "log": self.log,
            "gm_history": self.gm_history, "story_summary": self.story_summary, "gm_usage": self.gm_usage,
            "gm_session_id": self.gm_session_id, "gm_connection": self.gm_connection, "gm_prefix": self.gm_prefix,
            "gemini_history": self.gemini_history, "local_history": self.local_history,
            "chatgpt_history": self.chatgpt_history,
            "last_long_rest": self.last_long_rest, "cover": self.cover, "in_water": self.in_water,
            "former_companions": self.former_companions, "replies": self.replies, "xp_awards": self.xp_awards,
            "treasure": self.treasure, "story": self.story, "world": self.world, "systems": self.systems,
            "secrets": self.secrets, "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, d: dict) -> GameState:
        from .fit import clean_history, fit, fit_each  # (checks a hand-edited save)
        d = fit(cls, d)
        st = cls(
            character=Character.from_dict(d["character"]),
            encounter=Encounter.from_dict(d["encounter"]) if d.get("encounter") else None,
            quests=fit_each(Quest, d.get("quests", [])),
            npcs=[_tidy(n) for n in fit_each(NPC, d.get("npcs", [])) if n.attitude in ATTITUDES],
            companions=fit_each(Companion, d.get("companions", [])),
            location=d.get("location", "Unknown"), day=max(1, d.get("day", 1)),
            minutes=d.get("minutes", 480), pending_roll=d.get("pending_roll"),
            log=[e for e in d.get("log", []) if isinstance(e, dict) and isinstance(e.get("kind"), str)
                 and isinstance(e.get("text"), str)],  # (a line with a piece missing would stop the screen)
            gm_history=clean_history(d.get("gm_history", [])),
            story_summary=d.get("story_summary", ""), gm_usage=d.get("gm_usage", {}),
            gm_session_id=d.get("gm_session_id"), gm_connection=d.get("gm_connection", ""),
            gm_prefix=d.get("gm_prefix", ""),
            gemini_history=[s for s in d.get("gemini_history") or [] if isinstance(s, dict)]
            if isinstance(d.get("gemini_history"), list) else [],
            local_history=[m for m in d.get("local_history") or [] if isinstance(m, dict)]
            if isinstance(d.get("local_history"), list) else [],
            chatgpt_history=[m for m in d.get("chatgpt_history") or [] if isinstance(m, dict)]
            if isinstance(d.get("chatgpt_history"), list) else [],
            last_long_rest=d.get("last_long_rest"), cover=d.get("cover", False), in_water=d.get("in_water", False),
            former_companions=d.get("former_companions") or {},
            replies=max(0, int(d.get("replies") or 0)),
            xp_awards=[[int(r), int(n)] for r, n in (e for e in d.get("xp_awards") or [] if isinstance(e, list)
                                                     and len(e) == 2 and all(isinstance(x, int) for x in e))],
            treasure=[e for e in d.get("treasure") or [] if isinstance(e, list) and len(e) == 3
                      and all(isinstance(x, int | float) and not isinstance(x, bool) for x in e)],
            story=_story(d.get("story")), world=_world(d.get("world")), systems=_systems(d.get("systems")),
            secrets=_secrets(d.get("secrets")), notes=d["notes"][:NOTES_MAX] if isinstance(d.get("notes"), str) else "",
            partner=Character.from_dict(d["partner"]) if isinstance(d.get("partner"), dict) else None,
        )
        for entry in st.log:  # older saves have emoji the game no longer uses (NEWER_EMOJI)
            if isinstance(entry, dict) and isinstance(entry.get("text"), str):
                entry["text"] = entry["text"].translate(NEWER_EMOJI)
        c = st.character
        if not st.encounter and c.hp > 0 and "prone" in c.conditions:  # older saves left you lying down after a fight
            c.conditions.remove("prone")
            c.condition_timers.pop("prone", None)
        berries = c.find_item("goodberry")
        untracked = (berries.qty if berries else 0) - sum(left for _, left in c.goodberries)
        if untracked > 0:  # from before goodberries withered (or handed out without a time): a day from now
            c.goodberries.append([st.clock + 24 * 60, untracked])
        from . import spellbook  # (imported here: it imports this module)
        spellbook.add_species_spells(c)  # saves from before species spells were added
        if not st.encounter and c.concentration and c.concentration_until is None:  # from before spells ran out
            if c.concentration in c.effects:
                c.effects.remove(c.concentration)
            c.concentration = c.marked = None
        st._sanitize()
        st.character.is_partner = False  # (saved as the hero: the partner is the other one)
        if st.partner:
            st.partner.is_partner = True  # (saves from before partners were marked)
        if st.partner:  # (the partner's sheet gets the same checks)
            spellbook.add_species_spells(st.partner)
            with st.acting_as("partner"):
                st._sanitize(sheet_only=True)
            if d.get("acting") == "partner":
                st.act_as("partner")
        return st

    def _sanitize(self, sheet_only: bool = False) -> None:
        """Checks on a loaded save that need the spell lists, the clock or the monster stats (the character's
        own numbers are checked in Character.sanitize): no spells from another class, no buff lasting longer
        than its spell does, and companions no stronger than one could join as."""
        from . import combat, spellbook  # (imported here: they import this module)
        from .data import classes as C
        from .data import monsters as M
        from .data import spells as S
        c = self.character
        mine = S.CLASS_SPELLS.get(c.cls, [])
        top = spellbook.max_level(c)
        c.copied_spells = [s for s in dict.fromkeys(c.copied_spells) if c.cls == "wizard" and s in mine
                           and 1 <= S.SPELLS[s]["level"] <= top]
        extra = spellbook.granted(c)
        spells, (cantrips, levelled) = [], spellbook.allowance(c)
        for s in dict.fromkeys(c.spells):
            lvl = S.SPELLS[s]["level"] if s in S.SPELLS else 99
            if s in extra:
                spells.append(s)
            elif s in mine and lvl <= top and (cantrips if lvl == 0 else levelled) > 0:  # class picks, up to its allowance
                spells.append(s)
                cantrips, levelled = (cantrips - 1, levelled) if lvl == 0 else (cantrips, levelled - 1)
        c.spells = spells
        if c.concentration and c.concentration not in c.spells and c.concentration not in I.ITEMS:  # (a djinni ring)
            c.concentration = c.concentration_until = None
        keep = []  # each buff needs its spell's timer (in a fight, Shield's one round needs none)
        mate = self.partner  # (a buff the other one cast on them lasts while they concentrate on it)
        for e in dict.fromkeys(c.effects):
            sp = S.SPELLS.get(e)
            held = bool(mate and c.choices.get(f"{e} from") and mate.concentration == e)
            if e == "hidden" or (e in ("shield spell", "rage", "backing up") and self.encounter) or (
                    e in C.TIMED_FEATURES and e in c.effect_until) or sp and (
                    e == c.concentration or held if sp.get("concentration")
                    else not sp.get("minutes") or e in c.effect_until):
                keep.append(e)
        for e in [k[:-5] for k in c.choices if k.endswith(" from")]:
            if e not in keep:
                c.choices.pop(f"{e} from", None)
        c.effects = [e for e in keep if e != "rage" or c.cls == "barbarian"]  # (Rage: only in a fight, for a barbarian)
        if not self.encounter:
            for e, until in list(c.effect_until.items()):
                most = S.SPELLS.get(e, {}).get("minutes") or C.TIMED_FEATURES.get(e)
                if e not in c.effects or not most:
                    del c.effect_until[e]
                else:
                    c.effect_until[e] = min(int(until), self.clock + most)
            for e, until in list(c.potions.items()):
                c.potions[e] = min(int(until), self.clock + I.potion_most(e))
            if c.concentration and c.concentration_until is not None:
                most = S.SPELLS.get(c.concentration, {}).get("minutes") or 1
                c.concentration_until = min(int(c.concentration_until), self.clock + most)
        if self.encounter and not sheet_only:
            self._sanitize_encounter()
        if c.aid and "aid" not in c.effects:  # Aid has run out (or was never cast)
            c.hp_max, c.aid = max(1, c.hp_max - c.aid), 0
            c.hp = min(c.hp, c.hp_max)
        if sheet_only:
            return
        comps = []
        for comp in self.companions:
            if not comp.custom and not M.find(comp.kind):
                continue  # not a creature the game knows
            if comp.custom:
                comp.custom, _ = combat._companion_limits(self, comp.custom)
            comp.aid = max(0, min(int(comp.aid), c.aid))
            comp.hp_max = max(1, min(int(comp.hp_max), combat.make_monster(
                comp.kind if comp.custom else M.find(comp.kind), comp.name, "c", comp.custom).hp_max + comp.aid))
            comp.hp = max(0, min(int(comp.hp), comp.hp_max))
            comp.inspired = comp.inspired if comp.inspired in (6, 8, 10, 12) and c.cls == "bard" else 0
            comps.append(comp)
        self.companions = comps

    def _sanitize_encounter(self) -> None:
        """A fight in a save: enemies and companions keep their stat block (an edited AC 1 or no attacks goes
        back), and a made-up enemy is only worth what its HP and attacks back up."""
        from . import combat, rules
        from .data import monsters as M
        enc = self.encounter
        players = [c for c in enc.combatants if c.is_player]
        if [c.id for c in players if c.id != "partner"] != ["player"] or (len(players) > 1 and not self.partner) \
                or not enc.combatants:
            self.encounter = None  # not a fight the game can carry on
            return
        companions = {c.name: c for c in self.companions}
        for m in enc.combatants:
            if m.is_player:
                continue
            comp = companions.get(m.name) if m.ally else None
            custom = comp.custom if comp else None
            if custom or m.kind in M.MONSTERS:
                fresh = combat.make_monster(m.kind, m.name, m.id, custom)
                for key in ("hp_max", "ac", "mods", "attacks", "multiattack", "resist", "immune", "vulnerable",
                            "saves", "traits", "condition_immune", "speed", "size", "ctype", "prefers",
                            "legendary", "legendary_uses", "swim"):
                    setattr(m, key, getattr(fresh, key))
                if not m.ally:
                    m.xp = fresh.xp
                if comp:
                    m.hp_max += comp.aid
            elif not m.ally:  # made up: worth what its HP and attacks are worth
                for a in m.attacks:  # (and dice the game can't roll would crash its first hit)
                    a["damage"] = combat._dice_or(a.get("damage"), "1d6+1")
                    if "extra" in a:
                        a["extra"] = [x for x in a["extra"] if isinstance(x, list) and len(x) == 2
                                      and combat._dice_or(x[0], "") == str(x[0])]
                atk = m.melee_attack or m.ranged_attack
                try:
                    cr = combat._custom_cr("8", m.hp_max, int(atk["bonus"]), str(atk["damage"]), m.multiattack,
                                           bool(m.ranged_attack) or int(m.speed) > 0) if atk else "0"
                except (KeyError, ValueError, TypeError):  # (unreadable dice count as no attack)
                    cr = "0"
                m.xp = min(int(m.xp), rules.CR_XP[cr])
            if m.ally:
                m.xp = 0
            m.hp = max(0, min(int(m.hp), m.hp_max))
        enc.round = max(1, int(enc.round))
        enc.turn = max(0, min(int(enc.turn), len(enc.combatants) - 1))

    def check(self) -> None:
        """Build what the screen and the GM are shown, so a save that would crash the game partway through
        fails here, on loading, where it's set aside instead."""
        from . import combat
        c = self.character
        self.summary_for_gm(), c.gm_sheet(), c.summary_line, c.ac, c.initiative, c.xp_next, c.resources()
        [c.slots_left(lvl) for lvl in range(1, 10)], [c.skill_bonus(s) for s in c.skill_profs], self.time_str
        [c.mod(ab) for ab in ("STR", "DEX", "CON", "INT", "WIS", "CHA")], c.gold_str
        if self.encounter:
            combat.turn_options(self)
            [(m.name.split(), m.hp, m.hp_max) for m in self.encounter.combatants]

    def companion(self, query: str | None) -> Companion | None:
        """Find a companion by name, or part of it ("bram" finds "Bram Holloway")."""
        q = " ".join((query or "").lower().split())
        if not q:
            return None
        for test in (lambda n: n == q, lambda n: n.startswith(q), lambda n: q in n,
                     lambda n: set(q.split()) <= set(n.split())):
            hit = next((c for c in self.companions if test(c.name.lower())), None)
            if hit:
                return hit
        return None

    def save_path(self) -> Path:
        return save_path_for(self.hero.name)

    def save(self, path: Path | None = None) -> Path:
        path = path or self.save_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=1))
        tmp.replace(path)
        return path

    @classmethod
    def load(cls, path: Path) -> GameState:
        d = json.loads(Path(path).read_text())
        st = cls.from_dict(d)
        st.check()
        if isinstance(d, dict) and isinstance(d.get("unfinished"), dict):  # the app was killed at a popup
            from . import journal  # (imported here: it imports this module)
            try:
                replayed = journal.replay(st, d["unfinished"])
            except Exception:  # noqa: BLE001 - keep the save from before the command rather than lose it
                st = cls.from_dict(d)
                replayed = []
            for e in replayed:
                if e.text:
                    st.add_log(e.kind, e.text)
            st.save(path)
        return st
