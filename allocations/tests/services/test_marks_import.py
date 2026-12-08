import unittest

from allocations.services.csv_import import parse_cohort_csv
from allocations.services.marks_import import merge_marks, parse_marks_csv

HEADER = 'name,email,c-score'


def marks_of(*lines, header=HEADER):
    return ('\n'.join([header, *lines]) + '\n').encode('utf-8')


def registrations_of(*lines, header='first_name,last_name,email'):
    return ('\n'.join([header, *lines]) + '\n').encode('utf-8')


def error_cells(result):
    return {(e.row, e.column) for e in result.errors}


class ValidMarksFileTests(unittest.TestCase):
    def test_clean_file_gives_a_mark_for_every_row(self):
        r = parse_marks_csv(marks_of('Ann Lee,ann@x.ac.uk,70', 'Bob Ng,bob@x.ac.uk,55'))
        self.assertTrue(r.is_valid)
        self.assertEqual(sorted(r.marks), ['ann@x.ac.uk', 'bob@x.ac.uk'])
        self.assertEqual(r.marks['ann@x.ac.uk'].c_score, 70)
        self.assertEqual(r.marks['ann@x.ac.uk'].name, 'Ann Lee')
        self.assertEqual(r.warnings, [])

    def test_row_numbers_are_spreadsheet_rows(self):
        r = parse_marks_csv(marks_of('Ann Lee,ann@x.ac.uk,70', 'Bob Ng,bob@x.ac.uk,55'))
        self.assertEqual([m.row_number for m in r.marks.values()], [2, 3])

    def test_name_column_is_not_needed(self):
        r = parse_marks_csv(marks_of('ann@x.ac.uk,70', header='email,c-score'))
        self.assertTrue(r.is_valid)
        self.assertEqual(r.marks['ann@x.ac.uk'].c_score, 70)

    def test_emails_are_lower_cased_and_trimmed(self):
        r = parse_marks_csv(marks_of('Ann Lee, Ann@X.ac.uk ,70'))
        self.assertIn('ann@x.ac.uk', r.marks)

    def test_c_score_aliases_and_header_case(self):
        for header in ('Name,Email,c_score', 'NAME,EMAIL,C-Score', 'name,email,c score'):
            r = parse_marks_csv(marks_of('Ann Lee,ann@x.ac.uk,42', header=header))
            self.assertTrue(r.is_valid, header)
            self.assertEqual(r.marks['ann@x.ac.uk'].c_score, 42, header)

    def test_boundary_scores_are_accepted(self):
        r = parse_marks_csv(marks_of('A A,a@x.ac.uk,0', 'B B,b@x.ac.uk,100'))
        self.assertEqual([m.c_score for m in r.marks.values()], [0, 100])

    def test_extra_columns_are_ignored_with_a_warning(self):
        r = parse_marks_csv(marks_of('Ann Lee,ann@x.ac.uk,70,Maths', header=HEADER + ',programme'))
        self.assertTrue(r.is_valid)
        self.assertIn('programme', r.warnings[0].message)

    def test_excel_bom_semicolons_and_blank_lines(self):
        raw = b'\xef\xbb\xbfname;email;c-score\nAnn Lee;ann@x.ac.uk;70\n\n'
        r = parse_marks_csv(raw)
        self.assertTrue(r.is_valid)
        self.assertEqual(len(r.marks), 1)
        self.assertIn('1 blank line', r.warnings[0].message)


class RejectedMarksFileTests(unittest.TestCase):
    def test_empty_file(self):
        self.assertFalse(parse_marks_csv(b'').is_valid)
        self.assertFalse(parse_marks_csv(b'  \n \n').is_valid)

    def test_not_utf8(self):
        r = parse_marks_csv('Ann,é'.encode('latin-1'))
        self.assertFalse(r.is_valid)
        self.assertIn('UTF-8', r.errors[0].message)

    def test_missing_required_columns(self):
        r = parse_marks_csv(marks_of('Ann Lee,70', header='name,c-score'))
        self.assertIn('email', r.errors[0].message)
        r = parse_marks_csv(marks_of('Ann Lee,ann@x.ac.uk', header='name,email'))
        self.assertIn('c-score', r.errors[0].message)

    def test_duplicate_column(self):
        r = parse_marks_csv(marks_of('A,a@x.ac.uk,1,2', header='name,email,c-score,c-score'))
        self.assertFalse(r.is_valid)

    def test_header_but_no_rows(self):
        r = parse_marks_csv(marks_of())
        self.assertIn('no rows', r.errors[0].message)

    def test_blank_and_invalid_and_duplicate_emails(self):
        r = parse_marks_csv(marks_of('A A,,10', 'B B,not-an-email,20', 'C C,c@x.ac.uk,30', 'D D,C@x.ac.uk,40'))
        self.assertEqual(error_cells(r), {(2, 'email'), (3, 'email'), (5, 'email')})
        self.assertIn('row 4', r.errors[2].message)

    def test_blank_c_score_is_an_error(self):
        r = parse_marks_csv(marks_of('Ann Lee,ann@x.ac.uk,'))
        self.assertEqual(error_cells(r), {(2, 'c-score')})

    def test_invalid_and_out_of_range_scores(self):
        rows = ('A A,a@x.ac.uk,55.555', 'B B,b@x.ac.uk,abc', 'C C,c@x.ac.uk,100.5', 'D D,d@x.ac.uk,-1')
        r = parse_marks_csv(marks_of(*rows))
        self.assertEqual(error_cells(r), {(2, 'c-score'), (3, 'c-score'), (4, 'c-score'), (5, 'c-score')})

    def test_wrong_number_of_fields(self):
        r = parse_marks_csv(marks_of('Ann Lee,ann@x.ac.uk,70,extra'))
        self.assertEqual(error_cells(r), {(2, None)})

    def test_every_problem_is_reported_not_just_the_first(self):
        r = parse_marks_csv(marks_of('A A,,10', 'B B,b@x.ac.uk,999', 'C C,c@x.ac.uk,'))
        self.assertEqual(len(r.errors), 3)
        
    def test_file_of_only_delimiters_is_reported_empty(self):
        # Not blank after .strip(), but every cell is empty, so there is no header row.
        result = parse_marks_csv(b',,,\n,,,\n')
        self.assertFalse(result.is_valid)
        self.assertEqual([e.message for e in result.errors], ['The marks file is empty.'])

    def test_header_with_unnamed_column_is_an_error(self):
        # The trailing comma gives a third column with no name.
        result = parse_marks_csv(b'email,c-score,\nada@example.com,75,\n')
        self.assertFalse(result.is_valid)
        self.assertIn(
            'A column has no name in the header row.',
            [e.message for e in result.errors],
        )


class HostileMarksFileTests(unittest.TestCase):
    def test_a_value_that_is_far_too_long_is_reported(self):
        r = parse_marks_csv(b'name,email,c-score\n' + b'x' * 200_000 + b',a@x.ac.uk,50\n')
        self.assertFalse(r.is_valid)
        self.assertIn('could not be read as a CSV file', r.errors[0].message)

    def test_nul_characters_are_reported(self):
        r = parse_marks_csv(b'name,email,c-score\nAnn\x00,a@x.ac.uk,50\n')
        self.assertIn('NUL', r.errors[0].message)

    def test_only_ascii_digits_count_as_scores(self):
        r = parse_marks_csv(marks_of('A A,a@x.ac.uk,\u0665\u0660', 'B B,b@x.ac.uk,5_0'))
        self.assertEqual(error_cells(r), {(2, 'c-score'), (3, 'c-score')})


class MergeTests(unittest.TestCase):
    def merged(self, registrations, marks):
        reg = parse_cohort_csv(registrations, scores_come_from_marks_file=True)
        mk = parse_marks_csv(marks)
        self.assertTrue(reg.is_valid and mk.is_valid)
        return reg, merge_marks(reg, mk)

    def test_marks_are_matched_by_email(self):
        reg, report = self.merged(
            registrations_of('Ann,Lee,ann@x.ac.uk', 'Bob,Ng,bob@x.ac.uk'),
            marks_of('Ann Lee,ann@x.ac.uk,70', 'Bob Ng,bob@x.ac.uk,55'),
        )
        self.assertEqual([s.c_score for s in reg.students], [70, 55])
        self.assertEqual((report.matched, report.missing_marks, report.unused_marks), (2, [], []))

    def test_matching_ignores_email_case(self):
        reg, report = self.merged(registrations_of('Ann,Lee,ANN@X.ac.uk'), marks_of('Ann Lee,ann@x.AC.uk,70'))
        self.assertEqual(reg.students[0].c_score, 70)
        self.assertEqual(report.matched, 1)

    def test_names_come_from_the_registrations_file(self):
        reg, _ = self.merged(registrations_of('Ann,Lee,ann@x.ac.uk'), marks_of('Somebody Else,ann@x.ac.uk,70'))
        self.assertEqual((reg.students[0].first_name, reg.students[0].last_name), ('Ann', 'Lee'))

    def test_registered_student_without_a_mark_is_reported(self):
        reg, report = self.merged(
            registrations_of('Ann,Lee,ann@x.ac.uk', 'Bob,Ng,bob@x.ac.uk'), marks_of('Ann Lee,ann@x.ac.uk,70')
        )
        self.assertEqual([s.email for s in report.missing_marks], ['bob@x.ac.uk'])
        self.assertIsNone(reg.students[1].c_score)
        self.assertEqual(len(reg.students), 2)  # still imported
        self.assertEqual(report.missing_marks[0].row_number, 3)

    def test_mark_without_a_registration_is_reported_and_not_added(self):
        reg, report = self.merged(
            registrations_of('Ann,Lee,ann@x.ac.uk'), marks_of('Ann Lee,ann@x.ac.uk,70', 'Zed Zee,zed@x.ac.uk,10')
        )
        self.assertEqual([m.email for m in report.unused_marks], ['zed@x.ac.uk'])
        self.assertEqual([s.email for s in reg.students], ['ann@x.ac.uk'])
        self.assertEqual(report.unused_marks[0].row_number, 3)

    def test_marks_file_wins_over_a_registrations_score_with_a_warning(self):
        reg, _ = self.merged(
            registrations_of('Ann,Lee,ann@x.ac.uk,50', header='first_name,last_name,email,c-score'),
            marks_of('Ann Lee,ann@x.ac.uk,70'),
        )
        self.assertEqual(reg.students[0].c_score, 70)
        self.assertTrue(any('marks file was used' in w.message for w in reg.warnings))

    def test_same_score_in_both_files_gives_no_warning(self):
        reg, _ = self.merged(
            registrations_of('Ann,Lee,ann@x.ac.uk,70', header='first_name,last_name,email,c-score'),
            marks_of('Ann Lee,ann@x.ac.uk,70'),
        )
        self.assertFalse(any('marks file was used' in w.message for w in reg.warnings))

    def test_registrations_score_is_kept_when_the_marks_file_has_no_entry(self):
        reg, report = self.merged(
            registrations_of(
                'Ann,Lee,ann@x.ac.uk,50', 'Bob,Ng,bob@x.ac.uk,', header='first_name,last_name,email,c-score'
            ),
            marks_of('Zed Zee,zed@x.ac.uk,10'),
        )
        self.assertEqual(reg.students[0].c_score, 50)
        self.assertEqual([s.email for s in report.missing_marks], ['bob@x.ac.uk'])

    def test_missing_c_score_column_warning_depends_on_the_marks_file(self):
        raw = registrations_of('Ann,Lee,ann@x.ac.uk')
        self.assertTrue(any("'c-score'" in w.message for w in parse_cohort_csv(raw).warnings))
        self.assertFalse(any("'c-score'" in w.message for w in parse_cohort_csv(raw, True).warnings))


class LargeCohortTests(unittest.TestCase):
    def test_three_hundred_students_with_mismatches(self):
        regs = ['first_name,last_name,email'] + [f'F{i},L{i},s{i}@x.ac.uk' for i in range(300)]
        marks = ['name,email,c-score'] + [f'F{i} L{i},s{i}@x.ac.uk,{i % 101}' for i in range(5, 305)]
        reg = parse_cohort_csv('\n'.join(regs).encode(), True)
        mk = parse_marks_csv('\n'.join(marks).encode())
        report = merge_marks(reg, mk)
        self.assertEqual((report.matched, len(report.missing_marks), len(report.unused_marks)), (295, 5, 5))