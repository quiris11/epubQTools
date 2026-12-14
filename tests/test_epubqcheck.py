# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#
import io
import os
import shutil
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout

from lib.epubqcheck import qcheck

POLISH_TEXT = ('Zażółć gęślą jaźń, a potem źdźbło trawy ugięło się pod '
               'ciężarem rosy. ' * 20)
ENGLISH_TEXT = ('The quick brown fox jumps over the lazy dog and then '
                'runs away into the forest. ' * 20)

OPF = '''<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0"
         unique-identifier="id">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>Book</dc:title><dc:creator>Author</dc:creator>
    <dc:identifier id="id">x</dc:identifier>%(lang)s
  </metadata>
  <manifest>%(items)s</manifest>
  <spine toc="ncx">%(spine)s</spine>
  <guide/>
</package>'''

XHTML = '''<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>t</title></head>
<body>%s</body></html>'''


def ncx(navpoints):
    """NCX with nested navPoints: [(src, [children]), ...]."""
    def points(items):
        return ''.join(
            '<navPoint id="n%s"><navLabel><text>%s</text></navLabel>'
            '<content src="%s"/>%s</navPoint>' % (src.replace('#', '_'),
                                                  src, src, points(children))
            for src, children in items)
    return ('<?xml version="1.0" encoding="utf-8"?><ncx xmlns="http://www.'
            'daisy.org/z3986/2005/ncx/" version="2005-1"><head><meta '
            'name="dtb:uid" content="x"/></head><docTitle><text>Book</text>'
            '</docTitle><navMap>%s</navMap></ncx>' % points(navpoints))


def opf(items, spine, lang='<dc:language>en</dc:language>'):
    return OPF % {
        'lang': lang,
        'items': ''.join(
            '<item id="%s" href="%s" media-type="%s"/>' % i for i in items),
        'spine': ''.join('<itemref idref="%s"/>' % i for i in spine)}


class QcheckTestCase(unittest.TestCase):
    """A small book b.epub checked by qcheck."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def check(self, lang, text, titles=None, navpoints=None):
        with zipfile.ZipFile(os.path.join(self.dir, 'b.epub'), 'w') as z:
            z.writestr('mimetype', 'application/epub+zip')
            z.writestr('META-INF/container.xml', (
                '<?xml version="1.0"?><container version="1.0" xmlns="urn:'
                'oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                '<rootfile full-path="OEBPS/content.opf" media-type='
                '"application/oebps-package+xml"/></rootfiles></container>'))
            items = [('c1', '../text/c1.xhtml', 'application/xhtml+xml')]
            if navpoints is not None:
                items.append(('ncx', 'toc.ncx', 'application/x-dtbncx+xml'))
                z.writestr('OEBPS/toc.ncx', ncx(navpoints))
            content = opf(items, ['c1'], lang)
            if titles is not None:
                content = content.replace('<dc:title>Book</dc:title>',
                                          titles)
            z.writestr('OEBPS/content.opf', content)
            z.writestr('text/c1.xhtml', XHTML % ('<p>%s</p>' % text))
        out = io.StringIO()
        with redirect_stdout(out):
            qcheck(self.dir, 'b.epub', True, False, False)
        return [x for x in out.getvalue().splitlines()
                if 'language' in x or 'dc:title' in x or 'navPoints' in x]


class QcheckLanguageTest(QcheckTestCase):

    def test_other_language_is_not_a_problem(self):
        for lang in ('en', 'de-DE', 'tr'):
            self.assertEqual(self.check(
                '<dc:language>%s</dc:language>' % lang, ENGLISH_TEXT), [])

    def test_polish(self):
        for lang in ('pl', 'pl-PL', 'pol'):
            self.assertEqual(self.check(
                '<dc:language>%s</dc:language>' % lang, POLISH_TEXT), [])

    def test_polish_text_with_other_language(self):
        self.assertEqual(
            self.check('<dc:language>en</dc:language>', POLISH_TEXT),
            ['b.epub: dc:language is "en", but the text looks Polish'])

    def test_no_language(self):
        for lang in ('', '<dc:language>und</dc:language>',
                     '<dc:language> </dc:language>'):
            self.assertEqual(self.check(lang, ENGLISH_TEXT),
                             ['b.epub: No dc:language defined'])


class QcheckTitlesTest(QcheckTestCase):

    def titles(self, titles):
        return self.check('<dc:language>en</dc:language>', ENGLISH_TEXT,
                          titles)

    def test_main_title_first(self):
        # EPUB 3 subtitle (e.g. books of d2d.pl)
        self.assertEqual(self.titles(
            '<dc:title id="t">Wyznawcy władzy</dc:title>'
            '<meta refines="#t" property="title-type">main</meta>'
            '<dc:title id="s">Religijny fundamentalizm</dc:title>'
            '<meta refines="#s" property="title-type">subtitle</meta>'), [])

    def test_subtitle_first(self):
        self.assertEqual(self.titles(
            '<dc:title id="s">Religijny fundamentalizm</dc:title>'
            '<meta refines="#s" property="title-type">subtitle</meta>'
            '<dc:title id="t">Wyznawcy władzy</dc:title>'
            '<meta refines="#t" property="title-type">main</meta>'),
            ['b.epub: Warning! Multiple dc:title (book title) elements '
             'defined in OPF file and the first one is not the main title '
             '(title-type "main")...'])

    def test_titles_not_marked(self):
        self.assertEqual(self.titles(
            '<dc:title>Wyznawcy władzy</dc:title>'
            '<dc:title>Religijny fundamentalizm</dc:title>'),
            ['b.epub: Warning! Multiple dc:title (book title) elements '
             'defined in OPF file and none is marked as the main title '
             '(title-type "main")...'])

    def test_one_title(self):
        self.assertEqual(self.titles('<dc:title>Book</dc:title>'), [])



class QcheckNcxDuplicatesTest(QcheckTestCase):

    def navpoints(self, navpoints):
        return self.check('<dc:language>en</dc:language>', ENGLISH_TEXT,
                          navpoints=navpoints)

    def test_part_links_to_its_first_chapter(self):
        # a part without its own page (e.g. 13 pięter of Filip Springer)
        self.assertEqual(self.navpoints([
            ('../text/c1.xhtml', [('../text/c1.xhtml', []),
                                  ('../text/c1.xhtml#ch2', [])]),
            ('../text/c2.xhtml', [])]), [])

    def test_part_chapter_and_section(self):
        self.assertEqual(self.navpoints([
            ('../text/c1.xhtml', [('../text/c1.xhtml', [
                ('../text/c1.xhtml', [])])])]), [])

    def test_same_src_side_by_side(self):
        self.assertEqual(
            self.navpoints([('../text/c1.xhtml', []),
                            ('../text/c1.xhtml', [])]),
            ["b.epub: Duplicated content attributes of navPoints: "
             "['../text/c1.xhtml'] found in NCX file"])

    def test_second_chapter_with_src_of_part(self):
        self.assertEqual(
            self.navpoints([('../text/c1.xhtml', [
                ('../text/c1.xhtml#ch1', []), ('../text/c1.xhtml', [])])]),
            ["b.epub: Duplicated content attributes of navPoints: "
             "['../text/c1.xhtml'] found in NCX file"])


class QcheckNotWellFormedTest(QcheckTestCase):
    # the recover parser got bytes in io.StringIO: TypeError, qcheck
    # crashed (Instapaper: <mbp:meta> in the NCX without xmlns:mbp)

    def not_well_formed(self, opf_text, ncx_text):
        with zipfile.ZipFile(os.path.join(self.dir, 'b.epub'), 'w') as z:
            z.writestr('mimetype', 'application/epub+zip')
            z.writestr('META-INF/container.xml', (
                '<?xml version="1.0"?><container version="1.0" xmlns="urn:'
                'oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                '<rootfile full-path="OEBPS/content.opf" media-type='
                '"application/oebps-package+xml"/></rootfiles></container>'))
            z.writestr('OEBPS/content.opf', opf_text)
            z.writestr('OEBPS/toc.ncx', ncx_text)
            z.writestr('OEBPS/c1.xhtml', XHTML % ('<p>%s</p>' % ENGLISH_TEXT))
        out = io.StringIO()
        with redirect_stdout(out):
            qcheck(self.dir, 'b.epub', True, False, False)
        return [x.split(': "')[0] for x in out.getvalue().splitlines()
                if 'not well formed' in x]

    def test_ncx(self):
        good_opf = opf([('c1', 'c1.xhtml', 'application/xhtml+xml'),
                        ('ncx', 'toc.ncx', 'application/x-dtbncx+xml')],
                       ['c1'])
        bad_ncx = ncx([('c1.xhtml', [])]).replace(
            '<content src="c1.xhtml"/>', '<content src="c1.xhtml"/>'
            '<mbp:meta name="author">press.pl</mbp:meta>')
        self.assertEqual(self.not_well_formed(good_opf, bad_ncx), [
            'b.epub: CRITICAL! XML file "toc.ncx" is not well formed'])

    def test_opf(self):
        bad_opf = opf([('c1', 'c1.xhtml', 'application/xhtml+xml'),
                       ('ncx', 'toc.ncx', 'application/x-dtbncx+xml')],
                      ['c1']).replace('</metadata>', '<mbp:x/></metadata>')
        self.assertEqual(self.not_well_formed(
            bad_opf, ncx([('c1.xhtml', [])])), [
            'b.epub: CRITICAL! XML file "content.opf" is not well formed'])


if __name__ == '__main__':
    unittest.main()
