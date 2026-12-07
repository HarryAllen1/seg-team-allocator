from collections.abc import Iterable
from pathlib import Path

from allocations.services.allocation import AllocationError

_WORD_LIST_DIRECTORY = Path(__file__).resolve().parents[2]
_INITIAL_DIGRAPHS = {
    "ch": "ch",
    "gn": "n",
    "kn": "n",
    "ph": "f",
    "pn": "n",
    "ps": "s",
    "pt": "t",
    "qu": "kw",
    "sh": "sh",
    "th": "th",
    "wh": "w",
    "wr": "r",
}


def _initial_sound(word):
    """Return a practical English sound key for a word's initial letter(s)."""
    word = word.casefold()
    for spelling, sound in _INITIAL_DIGRAPHS.items():
        if word.startswith(spelling):
            return sound
    if word.startswith("c"):
        return "s" if len(word) > 1 and word[1] in "eiy" else "k"
    if word.startswith("g"):
        return "j" if len(word) > 1 and word[1] in "eiy" else "g"
    if word.startswith("k"):
        return "k"
    if word.startswith("x"):
        return "z"
    return word[0]


def _read_words(filename):
    words = (_WORD_LIST_DIRECTORY / filename).read_text(encoding="utf-8").splitlines()
    if not words or any(not word.isalpha() for word in words):
        raise AllocationError(f"The {filename} word list is empty or contains an invalid entry.")
    if len({word.casefold() for word in words}) != len(words):
        raise AllocationError(f"The {filename} word list contains duplicate entries.")
    return words


def _name_pairs(adjectives, animals):
    used = set()
    used_adjectives = set()
    used_animals = set()
    animals_by_initial = {}
    for animal in animals:
        animals_by_initial.setdefault(_initial_sound(animal), []).append(animal)

    for adjective in adjectives:
        initial = _initial_sound(adjective)
        matching_animals = animals_by_initial.get(initial, [])
        if not matching_animals:
            continue
        available_animal = next(
            (animal for animal in matching_animals if animal not in used_animals),
            None,
        )
        if available_animal is not None:
            pair = adjective, available_animal
            used.add(pair)
            used_adjectives.add(adjective)
            used_animals.add(available_animal)
            yield pair

    remaining_adjectives = [word for word in adjectives if word not in used_adjectives]
    remaining_animals = [word for word in animals if word not in used_animals]
    paired_count = min(len(remaining_adjectives), len(remaining_animals))
    for adjective, animal in zip(
        remaining_adjectives[:paired_count],
        remaining_animals[:paired_count],
    ):
        pair = adjective, animal
        used.add(pair)
        yield pair

    if len(remaining_animals) > paired_count:
        for animal in remaining_animals[paired_count:]:
            adjective = next(
                (word for word in adjectives if _initial_sound(word) == _initial_sound(animal)),
                adjectives[0],
            )
            pair = adjective, animal
            used.add(pair)
            yield pair
    elif len(remaining_adjectives) > paired_count:
        for adjective in remaining_adjectives[paired_count:]:
            animal = next(
                (word for word in animals if _initial_sound(word) == _initial_sound(adjective)),
                animals[0],
            )
            pair = adjective, animal
            used.add(pair)
            yield pair

    for adjective in adjectives:
        for animal in animals_by_initial.get(_initial_sound(adjective), []):
            pair = adjective, animal
            if pair not in used:
                used.add(pair)
                yield pair

    for adjective in adjectives:
        for animal in animals:
            pair = adjective, animal
            if pair not in used:
                used.add(pair)
                yield pair


def team_names(count):
    """Return unique adjective-animal names, avoiding repeated words where possible."""
    adjectives = _read_words("adjectives.txt")
    animals = _read_words("animals.txt")
    available = len(adjectives) * len(animals)
    if count > available:
        raise AllocationError(
            f"Cannot name {count} teams: only {available} unique adjective-animal names are available."
        )

    return [
        f"{adjective.title()} {animal.title()}"
        for adjective, animal in _take_pairs(_name_pairs(adjectives, animals), count)
    ]


def next_team_name(existing_names: Iterable[str]):
    """Return the next available generated name not already used by a project."""
    adjectives = _read_words("adjectives.txt")
    animals = _read_words("animals.txt")
    existing_names = {name.casefold() for name in existing_names}
    for adjective, animal in _name_pairs(adjectives, animals):
        name = f"{adjective.title()} {animal.title()}"
        if name.casefold() not in existing_names:
            return name
    available = len(adjectives) * len(animals)
    raise AllocationError(
        f"Cannot name another team: all {available} unique adjective-animal names are in use."
    )


def _take_pairs(pairs, count):
    for _ in range(count):
        try:
            yield next(pairs)
        except StopIteration:
            raise AllocationError("There are not enough unique adjective-animal names.") from None
