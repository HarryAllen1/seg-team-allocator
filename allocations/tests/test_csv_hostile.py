import unittest

from allocations.services.csv_import import C_SCORE_COLUMN, parse_cohort_csv

HEADER = 'first_name,last_name,email,gender,ethnicity,c-score'


def csv_of(*lines, header=HEADER):
    return ('\n'.join([header, *lines]) + '\n').encode('utf-8')


def error_cells(result):
    return {(e.row, e.column) for e in result.errors}


class HostileFileTests(unittest.TestCase):
    """Files that are not what they claim to be are reported as problems, never raised as exceptions."""

    def test_a_value_that_is_far_too_long_is_reported(self):
        r = parse_cohort_csv(b'first_name,last_name,email\nAnn,' + b'x' * 200_000 + b',ann@x.ac.uk\n')
        self.assertFalse(r.is_valid)
        self.assertIn('could not be read as a CSV file', r.errors[0].message)

    def test_nul_characters_are_reported(self):
        r = parse_cohort_csv(b'first_name,last_name,email\nAnn\x00,Lee,ann@x.ac.uk\n')
        self.assertFalse(r.is_valid)
        self.assertIn('NUL', r.errors[0].message)

    def test_only_ascii_digits_count_as_numbers(self):
        r = parse_cohort_csv(csv_of('A,A,a@x.ac.uk,٣,1,50', 'B,B,b@x.ac.uk,1,1,1_0', 'C,C,c@x.ac.uk,1,1,' + '9' * 5000))
        self.assertEqual(error_cells(r), {(2, 'gender'), (3, C_SCORE_COLUMN), (4, C_SCORE_COLUMN)})


class LengthLimitTests(unittest.TestCase):
    def test_name_longer_than_50_characters_is_rejected(self):
        r = parse_cohort_csv(csv_of(f'{"A" * 51},Lee,ann@x.ac.uk,1,4,70', f'Bob,{"B" * 50},bob@x.ac.uk,1,4,70'))
        self.assertEqual(error_cells(r), {(2, 'first_name')})

    def test_email_longer_than_150_characters_is_rejected(self):
        r = parse_cohort_csv(csv_of(f'Ann,Lee,{"a" * 145}@x.ac.uk,1,4,70'))
        self.assertEqual(error_cells(r), {(2, 'email')})


class LargeCohortTests(unittest.TestCase):
    def test_300_students(self):
        lines = [f'S{i},T{i},s{i}@x.ac.uk,{i % 4},{i % 6},{i % 101}' for i in range(300)]
        r = parse_cohort_csv(csv_of(*lines))
        self.assertTrue(r.is_valid)
        self.assertEqual(len(r.students), 300)


if __name__ == '__main__':
    unittest.main()
