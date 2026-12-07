import unittest

from allocations.services.cohort_combine import (
    combine_marks_files,
    combine_registrations,
)
from allocations.services.csv_import import parse_cohort_csv
from allocations.services.marks_import import parse_marks_csv

HEADER = 'first_name,last_name,email,gender,ethnicity,c-score'
MARKS_HEADER = 'name,email,c-score'


def csv_of(*lines, header=HEADER):
    return ('\n'.join([header, *lines]) + '\n').encode('utf-8')


def marks_of(*lines, header=MARKS_HEADER):
    return ('\n'.join([header, *lines]) + '\n').encode('utf-8')


def error_cells(result):
    return {(e.row, e.column) for e in result.errors}


class CombineRegistrationsTests(unittest.TestCase):
    def parsed(self, name, *lines, header='first_name,last_name,email'):
        return name, parse_cohort_csv(csv_of(*lines, header=header), scores_come_from_marks_file=True)

    def test_students_of_every_file_are_joined_and_stamped_with_their_file(self):
        combined = combine_registrations(
            [
                self.parsed('a.csv', 'Ann,Lee,ann@x.ac.uk', 'Bob,Ng,bob@x.ac.uk'),
                self.parsed('b.csv', 'Cat,Ody,cat@x.ac.uk'),
            ]
        )
        self.assertTrue(combined.is_valid)
        self.assertEqual([(s.email, s.source, s.row_number) for s in combined.students], [
            ('ann@x.ac.uk', 'a.csv', 2), ('bob@x.ac.uk', 'a.csv', 3), ('cat@x.ac.uk', 'b.csv', 2),
        ])

    def test_an_email_in_two_files_is_an_error_against_the_later_file(self):
        first = self.parsed('a.csv', 'Ann,Lee,ann@x.ac.uk')
        second = self.parsed('b.csv', 'Bob,Ng,bob@x.ac.uk', 'Anna,Lee,ANN@x.ac.uk')
        combined = combine_registrations([first, second])
        self.assertFalse(combined.is_valid)
        self.assertEqual(first[1].errors, [])
        self.assertEqual(error_cells(second[1]), {(3, 'email')})
        self.assertIn("first used in 'a.csv', row 2", second[1].errors[0].message)
        self.assertEqual(len(combined.students), 2)

    def test_an_invalid_file_makes_the_combined_result_invalid(self):
        combined = combine_registrations(
            [self.parsed('a.csv', 'Ann,Lee,ann@x.ac.uk'), self.parsed('b.csv', 'Bob,Ng,not-an-email')]
        )
        self.assertFalse(combined.is_valid)

    def test_warnings_name_their_file_only_when_there_are_several(self):
        raw = b'first_name,last_name,email\nAnn,Lee,ann@x.ac.uk\n'
        one = combine_registrations([('a.csv', parse_cohort_csv(raw))])
        other = parse_cohort_csv(raw.replace(b'ann', b'bob'))
        two = combine_registrations([('a.csv', parse_cohort_csv(raw)), ('b.csv', other)])
        self.assertTrue(one.warnings[0].message.startswith("No 'gender' column"))
        self.assertTrue(two.warnings[0].message.startswith("a.csv: No 'gender' column"))
        self.assertTrue(any(w.message.startswith('b.csv: ') for w in two.warnings))

    def test_extra_columns_are_joined_without_repeats(self):
        a = parse_cohort_csv(b'first_name,last_name,email,programme\nAnn,Lee,ann@x.ac.uk,Maths\n')
        b = parse_cohort_csv(b'first_name,last_name,email,programme,notes\nBob,Ng,bob@x.ac.uk,CS,x\n')
        self.assertEqual(combine_registrations([('a.csv', a), ('b.csv', b)]).extra_columns, ['programme', 'notes'])


class CombineMarksFilesTests(unittest.TestCase):
    def test_marks_of_every_file_are_joined_and_stamped_with_their_file(self):
        combined = combine_marks_files(
            [
                ('a.csv', parse_marks_csv(marks_of('Ann Lee,ann@x.ac.uk,70'))),
                ('b.csv', parse_marks_csv(marks_of('Bob Ng,bob@x.ac.uk,55'))),
            ]
        )
        self.assertTrue(combined.is_valid)
        self.assertEqual({e: (m.c_score, m.source) for e, m in combined.marks.items()},
                         {'ann@x.ac.uk': (70, 'a.csv'), 'bob@x.ac.uk': (55, 'b.csv')})

    def test_an_email_in_two_files_is_an_error_against_the_later_file(self):
        first = parse_marks_csv(marks_of('Ann Lee,ann@x.ac.uk,70'))
        second = parse_marks_csv(marks_of('Bob Ng,bob@x.ac.uk,55', 'Ann Lee,ANN@x.ac.uk,70'))
        combined = combine_marks_files([('a.csv', first), ('b.csv', second)])
        self.assertFalse(combined.is_valid)
        self.assertEqual(error_cells(second), {(3, 'email')})
        self.assertIn("first used in 'a.csv', row 2", second.errors[0].message)
        self.assertEqual(combined.marks['ann@x.ac.uk'].source, 'a.csv')  # the first mark is kept

    def test_warnings_name_their_file_only_when_there_are_several(self):
        raw = marks_of('Ann Lee,ann@x.ac.uk,70,Maths', header=MARKS_HEADER + ',programme')
        one = combine_marks_files([('a.csv', parse_marks_csv(raw))])
        other = parse_marks_csv(raw.replace(b'ann', b'bob'))
        two = combine_marks_files([('a.csv', parse_marks_csv(raw)), ('b.csv', other)])
        self.assertTrue(one.warnings[0].message.startswith('These marks file columns'))
        self.assertTrue(two.warnings[0].message.startswith('a.csv: These marks file columns'))
