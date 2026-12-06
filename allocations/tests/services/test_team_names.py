from unittest import TestCase
from unittest.mock import patch

from allocations.services.allocation import AllocationError
from allocations.services.team_names import _read_words, team_names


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
            initial = adjective[0].casefold()
            adjective_counts[initial] = adjective_counts.get(initial, 0) + 1
        for animal in animals:
            initial = animal[0].casefold()
            animal_counts[initial] = animal_counts.get(initial, 0) + 1
        matching_count = sum(
            min(adjective_counts.get(initial, 0), animal_counts.get(initial, 0))
            for initial in adjective_counts.keys() | animal_counts.keys()
        )
        names = team_names(matching_count + 1)

        self.assertTrue(all(
            adjective[0].casefold() == animal[0].casefold()
            for adjective, animal in map(str.split, names[:matching_count])
        ))
        self.assertNotEqual(names[matching_count].split()[0][0].casefold(),
                            names[matching_count].split()[1][0].casefold())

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
