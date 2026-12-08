from django import forms
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from allocations.forms import MultipleFileField


class MultipleFileFieldTests(SimpleTestCase):
    """The upload form's file fields are optional, so the required case is tested on the field directly."""

    def test_a_required_field_rejects_no_files(self):
        field = MultipleFileField(required=True)
        for data in ([], None, [None, '']):
            with self.subTest(data=data), self.assertRaises(forms.ValidationError) as error:
                field.clean(data)
            self.assertEqual(error.exception.code, 'required')

    def test_a_required_field_cleans_to_the_list_of_files(self):
        upload = SimpleUploadedFile('cohort.csv', b'first_name,last_name,email\nAnn,Lee,ann@x.ac.uk\n')
        self.assertEqual(MultipleFileField(required=True).clean([upload]), [upload])
