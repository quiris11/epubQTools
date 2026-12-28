# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#
"""Books with texts in several languages."""
import io
import os
import shutil
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from unittest import mock

from lxml import etree

from lib import hyphenation
from lib.epubqfix import HYPHEN_MARK, hyphenate_and_fix_conjunctions, qfix
from lib.pagelang import PageLanguages, wrongly_marked_languages
from tests.test_hyphenation import (DIC, ENGLISH_TEXT, NCX, OPF, POLISH_TEXT,
                                    make_calibre_dir)

NB = '\u00a0'
PAGE = ('<html xmlns="http://www.w3.org/1999/xhtml"%s><head><title>T</title>'
        '</head><body>%s</body></html>')
EN = ' xml:lang="en" lang="en"'


def page(body, attrs=''):
    return etree.fromstring((PAGE % (attrs, body)).encode())


class CalibreTest(unittest.TestCase):
    """Dictionaries of a made-up calibre: a hyphen before "na" in English
    and Czech; none for Latin."""

    def setUp(self):
        hyphenation._cache.clear()
        self.addCleanup(hyphenation._cache.clear)
        cdir = make_calibre_dir(
            {'hyph_en_US.dic': DIC % 2, 'hyph_cs_CZ.dic': DIC % 2},
            {'en_US': 'hyph_en_US.dic', 'cs_CZ': 'hyph_cs_CZ.dic'})
        self.addCleanup(shutil.rmtree, cdir)
        p = mock.patch.object(hyphenation, 'find_calibre_hyphenation',
                              return_value=cdir)
        p.start()
        self.addCleanup(p.stop)

    def run_hyph(self, body, attrs='', book='pl', skip=False, wrong=()):
        tree = hyphenate_and_fix_conjunctions(
            page(body, attrs), '-',
            None if skip else hyphenation.hyphenator_for(book)[0], skip,
            book, wrong_langs=frozenset(wrong))
        return etree.tostring(tree, encoding='unicode').replace(
            ' xmlns="http://www.w3.org/1999/xhtml"', '')


class PagesInOtherLanguagesTest(CalibreTest):

    def test_english_page_in_polish_book(self):
        out = self.run_hyph('<p>a banana <i>banana</i> banana</p>', EN)
        self.assertIn('<p>a ba-na-na <i>ba-na-na</i> ba-na-na</p>', out)
        # Kindle has an English dictionary: the language stays
        self.assertIn('<html xml:lang="en" lang="en">', out)

    def test_language_on_body_wrapper_or_paragraphs(self):
        for body in ('<div lang="en"><p>banana</p></div>',
                     '<p xml:lang="en">banana</p><p xml:lang="en">banana</p>'
                     '<p>dom</p>'):
            out = self.run_hyph(body)
            self.assertIn('lang="en"', out)
            self.assertIn('>ba-na-na<', out)
        out = self.run_hyph('<p>dom</p><div lang="en"><p>banana</p></div>')
        self.assertIn('<p>dom</p>', out)

    def test_polish_page_in_english_book(self):
        out = self.run_hyph('<p>w kolorowa banana</p>', ' lang="pl"', 'en')
        # no language: Kindle has no Polish dictionary
        self.assertIn('<html><head>', out)
        self.assertIn('<p>w' + NB + 'ko-lo-ro-wa ba-na-na</p>', out)

    def test_unmarked_polish_page_in_english_book(self):
        for attrs in ('', EN):
            out = self.run_hyph('<p>%s kolorowa</p>' % POLISH_TEXT, attrs,
                                'en')
            self.assertIn('ko-lo-ro-wa', out)
            self.assertIn('<html><head>', out)

    def test_language_unknown_to_kindle(self):
        # hyphenated, so without the language, as Polish texts
        out = self.run_hyph('<p>v banana</p>', ' lang="cs"')
        self.assertIn('<html><head>', out)
        self.assertIn('<p>v ba-na-na</p>', out)

    def test_page_without_dictionary(self):
        out = self.run_hyph('<p>a kolorowa ba\u00adnana</p>', ' lang="la"')
        self.assertIn('<html lang="la">', out)
        self.assertIn('<p>a kolorowa ba\u00adnana</p>', out)

    def test_heading_of_english_page(self):
        out = self.run_hyph('<h1>a ba\u00adnana</h1><p>banana</p>', EN)
        self.assertIn('<h1>a banana</h1>', out)

    def test_polish_paragraph_in_english_page(self):
        out = self.run_hyph('<p>banana banana</p><p lang="pl">w kolorowa</p>',
                            EN)
        self.assertIn('<p>w' + NB + 'ko-lo-ro-wa</p>', out)
        # English book: inside a page in another language the text needs
        # its own
        out = self.run_hyph('<p>banana banana</p><p lang="en">banana</p>',
                            ' lang="de"', 'en')
        self.assertIn('<p lang="en">ba-na-na</p>', out)

    def test_other_language_on_html_than_on_body(self):
        tree = page('<p>banana</p>', ' lang="pl"')
        tree[1].set('lang', 'en')
        out = etree.tostring(hyphenate_and_fix_conjunctions(
            tree, '-', hyphenation.polish_hyphenator(), False, 'pl'),
            encoding='unicode')
        self.assertEqual(out.count('lang='), 1)
        self.assertIn('<body lang="en"><p>ba-na-na</p>', out)

    def test_twice_same(self):
        once = self.run_hyph('<p>a banana</p>', EN).replace('-', '\u00ad')
        tree = etree.fromstring(once.replace(
            '<html', '<html xmlns="http://www.w3.org/1999/xhtml"').encode())
        twice = hyphenate_and_fix_conjunctions(
            tree, '\u00ad', hyphenation.polish_hyphenator(), False, 'pl')
        self.assertIn('ba\u00adna\u00adna', once)
        self.assertEqual(etree.tostring(twice, encoding='unicode').replace(
            ' xmlns="http://www.w3.org/1999/xhtml"', ''), once)


class QuotesTest(CalibreTest):

    def test_quote_not_hyphenated(self):
        for attr in ('xml:lang', 'lang'):
            out = self.run_hyph(
                '<p>kolorowa kolorowa kolorowa</p><blockquote %s="en"><p>a '
                'banana <i>banana</i> banana</p></blockquote>' % attr)
            self.assertIn('<blockquote %s="en"><p>a banana <i>banana</i> '
                          'banana</p>' % attr, out)

    def test_polish_text_after_foreign_words(self):
        out = self.run_hyph('<p>kolorowa <em xml:lang="fr">déjà vu</em> '
                            'kolorowa i w domu</p>')
        self.assertIn('<em xml:lang="fr">déjà vu</em> ko-lo-ro-wa i' + NB
                      + 'w' + NB + 'do-mu</p>', out)


class WronglyMarkedTest(CalibreTest):

    def test_polish_page_marked_as_english(self):
        for attrs, body in ((EN, '<p>%s kolorowa</p>'),
                            ('', '<div xml:lang="en-GB"><p>%s kolorowa</p>'
                                 '</div>'),
                            ('', '<p lang="en">%s</p><p lang="en">kolorowa'
                                 '</p>')):
            out = self.run_hyph(body % POLISH_TEXT, attrs)
            self.assertIn('ko-lo-ro-wa', out)
            self.assertNotIn('lang=', out)

    def test_short_page(self):
        # believed, unless a longer Polish page of the book is marked so
        self.assertIn('kolorowa', self.run_hyph('<p>kolorowa</p>', EN))
        out = self.run_hyph('<p>kolorowa</p>', EN, wrong=['en'])
        self.assertIn('ko-lo-ro-wa', out)
        self.assertNotIn('lang=', out)

    def test_long_english_page_beside_wrongly_marked_ones(self):
        out = self.run_hyph('<p>%s banana</p>' % ENGLISH_TEXT, EN,
                            wrong=['en'])
        self.assertIn('ba-na-na', out)
        self.assertIn('lang="en"', out)

    def test_copyright_page_with_foreign_names(self):
        # Kerouac, Ginsberg - Listy: Polish letters are only 1.4%
        body = '<p>%s ą ę ł ś ż ź kolorowa</p>' % ENGLISH_TEXT
        out = self.run_hyph(body, EN, wrong=['en'])
        self.assertIn('ko-lo-ro-wa', out)
        self.assertNotIn('lang=', out)
        # no other page of the book is marked wrongly: believed
        self.assertIn('lang="en"', self.run_hyph(body, EN))

    def test_page_without_words(self):
        # Remigiusz Mróz: a page with a code of the shop only; a cover
        for body in ('<p>NzkxNjY1ODQ1ODUzODY</p>', '<p><img alt=""/></p>'):
            self.assertNotIn('lang=', self.run_hyph(body, EN))

    def test_polish_paragraphs_in_page_marked_as_english(self):
        out = self.run_hyph('<p>dom</p><p lang="pl">kolorowa</p>', EN)
        self.assertIn('<p>ko-lo-ro-wa</p>', out)
        self.assertNotIn('lang=', out)

    def test_long_polish_text_marked_as_quote(self):
        # Goci: long parts of Polish paragraphs in <span xml:lang="en-US">
        out = self.run_hyph('<p>%s<span xml:lang="en-US">%s kolorowa</span>'
                            '</p>' % (POLISH_TEXT * 2, POLISH_TEXT))
        self.assertIn('ko-lo-ro-wa</span>', out)
        self.assertNotIn('lang=', out)

    def test_empty_language(self):
        self.assertIn('ko-lo-ro-wa',
                      self.run_hyph('<p>kolorowa</p>', ' lang=""'))

    def test_wrongly_marked_languages(self):
        polish = page('<p>%s</p>' % POLISH_TEXT, EN)
        english = page('<p>%s</p>' % ENGLISH_TEXT, ' lang="en"')
        german = page('<p>Haus</p>', ' lang="de"')
        broken = etree.fromstring('<x/>')
        self.assertEqual(wrongly_marked_languages(
            [broken, english, german, polish], 'pl'), {'en'})
        self.assertEqual(wrongly_marked_languages([english, german], 'pl'),
                         frozenset())
        # one Polish page of an English book says nothing about the others
        self.assertEqual(wrongly_marked_languages([polish], 'en'),
                         frozenset())
        self.assertEqual(PageLanguages(polish, 'en').page, 'pl')


class NotHyphenatedTest(CalibreTest):
    """Hyphenation turned off: the reader needs the language of the text."""

    def test_foreign_page_keeps_language(self):
        out = self.run_hyph('<p>a ba\u00adnana</p>', ' lang="en-GB"',
                            skip=True)
        self.assertIn('<html xml:lang="en-GB">', out)
        self.assertIn('<p>a banana</p>', out)

    def test_wrong_language_corrected(self):
        tree = page('<p>w %s</p>' % POLISH_TEXT, EN)
        tree[1].set('lang', 'en')
        out = etree.tostring(hyphenate_and_fix_conjunctions(
            tree, '-', None, True, 'pl'), encoding='unicode')
        self.assertIn('xml:lang="pl"', out)
        self.assertEqual(out.count('lang='), 1)


class QfixPagesTest(CalibreTest):
    """The whole qfix of a Polish book with pages in two languages."""

    def fix(self, pages):
        d = tempfile.mkdtemp(prefix='eqt-test-')
        self.addCleanup(shutil.rmtree, d)
        opf = OPF % '<dc:language>pl</dc:language>'
        items = refs = ''
        for i in range(1, len(pages)):
            items += ('<item id="t%d" href="t%d.xhtml" media-type='
                      '"application/xhtml+xml"/>' % (i, i))
            refs += '<itemref idref="t%d"/>' % i
        opf = opf.replace('</manifest>', items + '</manifest>').replace(
            '</spine>', refs + '</spine>')
        with zipfile.ZipFile(os.path.join(d, 'b.epub'), 'w') as z:
            z.writestr('mimetype', 'application/epub+zip')
            z.writestr(
                'META-INF/container.xml',
                '<?xml version="1.0"?><container version="1.0" xmlns="urn:'
                'oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                '<rootfile full-path="content.opf" media-type="application/'
                'oebps-package+xml"/></rootfiles></container>')
            z.writestr('content.opf', opf)
            z.writestr('toc.ncx', NCX)
            for i, text in enumerate(pages):
                z.writestr('t%s.xhtml' % (i or ''), text)
        with redirect_stdout(io.StringIO()):
            qfix(d, 'b.epub', os.path.join(d, 'MOH'), True, False, None,
                 False, True, False, False, False, False, None, False)
        with zipfile.ZipFile(os.path.join(d, 'MOH', 'b_moh.epub')) as z:
            return [z.read('t%s.xhtml' % (i or '')).decode()
                    for i in range(len(pages))]

    def test_book(self):
        polish = '<p>%s kolorowa</p>' % (POLISH_TEXT * 4)
        out = self.fix([PAGE % ('', polish),
                        PAGE % (EN, '<p>%s banana</p>' % ENGLISH_TEXT),
                        PAGE % (EN, '<p>a banana</p>')])
        self.assertIn('ko%slo%sro%swa' % ((HYPHEN_MARK,) * 3), out[0])
        for text in out[1:]:
            self.assertIn('ba%sna%sna' % ((HYPHEN_MARK,) * 2), text)
            self.assertIn('lang="en"', text)
        # the same short page beside a Polish one marked as English
        out = self.fix([PAGE % (EN, polish), PAGE % (EN, '<p>kolorowa</p>')])
        for text in out:
            self.assertIn('ko%slo%sro%swa' % ((HYPHEN_MARK,) * 3), text)
            self.assertNotIn('lang="en"', text)


if __name__ == '__main__':
    unittest.main()
