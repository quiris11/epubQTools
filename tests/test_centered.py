# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#
import os
import shutil
import tempfile
import unittest

from lxml import etree

from lib import hyphenation
from lib.centered import StyleSheets, centered_elements, media_kind
from lib.epubqfix import hyphenate_and_fix_conjunctions

XHTML = ('<?xml version="1.0" encoding="utf-8"?>'
         '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>T</title>'
         '%s</head><body>%s</body></html>')
LINK = '<link rel="stylesheet" type="text/css" href="s.css"/>'


class CenteredTest(unittest.TestCase):
    """Which text a reader shows centered (checked in Chrome)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='eqt-test-')
        self.addCleanup(shutil.rmtree, self.dir)

    def centered(self, body, css='', head=LINK):
        with open(os.path.join(self.dir, 's.css'), 'w',
                  encoding='utf-8') as f:
            f.write(css)
        path = os.path.join(self.dir, 't.xhtml')
        root = etree.fromstring((XHTML % (head, body)).encode())
        return sorted(el.get('id') for el in
                      centered_elements(root, path, StyleSheets())
                      if el.get('id'))

    def test_class(self):
        self.assertEqual(self.centered(
            '<p id="a" class="c">x</p><p id="b">y</p>',
            '.c { text-align: center }'), ['a'])

    def test_any_selector(self):
        # a sign: <div class="tab"><p> - not only ".a" rules
        self.assertEqual(self.centered(
            '<div class="tab"><p id="a">x</p></div><p id="b">y</p>'
            '<p id="c" class="x y">z</p>',
            '.tab > p, p.x.y:first-child, p[class~="y"] '
            '{ text-align: center }'), ['a', 'c'])

    def test_block_inherits(self):
        self.assertEqual(self.centered(
            '<div id="d" class="c"><p id="a">x <em id="e">y</em></p></div>',
            '.c { text-align: center }'), ['a', 'd', 'e'])

    def test_more_specific_rule_wins(self):
        # the frame is centered, every paragraph justified: the reader
        # justifies the paragraph
        self.assertEqual(self.centered(
            '<div class="c"><p id="a">x</p></div>',
            'p { text-align: justify } .c { text-align: center }'), [])
        self.assertEqual(self.centered(
            '<p id="a" class="c">x</p>',
            '.c { text-align: center } p { text-align: justify }'), ['a'])
        self.assertEqual(self.centered(
            '<p id="a" class="c">x</p>',
            'p.c { text-align: justify } .c { text-align: center }'), [])

    def test_later_rule_wins(self):
        self.assertEqual(self.centered(
            '<p id="a" class="c">x</p>',
            '.c { text-align: center } .c { text-align: left }'), [])

    def test_important(self):
        self.assertEqual(self.centered(
            '<p id="a" class="c" style="text-align: left">x</p>',
            '.c { text-align: center !important }'), ['a'])

    def test_style_attribute(self):
        self.assertEqual(self.centered(
            '<p id="a" style="text-align: center">x</p>'
            '<p id="b" class="c" style="text-align: left">y</p>',
            '.c { text-align: center }'), ['a'])

    def test_style_element(self):
        self.assertEqual(self.centered(
            '<p id="a" class="c">x</p>', '.c { text-align: left }',
            LINK + '<style type="text/css">.c { text-align: center }'
            '</style>'), ['a'])

    def test_center_element_and_align(self):
        self.assertEqual(self.centered(
            '<center id="c">x</center><div id="d" align="center">y</div>'
            '<table align="center"><tr><td id="t">z</td><th id="h">h</th>'
            '</tr></table>'), ['c', 'd', 'h'])

    def test_css_wins_over_center_element(self):
        self.assertEqual(self.centered(
            '<center><p id="a">x</p></center>', 'p { text-align: left }'),
            [])

    def test_span_in_ordinary_paragraph(self):
        # a reader does not center a word in a paragraph
        self.assertEqual(self.centered(
            '<p id="a">x <span id="s" class="c">y</span> z</p>',
            '.c { text-align: center }'), [])

    def test_span_shown_as_block(self):
        self.assertEqual(self.centered(
            '<p id="a">x <span id="s" class="c">y</span> z</p>',
            '.c { display: block; text-align: center }'), ['s'])

    def test_div_shown_inline(self):
        self.assertEqual(self.centered(
            '<p id="a">x <span id="s" class="c">y</span></p>',
            '.c { text-align: center; display: inline }'), [])

    def test_only_some_readers(self):
        # in doubt the text is hyphenated as before
        self.assertEqual(self.centered(
            '<p id="a" class="c">x</p><p id="b" class="d">y</p>'
            '<p id="e" class="e">z</p>',
            '@media amzn-kf8 { .c { text-align: center } } '
            '.d { text-align: center } '
            '@media (min-width: 30em) { .d { text-align: left } } '
            '@media screen { .e { text-align: center } }'), ['e'])

    def test_media_not_for_readers(self):
        self.assertEqual(self.centered(
            '<p id="a" class="c">x</p>',
            '.c { text-align: center } '
            '@media print { .c { text-align: left } } '
            '@media amzn-mobi { .c { text-align: left } }'), ['a'])

    def test_invalid_value_dropped(self):
        self.assertEqual(self.centered(
            '<p id="a" class="c">x</p>',
            '.c { text-align: center } .c { text-align: centre }'), ['a'])

    def test_inherit(self):
        self.assertEqual(self.centered(
            '<div class="c"><p id="a" class="i">x</p></div>',
            'p { text-align: justify } .c { text-align: center } '
            'p.i { text-align: inherit }'), ['a'])

    def test_type_selector_case_sensitive(self):
        # XHTML: "P" is not <p>
        self.assertEqual(self.centered(
            '<p id="a">x</p>', 'P { text-align: center }'), [])

    def test_not_linked_style_sheet(self):
        self.assertEqual(self.centered(
            '<p id="a" class="c">x</p>', '.c { text-align: center }',
            head=''), [])

    def test_import(self):
        with open(os.path.join(self.dir, 'i.css'), 'w') as f:
            f.write('.c { text-align: center }')
        self.assertEqual(self.centered(
            '<p id="a" class="c">x</p>', '@import url("i.css");'), ['a'])

    def test_unreadable_style_sheet(self):
        with open(os.path.join(self.dir, 'b.css'), 'wb') as f:
            f.write(b'.d { text-align: left } /* \xb3 */')
        self.assertEqual(self.centered(
            '<p id="a" class="c">x</p>', '.c { text-align: center }',
            LINK + '<link rel="stylesheet" href="b.css"/>'), [])

    def test_unknown_pseudo_class(self):
        # can't be read: it may apply to the paragraph
        self.assertEqual(self.centered(
            '<p id="a" class="c">x</p>',
            '.c { text-align: center } p:-webkit-any(.c) '
            '{ text-align: left }'), [])

    def test_pseudo_element(self):
        self.assertEqual(self.centered(
            '<p id="a" class="c">x</p>',
            '.c { text-align: center } .c::first-letter '
            '{ text-align: left }'), ['a'])

    def test_media_kind(self):
        self.assertEqual(media_kind(''), 'applied')
        self.assertEqual(media_kind('screen, print'), 'applied')
        self.assertEqual(media_kind('print'), 'dropped')
        self.assertEqual(media_kind('amzn-kf8'), 'conditional')


class HyphenateCenteredTest(unittest.TestCase):

    def run_hyph(self, body, css):
        d = tempfile.mkdtemp(prefix='eqt-test-')
        self.addCleanup(shutil.rmtree, d)
        with open(os.path.join(d, 's.css'), 'w') as f:
            f.write(css)
        path = os.path.join(d, 't.xhtml')
        tree = etree.fromstring((XHTML % (LINK, body)).encode())
        centered = centered_elements(tree, path, StyleSheets())
        tree = hyphenate_and_fix_conjunctions(
            tree, '-', hyphenation.polish_hyphenator(), False, 'pl', centered)
        return etree.tostring(tree, encoding='unicode')

    def test_sign_not_hyphenated(self):
        # "Główny koordynator do spraw zarządzania kryzyso- / wego"
        out = self.run_hyph(
            '<p class="tab">Główny koordynator do spraw zarządzania '
            'kryzy\u00adsowego</p><p>kryzysowego</p>',
            '.tab { text-align: center }')
        self.assertIn('<p class="tab">Główny koordynator do spraw '
                      'zarządzania kryzysowego</p>', out)
        self.assertIn('<p>kry-zy-so-we-go</p>', out)

    def test_single_letters_still_kept(self):
        out = self.run_hyph('<p class="tab">dom w lesie</p>',
                            '.tab { text-align: center }')
        self.assertIn('<p class="tab">dom w\u00a0lesie</p>', out)

    def test_headings_not_hyphenated(self):
        # centered or not, without the soft hyphens of the publisher; the
        # text after a heading is hyphenated
        out = self.run_hyph(
            '<h1>kryzy\u00adsowego</h1><div><h2 class="l"><em>w '
            'kryzy\u00adsowego</em></h2>kolorowa</div>',
            'h1 { text-align: center }')
        self.assertIn('<h1>kryzysowego</h1>', out)
        self.assertIn('<h2 class="l"><em>w\u00a0kryzysowego</em></h2>'
                      'ko-lo-ro-wa</div>', out)

    def test_tail_after_centered_inline(self):
        out = self.run_hyph(
            '<div class="tab"><p>a</p>kolorowa</div><p>kolorowa</p>',
            '.tab { text-align: center } p { text-align: left }')
        self.assertIn('<p>a</p>kolorowa</div><p>ko-lo-ro-wa</p>', out)


if __name__ == '__main__':
    unittest.main()
