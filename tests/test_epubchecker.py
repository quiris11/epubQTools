# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#
"""Messages of EpubCheck already analysed (option -p)."""
import unittest

from lib.epubchecker import (is_known_line, known_explanation,
                             known_messages, parse_known_messages,
                             problems_summary, with_known_explanations)

# real messages of EpubCheck 5.4.0 (book names shortened)
ROLE = ('ERROR(RSC-005): ./MOH/Kula_moh.epub/index_split_000.html(33,245): '
        'Error while parsing file: attribute "role" not allowed here; '
        'expected attribute "accesskey", "charset", "coords", "dir"')
IMG = ('ERROR(RSC-005): ./MOH/Kula_moh.epub/index_split_001.html(410,67): '
       'Error while parsing file: element "img" not allowed here; expected '
       'the element end-tag or element "address", "blockquote", "del"')
MISSING = ('ERROR(RSC-007): ./MOH/Urbanik_moh.epub/nav.xhtml(521,54): '
           'Referenced resource "legimi/toc.xhtml" could not be found in '
           'the EPUB.')
INFO = ('INFO(RSC-004): ./a.epub/OEBPS/font.ttf(-1,-1): File is encrypted, '
        'its content will not be checked.')
END = 'Check finished with errors'


class KnownMessagesTest(unittest.TestCase):

    def test_known_and_not_known(self):
        self.assertIn('note link', known_explanation(ROLE))
        self.assertIn('image', known_explanation(IMG))
        self.assertIsNone(known_explanation(MISSING))
        for element in ('figure', 'div'):
            self.assertTrue(known_explanation(
                'ERROR(RSC-005): ./a.epub/t.html(1,1): Error while parsing '
                'file: element "%s" not allowed here; expected' % element))
        # the same words in another message (here a missing file) are not
        # a known message
        self.assertIsNone(known_explanation(
            'ERROR(RSC-007): ./a.epub/t.html(1,1): Referenced resource '
            '"attribute "role" not allowed here" could not be found'))

    def test_summary(self):
        self.assertEqual(problems_summary('\n'.join(
            [ROLE, ROLE, IMG, INFO, '', END, ''])),
            ' (3, all known and harmless)')
        self.assertEqual(problems_summary('\n'.join([ROLE, IMG, MISSING,
                                                     END])),
                         ' (3, 1 not known - check it)')
        # no known message: as before
        self.assertEqual(problems_summary('\n'.join([MISSING, END])), '')

    def test_explanations_under_known_messages(self):
        text = '\n'.join([ROLE, MISSING, '', END, ''])
        lines = with_known_explanations(text).split('\n')
        self.assertEqual(lines[0], ROLE)
        self.assertTrue(lines[1].startswith('  = known: an EPUB 3 mark'))
        self.assertEqual(lines[2:], [MISSING, '', END, ''])
        self.assertEqual(with_known_explanations(MISSING), MISSING)

    def test_known_lines(self):
        # yellow, not red, in a terminal
        self.assertTrue(is_known_line(ROLE))
        self.assertTrue(is_known_line('Kula_moh.epub: PROBLEMS FOUND%s...'
                                      % problems_summary(ROLE)))
        self.assertFalse(is_known_line(MISSING))
        self.assertFalse(is_known_line('Kula_moh.epub: PROBLEMS FOUND%s...'
                                       % problems_summary(ROLE + '\n' +
                                                          MISSING)))
        self.assertFalse(is_known_line('  = known: ' +
                                       known_explanation(ROLE)))

    def test_file_of_known_messages(self):
        entries = known_messages()
        self.assertEqual([(c, p) for c, p, e in entries], [
            ('RSC-005', 'attribute "role" not allowed here'),
            ('RSC-005', 'element "img" not allowed here'),
            ('RSC-005', 'element "figure" not allowed here'),
            ('RSC-005', 'element "div" not allowed here')])
        # an explanation on several lines is one line
        self.assertTrue(entries[0][2].startswith('an EPUB 3 mark'))
        self.assertTrue(entries[0][2].endswith('so it is kept'))
        self.assertNotIn('  ', entries[0][2])

    def test_parse_known_messages(self):
        self.assertEqual(parse_known_messages(
            '# comment\n\nRSC-001 some text\n  why\n\tand more\n'),
            [('RSC-001', 'some text', 'why and more')])
        for wrong in ('  why\n', 'RSC-001 text\n', 'RSC-001\n  why\n',
                      'text without a code\n  why\n'):
            with self.assertRaises(ValueError):
                parse_known_messages(wrong)


if __name__ == '__main__':
    unittest.main()
