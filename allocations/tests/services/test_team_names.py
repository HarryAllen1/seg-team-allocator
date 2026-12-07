from unittest import TestCase
from unittest.mock import patch

from allocations.services.allocation import AllocationError
from allocations.services.team_names import _initial_sound, _read_words, team_names


class TeamNamesTest(TestCase):

    def test_names_avoid_repeating_adjectives_and_animals_until_the_smaller_list_runs_out(self):
        adjectives = _read_words("adjectives.txt")
        animals = _read_words("animals.txt")
        names = team_names(min(len(adjectives), len(animals)))
        pairs = [name.split() for name in names]

        self.assertEqual(len({adjective for adjective, _ in pairs}), len(names))
        self.assertEqual(len({animal for _, animal in pairs}), len(names))

    def test_same_initial_names_are_prioritized_before_other_unique_pairs(self):
        adjectives = _read_words("adjectives.txt")
        animals = _read_words("animals.txt")
        adjective_counts = {}
        animal_counts = {}
        for adjective in adjectives:
            initial = _initial_sound(adjective)
            adjective_counts[initial] = adjective_counts.get(initial, 0) + 1
        for animal in animals:
            initial = _initial_sound(animal)
            animal_counts[initial] = animal_counts.get(initial, 0) + 1
        matching_count = sum(
            min(adjective_counts.get(initial, 0), animal_counts.get(initial, 0))
            for initial in adjective_counts.keys() | animal_counts.keys()
        )
        names = team_names(matching_count + 1)

        self.assertTrue(all(
            _initial_sound(adjective) == _initial_sound(animal)
            for adjective, animal in map(str.split, names[:matching_count])
        ))
        first_adjective, first_animal = names[matching_count].split()
        self.assertNotEqual(_initial_sound(first_adjective), _initial_sound(first_animal))

    def test_ph_is_matched_with_f_sound(self):
        self.assertEqual(_initial_sound("philanthropic"), _initial_sound("fearless"))

    def test_initial_spellings_with_the_same_sound_match(self):
        self.assertEqual(_initial_sound("calm"), _initial_sound("keen"))
        self.assertEqual(_initial_sound("celestial"), _initial_sound("sapphire"))
        self.assertEqual(_initial_sound("knightly"), _initial_sound("noble"))
        self.assertEqual(_initial_sound("xenial"), _initial_sound("zesty"))

    def test_names_remain_unique_after_words_are_reused(self):
        adjectives = _read_words("adjectives.txt")
        animals = _read_words("animals.txt")
        names = team_names(max(len(adjectives), len(animals)) + 2)

        self.assertEqual(len(set(names)), len(names))
        self.assertEqual(
            len({animal for _, animal in map(str.split, names[:len(animals)])}),
            len(animals),
        )

    def test_more_teams_than_unique_combinations_raises_an_error(self):
        with patch(
            "allocations.services.team_names._read_words",
            side_effect=[["Bright", "Calm"], ["Otter", "Fox", "Yak"]],
        ), self.assertRaisesRegex(AllocationError, "only 6 unique adjective-animal names"):
            team_names(7)
