"""The names the game shows, in the world (setting) being played: "Ranger = Hunter" shows Hunter, and the rules
underneath stay the D&D ones. Everything is stored under its D&D name; this turns a name into the world's one on
the way out (rules.titled, a monster's name) and a world's name back into the D&D one on the way in (what the GM
or the player types: "fog wolf" finds the wolf). Empty, as in Fantasy, it changes nothing.

No imports from the rest of the game, so the data modules can use it."""

from __future__ import annotations

import re

_SHOWN: dict[str, str] = {}  # D&D name (lower case) -> the world's name, as its author wrote it
_REAL: dict[str, dict[str, str]] = {}  # kind -> the world's name (lower case) -> D&D name
_GONE: dict[str, set[str]] = {}  # kind -> D&D names not in this world
_MONEY: dict[str, str] = {}  # "gp" / "sp" / "cp" -> the world's name for it
_NOTES: dict[tuple[str, str], str] = {}  # (kind, D&D name) -> the setting's note on it
_LINEAGES: dict[str, list[str]] = {}  # species -> the only lineages in this world
_ONLY: dict[str, dict[str, set[str]]] = {}  # "hero" / "partner" -> kind -> the only D&D names they can be
_MODELS: dict[str, tuple[str, str]] = {}  # species -> (a partner's name for it, a note): "dwarf" -> "Security model"
_WORLD: list[dict | None] = [None]  # the world in use, as given to use()
_IN_TEXT: list[re.Pattern | None] = [None]  # renamed names of two words or more, as written in the game's text
_WORDS: dict[str, tuple[str, bool]] = {}  # a word in the game's text (lower case) -> (the world's word, a name?)
_WORDS_IN: list[re.Pattern | None] = [None]
_UNWORD: dict[str, str] = {}  # the world's word (lower case) -> the game's ("program" -> "spell")
_UNWORDS: list[re.Pattern | None] = [None]
# One-word names that are always names in the game's text ("wizard"; a feature's name, of any length)
NAMED_WORDS = ("class", "subclass", "skill", "feature")
KINDS = ("class", "species", "background", "gear", "spell", "monster", "subclass", "skill", "feature")
_DESCRIBED: dict[tuple[str, str], str] = {}  # (kind, D&D name) -> what the player reads for it in this world


def clean(text: str) -> str:
    return " ".join(str(text).lower().replace("_", " ").replace("’", "'").split())


def use(world: dict | None) -> None:
    """Play in this world (a GameState.world dict), or in plain Fantasy for {} / None."""
    _WORLD[0] = world
    _SHOWN.clear()
    _REAL.clear()
    _GONE.clear()
    _MONEY.clear()
    _NOTES.clear()
    _LINEAGES.clear()
    _ONLY.clear()
    _MODELS.clear()
    _WORDS.clear()
    _UNWORD.clear()
    _DESCRIBED.clear()
    for kind, said in ((world or {}).get("descriptions") or {}).items():
        for name, text in said.items():
            _DESCRIBED[(kind, clean(name))] = text
    for r in (world or {}).get("renames", []):
        _SHOWN[r["old"]] = r["new"]
        if r.get("note"):
            _NOTES[(r["kind"], r["old"].split(" (")[0])] = r["note"]
        _REAL.setdefault(r["kind"], {})[clean(r["new"])] = r["old"]
        for extra in r.get("also", []):  # ("leather armor" as well as "leather"; "wood elf" for "elf (wood elf)")
            _SHOWN.setdefault(extra, r["new"])
    for kind, names in (world or {}).get("removed", {}).items():
        _GONE[kind] = set(names)
    _MONEY.update((world or {}).get("money", {}))
    _PARTNER[0] = str((world or {}).get("partner_name") or "")
    _LINEAGES.update((world or {}).get("lineages", {}))
    for sp, (name, note) in ((world or {}).get("models") or {}).items():
        _MODELS[sp] = (name, note)
    for who, kinds in ((world or {}).get("only") or {}).items():
        _ONLY[who] = {kind: set(names) for kind, names in kinds.items() if names}
    long = sorted((o for o in _SHOWN if " " in o and "(" not in o), key=len, reverse=True)
    _IN_TEXT[0] = re.compile(r"\b(" + "|".join(re.escape(_title(o)) for o in long) + r")\b") if long else None
    _FEATURES.clear()
    for r in (world or {}).get("renames", []):
        if r["kind"] == "feature":
            _FEATURES.add(r["old"])
            _WORDS[r["old"]] = (r["new"], True)  # (any feature name, as its words are usual ones: "wild shape")
        elif r["kind"] in NAMED_WORDS and " " not in r["old"]:
            _WORDS[r["old"]] = (r["new"], True)
    for old, new in ((world or {}).get("words") or {}).items():
        _WORDS[clean(old)] = (new, False)
        _UNWORD[clean(new)] = clean(old)
    back = sorted(_UNWORD, key=len, reverse=True)
    _UNWORDS[0] = re.compile(r"(?<![\w-])(" + "|".join(re.escape(w) for w in back) + r")(s?)(?![\w-])"
                             ) if back else None
    said = sorted(_WORDS, key=len, reverse=True)
    firsts = {n.split()[0] for n in list(_SHOWN.values()) + [n for n, _ in _WORDS.values()] if n.split()}
    firsts = {w for w in firsts if re.fullmatch(r"[A-Za-z][\w'-]*", w)}
    _ARTICLE[0] = re.compile(r"\b(an?|An?) (" + "|".join(sorted(map(re.escape, firsts), key=len, reverse=True))
                             + r")\b") if firsts else None
    _WORDS_IN[0] = re.compile(r"(?<![/\w-])(" + "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in said)
                              + r")(s?)(?![\w-])", re.IGNORECASE) if said else None


def current() -> dict | None:
    """The world in use (to put back after a look at plain D&D names)."""
    return _WORLD[0]


def active() -> bool:
    return bool(_SHOWN or _GONE or _MONEY)


def shown(name: str) -> str:
    """The world's name for this D&D name ("Chill Touch" -> "Grave Chill", "Dagger +1" -> "Hunting knife +1"),
    or the name as it is."""
    if not _SHOWN:
        return name
    low = clean(name)
    if low in _SHOWN:
        return _SHOWN[low]
    m = re.fullmatch(r"(.+?)(\s*\+\d)", low)
    if m and m.group(1) in _SHOWN:
        return _SHOWN[m.group(1)] + m.group(2)
    m = re.fullmatch(r"(.+?) \((.+)\)", name)  # ("Spell Scroll (Chill Touch)" -> "Spell Scroll (Grave Chill)")
    if m and (clean(m.group(1)) in _SHOWN or clean(m.group(2)) in _SHOWN):
        return f"{shown(m.group(1))} ({shown(m.group(2))})"
    return name


def real(name: str, kind: str) -> str:
    """The D&D name a world's name stands for ("fog wolf" -> "wolf"), cleaned up, or the name cleaned up. An item
    can be in the world's words too ("program scroll" for a spell scroll, in a world where Spell = Program)."""
    low = clean(name)
    found = _real(low, kind)
    item, _, inner = low.partition(" (")
    if kind == "gear" and _UNWORDS[0] and found.partition(" (")[0] == item:  # (not a name the world gave it)
        said = _UNWORDS[0].sub(lambda m: _UNWORD[clean(m.group(1))] + m.group(2), item)
        if said != item:
            return _real(said + (" (" + inner if inner else ""), kind)
    return found


def _real(low: str, kind: str) -> str:
    names = _REAL.get(kind, {})
    if not names and not (kind == "gear" and _REAL.get("spell")):
        return low
    if low in names:
        return names[low]
    m = re.fullmatch(r"(.+?)(\s*\+\d)", low)
    if m and m.group(1) in names:
        return names[m.group(1)] + m.group(2)
    m = re.fullmatch(r"(.+?) \((.+)\)", low)  # ("spell scroll (grave chill)" -> "spell scroll (chill touch)")
    if m and kind == "gear":
        inner = _REAL.get("spell", {}).get(m.group(2)) or names.get(m.group(2)) or m.group(2)
        return f"{names.get(m.group(1), m.group(1))} ({inner})"
    return low


def gone(kind: str, name: str) -> bool:
    """Whether this D&D name is "Not in this world" (and the modern guns, in a world that doesn't say "Guns: yes")."""
    if kind == "gear" and not (_WORLD[0] or {}).get("guns"):
        from .data.equipment import WEAPONS
        if WEAPONS.get(clean(name), {}).get("reload"):
            return True
    return clean(name) in _GONE.get(kind, ())


def allowed(kind: str, name: str, who: str = "hero") -> bool:
    """Whether a hero (or a partner: who) in this world can be this class or species: it's in the world, and in
    the setting's "Hero classes:" (or "Partner species:"...) line, if it has one."""
    only = _ONLY.get(who, {}).get(kind)
    return not gone(kind, name) and (not only or clean(name) in only)


def model(species: str) -> str:
    """A partner of this species is this model here ("dwarf" -> "Security model"), or ""."""
    return _MODELS.get(clean(species).split(" (")[0], ("", ""))[0]


def background(name: str, partner: bool = False) -> str:
    """A background as it's shown: a partner's own name for it here ("Stealth training"), or the world's."""
    own = ((current() or {}).get("partner_backgrounds") or {}).get(clean(name)) if partner else None
    from .rules import titled
    return own[0] if own else titled(name)


def background_note(name: str, partner: bool = False) -> str:
    own = ((current() or {}).get("partner_backgrounds") or {}).get(clean(name)) if partner else None
    return own[1] if own else note("background", name)


def model_note(species: str) -> str:
    return _MODELS.get(clean(species).split(" (")[0], ("", ""))[1]


def model_species(name: str) -> str:
    """The species a partner model is ("security model" -> "dwarf"), or ""."""
    return next((sp for sp, (n, _) in _MODELS.items() if clean(n) == clean(name)), "")


def description(kind: str, name: str) -> str:
    """What the player reads for this item, spell or feature in this world (its "## Descriptions" line, in place
    of the D&D wording; the rules stay the same), or "" for the game's own."""
    return _DESCRIBED.get((kind, clean(name)), "")


def note(kind: str, name: str) -> str:
    """The setting's note on something it renamed ("tracks what comes out of the fog"), or ""."""
    return _NOTES.get((kind, clean(name)), "")


def lineages(species: str, options: list[str]) -> list[str]:
    """The lineages of this species in this world: the ones its setting names, or all of them."""
    only = [o for o in options if o in _LINEAGES.get(species, [])]
    return only or options


def _title(name: str) -> str:
    """A name as the game's text writes it ("hunter's mark" -> "Hunter's Mark"), as rules.titled does."""
    small = {"of", "the", "and", "a", "an", "to", "in", "on"}
    return " ".join(w if i and w in small else w[:1].upper() + w[1:] for i, w in enumerate(name.split(" ")))


_PARTNER = [""]  # this world's word for a partner ("DigiDaemon"), or "": "partner"
# The word "partner" in the game's text (not a command, /partner, or a name like for_partner).
_PARTNER_WORD = re.compile(r"(?<![/\w])(partner|Partner|PARTNER)(s?)(?!\w)")


def partner_word(plural: bool = False) -> str:
    """This world's word for a partner ("DigiDaemon"), or "partner"."""
    word = _PARTNER[0] or "partner"
    return word + ("s" if plural else "")


def partners_named(text: str) -> str:
    """Text with "partner" in this world's word ("Choose your partner" -> "Choose your DigiDaemon")."""
    word = _PARTNER[0]
    if not word:
        return text
    return _PARTNER_WORD.sub(lambda m: (word.upper() if m.group(1).isupper() else word[:1].upper() + word[1:]
                                        if m.group(1)[0].isupper() else word) + m.group(2), text)


def in_text(text: str) -> str:
    """The game's own text in the world's names: renamed names of two words or more ("Hunter's Mark is always
    prepared" -> "Mark the Quarry is always prepared"), one-word class, subclass and skill names ("wizard level"
    -> "Hacker level"), the world's own words ("spell" -> "program"), and coins. Other one-word names are left,
    since "Light" or "Wolf" could be an ordinary word there."""
    pattern = _IN_TEXT[0]
    if pattern:
        text = pattern.sub(lambda m: _SHOWN[clean(m.group(1))], text)
    return articles(partners_named(money(words(features_named(text)))))


_ARTICLE: list[re.Pattern | None] = [None]  # "a" or "an" before one of this world's names or words


def articles(text: str) -> str:
    """"an Code Lock" -> "a Code Lock": a or an, as this world's name needs (only before its own names)."""
    pattern = _ARTICLE[0]
    if not pattern:
        return text

    def fix(m: re.Match) -> str:
        said, word = m.group(1), m.group(2)
        right = "an" if word[0].lower() in "aeiou" else "a"
        return (right.capitalize() if said[0].isupper() else right) + " "
    return pattern.sub(lambda m: fix(m) + m.group(2), text)


def _plural(word: str) -> str:
    if re.search(r"[^aeiou]y$", word):
        return word[:-1] + "ies"
    return word + ("es" if re.search(r"(s|x|ch|sh)$", word) else "s")


def words(text: str) -> str:
    """Text with the world's words for the game's own ("Spells" -> "Programs", "cast a spell" -> "run a
    program"), keeping capitals; not a command ("/cast" stays)."""
    pattern = _WORDS_IN[0]
    if not pattern:
        return text

    def swap(m: re.Match) -> str:
        said, many = m.group(1), m.group(2)
        new, name = _WORDS[clean(said)]
        if many:
            new = _plural(new)
        if said.isupper() and len(said) > 1:
            return new.upper()
        if said[0].isupper() or name:
            return new[:1].upper() + new[1:]
        return new[:1].lower() + new[1:]

    def command(m: re.Match) -> str:  # (a command a world's word renames: "/spells" -> "/programs")
        old, tag, gap = m.group(1), m.group(2), m.group(3)
        new = pattern.sub(swap, old).lower()
        if not re.fullmatch(r"[a-z]+", new):
            return m.group(0)
        tag = tag or ""
        if len(gap) > 1:  # (a column, as in /help: kept lined up)
            gap = " " * max(1, len(gap) + len(old) - len(new))
        return "/" + new + tag + gap
    return _COMMANDS.sub(command, pattern.sub(swap, text))


def features_named(text: str) -> str:
    """"(/features wild shape)" and "(/cast mage armor)" in the world's names for them ("(/features copy form)",
    "(/cast force field)"), which work too."""
    renamed = {o: n for o, (n, name) in _WORDS.items() if name and o in _FEATURES}
    if renamed:
        text = re.sub(r"/features (" + "|".join(re.escape(o) for o in sorted(renamed, key=len, reverse=True)) +
                      r")\b", lambda m: "/features " + renamed[m.group(1)].lower(), text)
    spells = {o: n for n, o in _REAL.get("spell", {}).items()}
    if spells:
        text = re.sub(r"/cast (" + "|".join(re.escape(o) for o in sorted(spells, key=len, reverse=True)) +
                      r")\b", lambda m: "/cast " + spells[m.group(1)], text)
    return text


def real_feature(text: str) -> str:
    """What the player typed after /features, with a feature in its D&D name ("copy form goblin" -> "wild shape
    goblin")."""
    back = {clean(n): o for o, (n, name) in _WORDS.items() if name and o in _FEATURES}
    low = clean(text)
    hit = next((n for n in sorted(back, key=len, reverse=True) if low == n or low.startswith(n + " ")), None)
    return back[hit] + low[len(hit):] if hit else text


_FEATURES: set[str] = set()  # the D&D names of features this world renames (lower case)
_COMMANDS = re.compile(r"(?<![\w/])/(spells|cast)(?![\w-])(\[/[^\]]*\])?( *)")  # (commands.WORDED; a markup
# end, as in /help's "[b]/spells[/]  ")


MONEY_WORDS = {"gp", "sp", "cp", "pp", "ep", "gold", "silver", "copper", "platinum", "electrum", "coin", "coins",
               "gold piece", "gold pieces", "silver piece", "silver pieces", "copper piece", "copper pieces",
               "gold coin", "gold coins", "silver coin", "silver coins", "copper coin", "copper coins", "money", "cash"}


def is_money(name: str) -> bool:
    """Whether a name is money rather than a thing: "gold pieces", or a world's own coins ("Credits", "1 Crown")."""
    low = re.sub(r"^\d[\d,]*\s*", "", name.strip().lower())  # ("50 credits")
    if low in MONEY_WORDS:
        return True
    for coin in _MONEY.values():
        c = coin.lower()
        if low in (c, c[:-1] if c.endswith("s") else c + "s", c[:-3] + "y" if c.endswith("ies") else c):
            return True
    return False


def money(text: str) -> str:
    """Coins in the world's own names: "20 gp" -> "20 Crowns" ("1 Crown" for one, if the name ends in s)."""
    if not _MONEY:
        return text

    def swap(m: re.Match) -> str:
        new = _MONEY.get(m.group(2).lower())
        if not new:
            return m.group(0)
        if m.group(1).replace(",", "") == "1" and new.endswith("s") and not new.endswith("ss"):
            new = new[:-3] + "y" if new.endswith("ies") else new[:-1]  # ("1 Penny", "1 Crown")
        return f"{m.group(1)} {new}"

    return re.sub(r"(\d[\d,]*)\s?(gp|sp|cp|GP|SP|CP)\b", swap, text)
