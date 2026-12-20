# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#
import io
import json
import os
import shutil
import tarfile
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from unittest import mock

from lxml import etree

from lib import hyphenation
from lib.epubqfix import (hyphenate_and_fix_conjunctions, qfix, HYPHEN_MARK,
                          fix_various_opf_problems,
                          keep_single_letters_with_next_word)
from lib.hyphenation import (dictionary_name, hyphenator_for, language_parts,
                             looks_polish, parse_hyphen_min,
                             primary_language, WORD_RE)

LOCALES = {'de': 'hyph_de_DE.dic', 'de_AT': 'hyph_de_AT.dic',
           'en_AU': 'hyph_en_GB.dic', 'en_GB': 'hyph_en_GB.dic',
           'en_US': 'hyph_en_US.dic', 'pl_PL': 'hyph_pl_PL.dic',
           'pt_BR': 'hyph_pt_BR.dic', 'pt_PT': 'hyph_pt_PT.dic',
           'sr_CS': 'hyph_sr.dic', 'sr_Latn_RS': 'hyph_sr-Latn.dic',
           'sr_RS': 'hyph_sr.dic', 'sv_SE': 'hyph_sv.dic'}
POLISH_TEXT = ('Zażółć gęślą jaźń. Pchnąć w tę łódź jeża lub ośm skrzyń '
               'fig. Ślązaczka łże, że ćma ździebko się spóźniła. ') * 10
ENGLISH_TEXT = ('The quick brown fox jumps over a lazy dog and then '
                'goes back to the forest to sleep. ') * 10
# a dictionary: a hyphen before "na" ("ba-na-na")
DIC = b'UTF-8\nLEFTHYPHENMIN 2\nRIGHTHYPHENMIN %d\n1na\n'


def make_calibre_dir(dics, locales):
    """A folder like calibre's resources/hyphenation."""
    d = tempfile.mkdtemp(prefix='eqt-test-')
    with open(os.path.join(d, 'locales.json'), 'w') as f:
        json.dump(locales, f)
    with tarfile.open(os.path.join(d, 'dictionaries.tar.xz'), 'w:xz') as tf:
        for name, data in dics.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return d


class LanguageCodesTest(unittest.TestCase):

    def test_parts(self):
        self.assertEqual(language_parts('sr-Latn-RS'), ('sr', 'Latn', 'RS'))
        self.assertEqual(language_parts(' EN_gb '), ('en', None, 'GB'))
        self.assertEqual(language_parts('es-419'), ('es', None, '419'))
        self.assertEqual(language_parts('de-1996'), ('de', None, None))
        self.assertEqual(language_parts(None), ('', None, None))

    def test_primary_language(self):
        for code in ('pl', 'PL', 'pl-PL', 'pl_pl', 'pol', ' pl '):
            self.assertEqual(primary_language(code), 'pl', code)
        self.assertEqual(primary_language('ger'), 'de')
        self.assertEqual(primary_language('fr'), 'fr')

    def test_dictionary_name(self):
        for code, name in (('en', 'hyph_en_US.dic'),
                           ('eng', 'hyph_en_US.dic'),
                           ('en-GB', 'hyph_en_GB.dic'),
                           ('en-AU', 'hyph_en_GB.dic'),
                           ('en-XX', 'hyph_en_US.dic'),
                           ('de', 'hyph_de_DE.dic'),
                           ('de-AT', 'hyph_de_AT.dic'),
                           ('pt', 'hyph_pt_PT.dic'),
                           ('pt-br', 'hyph_pt_BR.dic'),
                           ('sr', 'hyph_sr.dic'),
                           ('sr-Latn', 'hyph_sr-Latn.dic'),
                           ('sv', 'hyph_sv.dic'),
                           ('fr', None), ('und', None), ('', None)):
            self.assertEqual(dictionary_name(LOCALES, code), name, code)

    def test_words_with_combining_marks(self):
        self.assertEqual(WORD_RE.findall('मराठी भाषा'),
                         ['मराठी', ' ', 'भाषा'])
        self.assertEqual(WORD_RE.findall('a, b'), ['a', ',', ' ', 'b'])


class HyphenMinTest(unittest.TestCase):

    def test_polish(self):
        words = ('tylko', 'sobie', 'kolorowa', 'nieprawdopodobnie')
        for hyphen_min, expected in (
                (None, 'tyl-ko so-bie ko-lo-ro-wa nie-praw-do-po-dob-nie'),
                ((2, 2), 'tyl-ko so-bie ko-lo-ro-wa nie-praw-do-po-dob-nie'),
                ((2, 3), 'tylko so-bie ko-lo-rowa nie-praw-do-po-dob-nie'),
                ((3, 3), 'tylko sobie kolo-rowa nie-praw-do-po-dob-nie'),
                ((5, 5), 'tylko sobie kolorowa niepraw-do-po-dobnie')):
            h, name = hyphenator_for('pl', hyphen_min)
            self.assertEqual(name, 'hyph_pl_PL.dic')
            self.assertEqual(' '.join(h.inserted(w, '-') for w in words),
                             expected, hyphen_min)

    def test_shared_dictionary_not_changed(self):
        polish = hyphenation.polish_hyphenator()
        self.assertIs(hyphenator_for('pl', (2, 2))[0], polish)
        h = hyphenator_for('pl', (3, 4))[0]
        self.assertIsNot(h, polish)
        self.assertEqual((h.left, h.right), (3, 4))
        self.assertEqual((polish.left, polish.right), (2, 2))
        self.assertEqual(hyphenator_for('pl')[0].inserted('tylko', '-'),
                         'tyl-ko')

    def test_no_dictionary(self):
        self.assertEqual(hyphenator_for('und', (3, 3)), (None, 'no language'))
        self.assertIsNone(hyphenation.with_hyphen_min(None, (3, 3)))

    def test_parse(self):
        for text, value in (('2/3', (2, 3)), ('5/2', (5, 2)),
                            (' 3 / 3 ', (3, 3))):
            self.assertEqual(parse_hyphen_min(text), value)
        for text in ('1/3', '2/6', '0/0', '2', '23', '2-3', '2/3/4', 'a/b',
                     '', None, '2.5/3'):
            self.assertIsNone(parse_hyphen_min(text), text)


class LooksPolishTest(unittest.TestCase):

    def test_polish(self):
        self.assertTrue(looks_polish([POLISH_TEXT]))

    def test_english_with_polish_names(self):
        self.assertFalse(looks_polish([ENGLISH_TEXT, 'Łódź, Wałęsa']))

    def test_too_short(self):
        self.assertFalse(looks_polish(['Zażółć gęślą jaźń']))


class CalibreDictionariesTest(unittest.TestCase):

    def setUp(self):
        hyphenation._cache.clear()
        self.addCleanup(hyphenation._cache.clear)
        self.dir = make_calibre_dir(
            {'hyph_en_US.dic': DIC % 3, 'hyph_en_GB.dic': DIC % 1},
            {'en_US': 'hyph_en_US.dic', 'en_GB': 'hyph_en_GB.dic',
             'de_DE': 'hyph_de_DE.dic'})
        self.addCleanup(shutil.rmtree, self.dir)
        patcher = mock.patch.object(hyphenation, 'find_calibre_hyphenation',
                                    return_value=self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_dictionary_with_shortest_parts(self):
        h, name = hyphenator_for('en')
        self.assertEqual(name, 'hyph_en_US.dic')
        self.assertEqual(h.inserted('banana', '-'), 'ba-nana')  # right 3
        h, name = hyphenator_for('en-GB')
        self.assertEqual(h.inserted('banana', '-'), 'ba-na-na')  # right 1

    def test_shortest_parts_not_shorter_than_in_dictionary(self):
        # en_US has 3 letters at the end, en_GB 1 (as "ba-na-na" shows)
        for code, hyphen_min, word in (
                ('en', (2, 2), 'ba-nana'),      # the dictionary keeps 3
                ('en', (3, 2), 'banana'),
                ('en-GB', (2, 2), 'ba-na-na'),
                ('en-GB', (2, 3), 'ba-nana'),
                ('en-GB', (4, 2), 'bana-na')):
            h, name = hyphenator_for(code, hyphen_min)
            self.assertEqual(h.inserted('banana', '-'), word,
                             (code, hyphen_min))
        # the dictionary kept by the cache is not changed
        self.assertEqual(hyphenator_for('en-GB')[0].inserted('banana', '-'),
                         'ba-na-na')

    def test_no_dictionary(self):
        self.assertEqual(hyphenator_for('fr'),
                         (None, 'no dictionary in calibre'))

    def test_dictionary_missing_in_archive(self):
        h, reason = hyphenator_for('de')
        self.assertIsNone(h)
        self.assertIn('cannot read hyph_de_DE.dic', reason)

    def test_polish_without_calibre(self):
        with mock.patch.object(hyphenation, 'find_calibre_hyphenation',
                               return_value=None):
            h, name = hyphenator_for('pl-PL')
            self.assertEqual(name, 'hyph_pl_PL.dic')
            self.assertEqual(h.inserted('kolorowa', '-'), 'ko-lo-ro-wa')
            self.assertEqual(hyphenator_for('en'),
                             (None, 'calibre not found'))

    def test_no_language(self):
        self.assertEqual(hyphenator_for('und'), (None, 'no language'))

    def test_calibre_dirs(self):
        dirs = hyphenation.calibre_dirs()
        self.assertTrue(all(d.endswith('hyphenation') for d in dirs))
        self.assertIn(os.path.join('/opt/calibre/resources', 'hyphenation'),
                      dirs)


XHTML = ('<?xml version="1.0" encoding="utf-8"?>'
         '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>T</title>'
         '</head><body>%s</body></html>')


class HyphenateBookLanguageTest(unittest.TestCase):

    def run_hyph(self, body, lang, hyph, skip=False):
        tree = etree.fromstring((XHTML % body).encode())
        tree = hyphenate_and_fix_conjunctions(tree, '-', hyph, skip, lang)
        return etree.tostring(tree, encoding='unicode')

    def test_english(self):
        h = hyphenation.hyphenator_from_bytes(DIC % 1)
        out = self.run_hyph('<p>a banana</p><p xml:lang="pl">banana</p>',
                            'en', h)
        self.assertIn('<html xmlns="http://www.w3.org/1999/xhtml">', out)
        # no non-breaking space after "a"; the Polish paragraph is left
        self.assertIn('<p>a ba-na-na</p><p xml:lang="pl">banana</p>', out)

    def test_polish(self):
        out = self.run_hyph('<p>w kolorowa</p><p xml:lang="pl-pl">kolorowa'
                            '</p>', 'pl', hyphenation.polish_hyphenator())
        self.assertIn('<html xmlns="http://www.w3.org/1999/xhtml">', out)
        self.assertIn('<p>w ko-lo-ro-wa</p>', out)
        self.assertIn('>ko-lo-ro-wa</p>', out)

    def test_hyphenated_word_hyphenated_anew(self):
        # soft hyphens of the publisher or of an earlier qfix: the word is
        # hyphenated anew as a whole, not part by part
        h = hyphenation.hyphenator_from_bytes(DIC % 1)
        out = self.run_hyph('<p>bana\u00adna banana</p>', 'en', h)
        self.assertIn('<p>ba-na-na ba-na-na</p>', out)

    def test_polish_hyphenated_word_hyphenated_anew(self):
        # parts hyphenated one by one were wrong: "wy-ob-ra-żam" (Tusk),
        # "Jed-na-kże" (1.3)
        out = self.run_hyph('<p>wy\u00adobra\u00adżam Jed\u00adnakże '
                            'kolorowa</p>', 'pl',
                            hyphenation.polish_hyphenator())
        self.assertIn('<p>wy-obra-żam Jed-nak-że ko-lo-ro-wa</p>', out)

    def test_hyphen_next_to_tag_kept(self):
        # a word split by tags: the soft hyphen where it is split stays,
        # soft hyphens which are not inside a word go
        out = self.run_hyph('<p>tak nas <em>kar\u00ad</em><em>\u00admiło'
                            '</em> raz\u00ad, <span>\u00ad</span></p>', 'pl',
                            hyphenation.polish_hyphenator())
        self.assertIn('<p>tak nas <em>kar-</em><em>-mi-ło</em> raz, '
                      '<span>-</span></p>', out)

    def test_polish_twice_same(self):
        hyph = hyphenation.polish_hyphenator()
        tree = etree.fromstring((XHTML % '<p>Wyobrażam sobie Ukrainie '
                                 'i Broadwayu. <em>kar\u00ad</em>'
                                 '<em>miło</em></p>').encode())
        once = hyphenate_and_fix_conjunctions(tree, HYPHEN_MARK, hyph,
                                              False, 'pl')
        once = etree.tostring(once, encoding='unicode')
        twice = hyphenate_and_fix_conjunctions(
            etree.fromstring(once.encode()), HYPHEN_MARK, hyph, False,
            'pl')
        self.assertIn(HYPHEN_MARK, once)
        self.assertEqual(etree.tostring(twice, encoding='unicode'), once)

    def test_skip(self):
        out = self.run_hyph('<p>ba­nana</p>', 'en', None, skip=True)
        self.assertIn('<p>banana</p>', out)
        # not hyphenated: the reader needs the language of the text
        self.assertIn('xml:lang="en"', out)

    def test_no_language_on_html_and_body(self):
        tree = etree.fromstring((
            '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="pl" '
            'lang="pl"><head><title>T</title></head><body xml:lang="pl" '
            'lang="pl"><p xml:lang="en">a</p><p>w kolorowa</p></body>'
            '</html>').encode())
        out = etree.tostring(hyphenate_and_fix_conjunctions(
            tree, '-', hyphenation.polish_hyphenator(), False, 'pl'),
            encoding='unicode')
        self.assertIn('<html xmlns="http://www.w3.org/1999/xhtml"><head>',
                      out)
        self.assertIn('<body><p xml:lang="en">a</p>', out)
        self.assertIn('<p>w ko-lo-ro-wa</p>', out)

    def test_no_language_on_page_wrapper(self):
        # drewnianyrower.com (Wydawnictwo MAG): <body><div xml:lang="pl-PL">
        # around the chapter
        out = self.run_hyph(
            '<div id="c" xml:lang="pl-PL"><div class="story">'
            '<p xml:lang="en">a</p><p>w kolorowa</p></div></div>',
            'pl', hyphenation.polish_hyphenator())
        self.assertIn('<body><div id="c"><div class="story">'
                      '<p xml:lang="en">a</p><p>w ko-lo-ro-wa</p>', out)

    def test_no_language_on_page_wrapper_beside_line(self):
        # a line of the shop at the top of the first chapter
        out = self.run_hyph(
            '<div style="font-style:italic">Dokument</div><div>nr 1</div>'
            '<div id="c" xml:lang="pl-PL"><p>%s</p></div>' %
            ' '.join(['kolorowa'] * 20), 'pl',
            hyphenation.polish_hyphenator())
        self.assertNotIn('lang=', out)
        self.assertIn('<div id="c"><p>ko-lo-ro-wa', out)

    def test_no_language_of_book_on_paragraphs(self):
        # InDesign (Wydawnictwo Karakter): the language on every paragraph
        out = self.run_hyph(
            '<div><h1 lang="pl-PL">kolorowa</h1><p lang="pl-PL">kolorowa</p>'
            '<p lang="pl-PL">a <span xml:lang="en-GB">banana</span></p>'
            '<p><i xml:lang="pl">kolorowa</i></p></div>', 'pl',
            hyphenation.polish_hyphenator())
        self.assertNotIn('lang="pl', out)
        # headings are not hyphenated
        self.assertIn('<h1>kolorowa</h1><p>ko-lo-ro-wa</p>', out)
        self.assertIn('<span xml:lang="en-GB">banana</span>', out)
        self.assertIn('<i>ko-lo-ro-wa</i>', out)

    def test_language_kept_inside_another_language(self):
        out = self.run_hyph(
            '<blockquote xml:lang="en"><p>the <span xml:lang="pl">kolorowa'
            '</span></p></blockquote><p lang="de">Haus</p>', 'pl',
            hyphenation.polish_hyphenator())
        self.assertIn('<blockquote xml:lang="en"><p>the <span xml:lang="pl">',
                      out)
        self.assertIn('<p lang="de">', out)


NB = ' '


class SpacedWordsTest(unittest.TestCase):
    """Letter-spaced words ("t o  j e s t") do not run together."""

    def fix(self, text):
        return keep_single_letters_with_next_word(text)

    def test_spaced_words_keep_gap(self):
        self.assertEqual(
            self.fix('Mówię: t o  j e s t  t e k s t.'),
            'Mówię: t' + NB + 'o' + NB + ' j' + NB + 'e' + NB + 's' + NB
            + 't' + NB + ' t' + NB + 'e' + NB + 'k' + NB + 's' + NB + 't.')

    def test_spaced_words_with_non_breaking_spaces(self):
        # Legimi: letters apart by a non-breaking space, words by more
        for gap in (NB + ' ' + NB, NB + ' ', ' ' + NB, NB + NB, '   '):
            self.assertEqual(
                self.fix('n' + NB + 'i' + NB + 'e' + gap + 'm' + NB + 'a'),
                'n' + NB + 'i' + NB + 'e' + NB + ' m' + NB + 'a', repr(gap))

    def test_spaced_words_in_heading_at_start(self):
        self.assertEqual(self.fix('p r z e d  c a ł y m'),
                         'p' + NB + 'r' + NB + 'z' + NB + 'e' + NB + 'd'
                         + NB + ' c' + NB + 'a' + NB + 'ł' + NB + 'y'
                         + NB + 'm')

    def test_new_line_is_not_a_gap_between_words(self):
        # the source may wrap a line between two letters of one word
        self.assertEqual(self.fix('j e\n    s t  t o'),
                         'j' + NB + 'e' + NB + 's' + NB + 't' + NB + ' t'
                         + NB + 'o')

    def test_one_letter_word_among_spaced_words(self):
        self.assertEqual(self.fix('p o s z e d ł  w  l a s'),
                         'p' + NB + 'o' + NB + 's' + NB + 'z' + NB + 'e'
                         + NB + 'd' + NB + 'ł' + NB + ' w' + NB + ' l' + NB
                         + 'a' + NB + 's')

    def test_last_letter_outside_the_tag(self):
        # Cash: <span class="ls"> Z r ó b m y  t </span>o
        tree = etree.fromstring((XHTML % (
            '<p>„<span>' + NB + 'Z' + NB + 'r' + NB + 'ó' + NB + 'b' + NB
            + 'm' + NB + 'y' + NB + NB + 't' + NB + '</span>o”.</p>'))
            .encode())
        tree = hyphenate_and_fix_conjunctions(tree, '-', None, True, 'pl')
        self.assertIn('<span>' + NB + 'Z' + NB + 'r' + NB + 'ó' + NB + 'b'
                      + NB + 'm' + NB + 'y' + NB + ' t' + NB + '</span>o',
                      etree.tostring(tree, encoding='unicode'))

    def test_one_letter_words_only_as_before(self):
        self.assertEqual(self.fix('a i  w domu'),
                         'a' + NB + 'i' + NB + 'w' + NB + 'domu')
        self.assertEqual(self.fix('t o  w'), 't' + NB + 'o' + NB + 'w')

    def test_one_spaced_word_as_before(self):
        self.assertEqual(self.fix('t o  jest'), 't' + NB + 'o' + NB + 'jest')

    def test_ordinary_text_as_before(self):
        # two spaces after a conjunction in ordinary text: one
        # non-breaking space, as before
        self.assertEqual(self.fix('Był w  domu i  w ogrodzie.'),
                         'Był w' + NB + 'domu i' + NB + 'w' + NB
                         + 'ogrodzie.')
        self.assertEqual(self.fix('a  kot'), 'a' + NB + 'kot')
        self.assertEqual(self.fix('Ala ma kota.'), 'Ala ma kota.')
        self.assertEqual(self.fix('Rok 1 9  3 9.'), 'Rok 1' + NB + '9'
                         + NB + '3' + NB + '9.')

    def test_polish_book(self):
        tree = etree.fromstring((XHTML % '<p>To <em>n i e  j e s t</em> '
                                 'w porządku.</p>').encode())
        tree = hyphenate_and_fix_conjunctions(
            tree, '-', hyphenation.polish_hyphenator(), False, 'pl')
        out = etree.tostring(tree, encoding='unicode')
        self.assertIn('<em>n' + NB + 'i' + NB + 'e' + NB + ' j' + NB + 'e'
                      + NB + 's' + NB + 't</em> w' + NB + 'po-rząd-ku.',
                      out)

    def test_english_book_unchanged(self):
        tree = etree.fromstring((XHTML % '<p>t o  b e</p>').encode())
        tree = hyphenate_and_fix_conjunctions(tree, '-', None, True, 'en')
        self.assertIn('<p>t o  b e</p>', etree.tostring(tree,
                                                        encoding='unicode'))


OPF = ('<?xml version="1.0" encoding="utf-8"?>'
       '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" '
       'unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/'
       'elements/1.1/"><dc:title>T</dc:title><dc:identifier id="id">x'
       '</dc:identifier>%s</metadata><manifest><item id="t" href="t.xhtml"'
       ' media-type="application/xhtml+xml"/><item id="ncx" href="toc.ncx"'
       ' media-type="application/x-dtbncx+xml"/></manifest>'
       '<spine toc="ncx"><itemref idref="t"/></spine></package>')
NCX = ('<?xml version="1.0" encoding="utf-8"?>'
       '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
       '<head/><docTitle><text>T</text></docTitle><navMap><navPoint id="n" '
       'playOrder="1"><navLabel><text>T</text></navLabel><content '
       'src="t.xhtml"/></navPoint></navMap></ncx>')


class BookLanguageTest(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='eqt-test-')
        self.addCleanup(shutil.rmtree, self.dir)

    def fix_language(self, lang_tag, text):
        xhtml = os.path.join(self.dir, 't.xhtml')
        with open(xhtml, 'w', encoding='utf-8') as f:
            f.write(XHTML % ('<p>%s</p>' % text))
        soup = etree.fromstring((OPF % lang_tag).encode())
        out = io.StringIO()
        with redirect_stdout(out):
            soup = fix_various_opf_problems(soup, self.dir, [xhtml],
                                            ['t.xhtml'])
        return (soup.xpath('//dc:language/text()', namespaces={
            'dc': 'http://purl.org/dc/elements/1.1/'}), out.getvalue())

    def test_other_language_kept(self):
        self.assertEqual(self.fix_language(
            '<dc:language>en</dc:language>', ENGLISH_TEXT)[0], ['en'])

    def test_polish_text_with_wrong_language(self):
        langs, out = self.fix_language('<dc:language>en</dc:language>',
                                       POLISH_TEXT)
        self.assertEqual(langs, ['pl'])
        self.assertIn('The text of the book is Polish, not "en"', out)

    def test_polish_variants(self):
        for tag in ('<dc:language>pl-PL</dc:language>',
                    '<dc:language>pol</dc:language>'):
            self.assertEqual(self.fix_language(tag, ENGLISH_TEXT)[0],
                             ['pl'], tag)

    def test_missing_with_polish_text(self):
        for tag in ('<dc:language>und</dc:language>',
                    '<dc:language> </dc:language>',
                    '<dc:language></dc:language>', ''):
            langs, out = self.fix_language(tag, POLISH_TEXT)
            self.assertEqual(langs, ['pl'], tag)
            self.assertIn(': pl', out)

    def test_missing_with_other_text(self):
        # a book without a language is not taken for a Polish one
        langs, out = self.fix_language('', ENGLISH_TEXT)
        self.assertEqual(langs, ['und'])
        self.assertIn('Setting missing book language to: und', out)
        langs, out = self.fix_language('<dc:language></dc:language>',
                                       ENGLISH_TEXT)
        self.assertEqual(langs, ['und'])
        self.assertIn('Book language is empty and the text is not Polish',
                      out)

    def test_no_language_codes_kept_with_other_text(self):
        for code in ('und', 'zxx', 'mul'):
            langs, out = self.fix_language(
                '<dc:language>%s</dc:language>' % code, ENGLISH_TEXT)
            self.assertEqual(langs, [code])
            self.assertNotIn('language', out)


class QfixLanguageTest(unittest.TestCase):
    """The whole qfix of an English book with and without calibre."""

    def setUp(self):
        hyphenation._cache.clear()
        self.addCleanup(hyphenation._cache.clear)
        self.dir = tempfile.mkdtemp(prefix='eqt-test-')
        self.addCleanup(shutil.rmtree, self.dir)
        self.make_book('<dc:language>en-US</dc:language>',
                       '<p>%s</p><p>a banana</p>' % ENGLISH_TEXT)

    def make_book(self, language, body):
        with zipfile.ZipFile(os.path.join(self.dir, 'b.epub'), 'w') as z:
            z.writestr('mimetype', 'application/epub+zip')
            z.writestr(
                'META-INF/container.xml',
                '<?xml version="1.0"?><container version="1.0" xmlns="urn:'
                'oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                '<rootfile full-path="content.opf" media-type="application/'
                'oebps-package+xml"/></rootfiles></container>')
            z.writestr('content.opf', OPF % language)
            z.writestr('toc.ncx', NCX)
            z.writestr('t.xhtml', XHTML % body)

    def run_qfix(self, calibre_dir):
        with mock.patch.object(hyphenation, 'find_calibre_hyphenation',
                               return_value=calibre_dir):
            out = io.StringIO()
            with redirect_stdout(out):
                qfix(self.dir, 'b.epub', os.path.join(self.dir, 'MOH'),
                     True, False, None, False, True, False, False, False,
                     False, None, False)
        with zipfile.ZipFile(os.path.join(self.dir, 'MOH',
                                          'b_moh.epub')) as z:
            return (z.read('content.opf').decode(),
                    z.read('t.xhtml').decode(), out.getvalue())

    def test_with_calibre(self):
        cdir = make_calibre_dir({'hyph_en_US.dic': DIC % 2},
                                {'en_US': 'hyph_en_US.dic'})
        self.addCleanup(shutil.rmtree, cdir)
        opf, xhtml, out = self.run_qfix(cdir)
        self.assertIn('<dc:language>en-US</dc:language>', opf)
        self.assertNotIn('lang=', xhtml)
        self.assertIn('a ba%sna%sna' % (HYPHEN_MARK, HYPHEN_MARK), xhtml)
        self.assertIn('dictionary for the book language "en-US": '
                      'hyph_en_US.dic', out)

    def test_without_calibre(self):
        opf, xhtml, out = self.run_qfix(None)
        self.assertIn('<dc:language>en-US</dc:language>', opf)
        self.assertNotIn(HYPHEN_MARK, xhtml)
        self.assertIn('a banana', xhtml)
        self.assertIn('No hyphenation dictionary for the book language '
                      '"en-US" (calibre not found)', out)

    def test_without_language(self):
        # an English book without a language: not hyphenated (also with
        # calibre), single letters ("a") not kept with the next word,
        # "und" in the metadata
        self.make_book('', '<p>%s</p><p>a banana</p>' % ENGLISH_TEXT)
        cdir = make_calibre_dir({'hyph_en_US.dic': DIC % 2},
                                {'en_US': 'hyph_en_US.dic'})
        self.addCleanup(shutil.rmtree, cdir)
        opf, xhtml, out = self.run_qfix(cdir)
        self.assertIn('<dc:language>und</dc:language>', opf)
        self.assertNotIn(HYPHEN_MARK, xhtml)
        self.assertIn('<p>a banana</p>', xhtml)
        self.assertIn('The language of the book is unknown ("und"). '
                      'Hyphenating is turned OFF', out)

    def test_polish_without_language(self):
        self.make_book('', '<p>%s</p><p>w kolorowa</p>' % POLISH_TEXT)
        opf, xhtml, out = self.run_qfix(None)
        self.assertIn('<dc:language>pl</dc:language>', opf)
        self.assertIn('w\u00a0ko%slo%sro%swa' % ((HYPHEN_MARK,) * 3), xhtml)

    def test_page_wrapper_before_hidden_div(self):
        # drewnianyrower.com (Wydawnictwo MAG): a hidden div after the wrapper
        # of the whole page
        self.make_book(
            '<dc:language>pl</dc:language>',
            '<div id="c" xml:lang="pl-PL"><p>%s</p><p>kolorowa</p></div>'
            '<div style="padding:0;border:0;text-indent:0;line-height:'
            'normal;margin:0 1cm 0.5cm 1cm;font-size:0pt;color:#FFFFFF;'
            'text-decoration:none;text-align:left;background:none;'
            'display:none;">fc600074b7dc660face5e485</div>' % POLISH_TEXT)
        xhtml = self.run_qfix(None)[1]
        self.assertNotIn('lang=', xhtml)
        self.assertNotIn('fc600074b7dc660face5e485', xhtml)
        self.assertIn('ko%slo%sro%swa' % ((HYPHEN_MARK,) * 3), xhtml)


if __name__ == '__main__':
    unittest.main()
