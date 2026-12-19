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
from contextlib import redirect_stdout

from lxml import etree

from lib.beautify_book import fix_body_id_links, rename_file
from lib.epubqfix import (OPFNS, XHTMLNS, find_xhtml_files, fix_html_toc,
                          fix_nav_in_cover_file, fix_toc_landmark,
                          toc_title)
from tests.test_epubqcheck import XHTML, opf

NCX = '''<?xml version="1.0" encoding="utf-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
<head/><docTitle><text>Book</text></docTitle><navMap>%s</navMap></ncx>'''

NAV_POINT = ('<navPoint id="n%d" playOrder="%d"><navLabel><text>Chapter %d'
             '</text></navLabel><content src="%s"/></navPoint>')


class FixHtmlTocTest(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write(self, path, text):
        path = os.path.join(self.dir, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)

    def book(self, pages, spine, ncx_href='toc.ncx', opf_dir='',
             chapters=('c1.xhtml', 'c2.xhtml', 'c3.xhtml', 'c4.xhtml'),
             guide_toc=None, book_lang='', guide_cover=None):
        """Write the files (paths relative to the OPF folder) and return
        the OPF tree with the TOC fixed (guide_toc: the href of the TOC
        in the guide of the book before the fix)."""
        hrefs = list(chapters) + list(pages)
        items = [('i%d' % n, h, 'application/xhtml+xml')
                 for n, h in enumerate(hrefs)]
        items += [('ncx', ncx_href, 'application/x-dtbncx+xml'),
                  ('css', '../styles/s.css' if opf_dir else 'styles/s.css',
                   'text/css')]
        ids = dict((h, 'i%d' % n) for n, h in enumerate(hrefs))
        tree = etree.fromstring(opf(items, [ids[h] for h in spine]).encode())
        guide = tree.xpath('//opf:guide', namespaces=OPFNS)[0]
        if guide_toc is not None:
            etree.SubElement(guide, '{%s}reference' % OPFNS['opf'],
                             type='toc', title='Spis treści', href=guide_toc)
        if guide_cover is not None:
            etree.SubElement(guide, '{%s}reference' % OPFNS['opf'],
                             type='cover', title='Cover', href=guide_cover)
        root = os.path.join(self.dir, opf_dir)
        os.makedirs(root, exist_ok=True)
        ncx_dir = os.path.dirname(os.path.normpath(
            os.path.join(root, ncx_href)))
        self.write(
            os.path.join(ncx_dir, os.path.basename(ncx_href)),
            NCX % ''.join(
                NAV_POINT % (n, n, n, os.path.relpath(
                    os.path.join(root, c), ncx_dir).replace(os.sep, '/'))
                for n, c in enumerate(chapters, 1)))
        for c in chapters:
            self.write(os.path.join(root, c), XHTML % '<p>text</p>')
        for path, body in pages.items():
            self.write(os.path.join(root, path), XHTML % body)
        files, paths = find_xhtml_files(root, tree)
        with redirect_stdout(io.StringIO()):
            return fix_html_toc(tree, root, files, paths, book_lang), root

    @staticmethod
    def toc_ref(tree):
        return tree.xpath('//opf:reference[@type="toc"]/@href',
                          namespaces=OPFNS)

    def links(self, *chapters):
        return ''.join('<p><a href="%s">%s</a></p>' % (c, c)
                       for c in chapters)

    def test_toc_found_by_links(self):
        pages = {'toc.xhtml': '<h1>Table of Contents</h1>' + self.links(
            'c1.xhtml', 'c2.xhtml#a', 'c3.xhtml', 'c4.xhtml')}
        tree, root = self.book(pages, ['toc.xhtml', 'c1.xhtml', 'c2.xhtml',
                                       'c3.xhtml', 'c4.xhtml'])
        self.assertEqual(self.toc_ref(tree), ['toc.xhtml'])
        self.assertFalse(os.path.exists(
            os.path.join(root, 'epubQTools-toc.xhtml')))

    def test_spis_tresci_still_found(self):
        pages = {'spis.xhtml': '<h1>Spis treści</h1>'}
        tree, root = self.book(pages, ['spis.xhtml', 'c1.xhtml'])
        self.assertEqual(self.toc_ref(tree), ['spis.xhtml'])

    def test_page_outside_spine_is_not_toc(self):
        # e.g. a hidden EPUB 3 nav document
        pages = {'nav.xhtml': self.links(
            'c1.xhtml', 'c2.xhtml', 'c3.xhtml', 'c4.xhtml')}
        tree, root = self.book(pages, ['c1.xhtml', 'c2.xhtml', 'c3.xhtml',
                                       'c4.xhtml'])
        self.assertEqual(self.toc_ref(tree), ['epubQTools-toc.xhtml'])

    def test_hidden_nav_in_guide_is_replaced(self):
        # an EPUB 3 nav document outside the spine given as the TOC in the
        # guide is never seen by the reader turning the pages
        pages = {'nav.xhtml': '<h1>Spis treści</h1>' + self.links(
            'c1.xhtml', 'c2.xhtml', 'c3.xhtml', 'c4.xhtml')}
        tree, root = self.book(pages, ['c1.xhtml', 'c2.xhtml', 'c3.xhtml',
                                       'c4.xhtml'], guide_toc='nav.xhtml')
        self.assertEqual(self.toc_ref(tree), ['epubQTools-toc.xhtml'])
        self.assertTrue(os.path.exists(
            os.path.join(root, 'epubQTools-toc.xhtml')))
        self.assertIn('epubQTools-toc', tree.xpath(
            '//opf:spine/opf:itemref/@idref', namespaces=OPFNS))

    def test_guide_toc_to_missing_file_is_replaced(self):
        tree, root = self.book({}, ['c1.xhtml', 'c2.xhtml', 'c3.xhtml',
                                    'c4.xhtml'], guide_toc='gone.xhtml#t')
        self.assertEqual(self.toc_ref(tree), ['epubQTools-toc.xhtml'])

    def test_guide_toc_page_of_book_is_kept(self):
        pages = {'text/spis.xhtml': '<h1>Contents</h1>'}
        tree, root = self.book(pages, ['text/spis.xhtml', 'c1.xhtml'],
                               guide_toc='text/./spis.xhtml#top')
        self.assertEqual(self.toc_ref(tree), ['text/./spis.xhtml#top'])
        self.assertFalse(os.path.exists(
            os.path.join(root, 'epubQTools-toc.xhtml')))

    def test_spis_tresci_in_hidden_nav_only(self):
        pages = {'nav.xhtml': '<h1>Spis treści</h1>'}
        tree, root = self.book(pages, ['c1.xhtml', 'c2.xhtml', 'c3.xhtml',
                                       'c4.xhtml'])
        self.assertEqual(self.toc_ref(tree), ['epubQTools-toc.xhtml'])

    def test_cover_with_hidden_nav_is_not_toc(self):
        # Albatros: the hidden EPUB 3 nav is in the HTML cover
        body = ('<img src="c.jpg"/><nav style="display:none">%s</nav>'
                % self.links('c1.xhtml', 'c2.xhtml', 'c3.xhtml', 'c4.xhtml'))
        tree, root = self.book({'cover.xhtml': body},
                               ['cover.xhtml', 'c1.xhtml', 'c2.xhtml',
                                'c3.xhtml', 'c4.xhtml'],
                               guide_cover='cover.xhtml')
        self.assertEqual(self.toc_ref(tree), ['epubQTools-toc.xhtml'])

    def test_cover_with_spis_tresci_is_not_toc(self):
        tree, root = self.book(
            {'cover.xhtml': '<nav><h1>Spis treści</h1></nav>'},
            ['cover.xhtml', 'c1.xhtml'], guide_cover='cover.xhtml#c')
        self.assertEqual(self.toc_ref(tree), ['epubQTools-toc.xhtml'])

    def test_cover_as_toc_in_guide_is_replaced(self):
        # the guide names the HTML cover (with the hidden nav) as the TOC
        body = ('<img src="c.jpg"/><nav style="display:none">%s</nav>'
                % self.links('c1.xhtml', 'c2.xhtml', 'c3.xhtml', 'c4.xhtml'))
        tree, root = self.book({'cover.xhtml': body},
                               ['cover.xhtml', 'c1.xhtml', 'c2.xhtml',
                                'c3.xhtml', 'c4.xhtml'],
                               guide_toc='cover.xhtml#toc',
                               guide_cover='cover.xhtml')
        self.assertEqual(self.toc_ref(tree), ['epubQTools-toc.xhtml'])

    def test_notes_page_is_not_toc(self):
        # a page of notes links back to the chapters many times
        pages = {'notes.xhtml': self.links(*[
            'c%d.xhtml#r%d' % (n % 4 + 1, n) for n in range(40)])}
        tree, root = self.book(pages, ['c1.xhtml', 'c2.xhtml', 'c3.xhtml',
                                       'c4.xhtml', 'notes.xhtml'])
        self.assertEqual(self.toc_ref(tree), ['epubQTools-toc.xhtml'])

    def test_few_chapters_only(self):
        pages = {'p.xhtml': self.links('c1.xhtml', 'c2.xhtml')}
        tree, root = self.book(pages, ['p.xhtml', 'c1.xhtml', 'c2.xhtml'],
                               chapters=('c1.xhtml', 'c2.xhtml'))
        self.assertEqual(self.toc_ref(tree), ['epubQTools-toc.xhtml'])

    def test_new_toc_next_to_texts_in_other_folder(self):
        # OEBPS/content.opf, toc.ncx and text/ in the root folder (as in
        # the calibre Quick Start Guides in German, French and Italian)
        chapters = ('../text/c1.xhtml', '../text/c2.xhtml')
        tree, root = self.book({}, chapters, ncx_href='../toc.ncx',
                               opf_dir='OEBPS', chapters=chapters)
        self.assertEqual(self.toc_ref(tree), ['../text/epubQTools-toc.xhtml'])
        self.assertIn('../text/epubQTools-toc.xhtml', tree.xpath(
            '//opf:item/@href', namespaces=OPFNS))
        toc = etree.parse(os.path.join(self.dir, 'text',
                                       'epubQTools-toc.xhtml'))
        self.assertEqual(
            toc.xpath('//xhtml:a/@href', namespaces=XHTMLNS),
            ['c1.xhtml', 'c2.xhtml'])
        self.assertEqual(
            toc.xpath('//xhtml:link/@href', namespaces=XHTMLNS),
            ['../styles/s.css'])

    def test_new_toc_with_texts_in_several_folders(self):
        chapters = ('../a/c1.xhtml', '../b/c2.xhtml')
        tree, root = self.book({}, chapters, ncx_href='../toc.ncx',
                               opf_dir='OEBPS', chapters=chapters)
        self.assertEqual(self.toc_ref(tree), ['epubQTools-toc.xhtml'])
        toc = etree.parse(os.path.join(root, 'epubQTools-toc.xhtml'))
        self.assertEqual(
            toc.xpath('//xhtml:a/@href', namespaces=XHTMLNS),
            ['../a/c1.xhtml', '../b/c2.xhtml'])

    def test_new_toc_texts_next_to_opf(self):
        tree, root = self.book({}, ['c1.xhtml', 'c2.xhtml'],
                               chapters=('c1.xhtml', 'c2.xhtml'))
        self.assertEqual(self.toc_ref(tree), ['epubQTools-toc.xhtml'])
        toc = etree.parse(os.path.join(root, 'epubQTools-toc.xhtml'))
        self.assertEqual(
            toc.xpath('//xhtml:link/@href', namespaces=XHTMLNS),
            ['./styles/s.css'])

    def heading(self, book_lang):
        self.book({}, ['c1.xhtml', 'c2.xhtml'],
                  chapters=('c1.xhtml', 'c2.xhtml'), book_lang=book_lang)
        toc = etree.parse(os.path.join(self.dir, 'epubQTools-toc.xhtml'))
        return toc.xpath('//xhtml:h1/text()', namespaces=XHTMLNS)

    def test_new_toc_heading_in_book_language(self):
        self.assertEqual(self.heading('pl'), ['Spis treści'])
        self.assertEqual(self.heading('de-DE'), ['Inhalt'])
        self.assertEqual(self.heading('fre'), ['Table des matières'])
        self.assertEqual(self.heading('ru'), ['Содержание'])

    def test_new_toc_heading_unknown_language(self):
        self.assertEqual(self.heading('ja'), ['Contents'])

    def test_new_toc_heading_without_language(self):
        # a book without a language gets "pl" earlier when its text is
        # Polish; one still without it is not Polish
        self.assertEqual(self.heading(''), ['Contents'])
        self.assertEqual(self.heading('und'), ['Contents'])

    def title(self, doc_title, book_lang='pl'):
        global NCX
        old = NCX
        NCX = NCX.replace('<text>Book</text>', '<text>%s</text>' % doc_title)
        try:
            self.heading(book_lang)
        finally:
            NCX = old
        toc = etree.parse(os.path.join(self.dir, 'epubQTools-toc.xhtml'))
        return toc.xpath('//xhtml:title/text()', namespaces=XHTMLNS)

    def test_new_toc_title_from_ncx(self):
        self.assertEqual(self.title('Book'), ['Book'])

    def test_new_toc_empty_title_filled(self):
        # Follett "Krąg czasu": empty NCX docTitle, empty <title>
        self.assertEqual(self.title(''), ['Spis treści'])
        self.assertEqual(self.title(' ', 'de'), ['Inhalt'])


class TocLandmarkTest(unittest.TestCase):
    """Send to Kindle takes the "Go to - Table of Contents" of an EPUB 3
    book from the "toc" landmark of the navigation document."""

    NAV = ('<?xml version="1.0" encoding="utf-8"?>'
           '<html xmlns="http://www.w3.org/1999/xhtml" '
           'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>t</title>'
           '</head><body><nav epub:type="toc"><ol><li>'
           '<a href="text/c1.xhtml">C1</a></li></ol></nav>%s</body></html>')

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def landmarks(self, nav_extra, guide_toc='text/toc.xhtml',
                  nav=True, lang='pl'):
        """Write a book (nav.xhtml next to the OPF, the pages in text/),
        fix the landmark and return the hrefs and texts of the "toc"
        landmarks."""
        items = [('c1', 'text/c1.xhtml', 'application/xhtml+xml'),
                 ('toc', 'text/toc.xhtml', 'application/xhtml+xml'),
                 ('nav', 'nav.xhtml', 'application/xhtml+xml')]
        tree = etree.fromstring(opf(
            items, ['c1', 'toc'],
            '<dc:language>%s</dc:language>' % lang).encode())
        if nav:
            tree.xpath('//opf:item[@id="nav"]', namespaces=OPFNS)[0].set(
                'properties', 'nav')
        guide = tree.xpath('//opf:guide', namespaces=OPFNS)[0]
        etree.SubElement(guide, '{%s}reference' % OPFNS['opf'],
                         type='toc', title='TOC', href=guide_toc)
        os.makedirs(os.path.join(self.dir, 'text'))
        for href in ('text/c1.xhtml', 'text/toc.xhtml'):
            with open(os.path.join(self.dir, href), 'w',
                      encoding='utf-8') as f:
                f.write(XHTML % '<p>text</p>')
        path = os.path.join(self.dir, 'nav.xhtml')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(self.NAV % nav_extra)
        with redirect_stdout(io.StringIO()):
            fix_toc_landmark(tree, self.dir, lang)
        navtree = etree.parse(path)
        ns = dict(XHTMLNS, epub='http://www.idpf.org/2007/ops')
        self.assertEqual(len(navtree.xpath(
            '//xhtml:nav[@epub:type="landmarks"]', namespaces=ns)),
            1 if nav else 0)
        return [(a.get('href'), a.text) for a in navtree.xpath(
            '//xhtml:nav[@epub:type="landmarks"]//xhtml:a[@epub:type="toc"]',
            namespaces=ns)]

    def test_added_to_landmarks_without_toc(self):
        # as in the books made for this library: cover, title page, body
        self.assertEqual(self.landmarks(
            '<nav epub:type="landmarks" hidden="hidden"><ol><li>'
            '<a epub:type="cover" href="text/c1.xhtml">Cover</a></li></ol>'
            '</nav>'), [('text/toc.xhtml', 'Spis treści')])

    def test_new_landmarks(self):
        self.assertEqual(self.landmarks('', lang='en'),
                         [('text/toc.xhtml', 'Contents')])

    def test_new_landmarks_in_book_language(self):
        self.assertEqual(self.landmarks('', lang='cs'),
                         [('text/toc.xhtml', 'Obsah')])

    def test_landmark_to_hidden_nav_is_replaced(self):
        self.assertEqual(self.landmarks(
            '<nav epub:type="landmarks"><ol><li><a epub:type="toc" '
            'href="nav.xhtml#toc">Spis</a></li></ol></nav>'),
            [('text/toc.xhtml', 'Spis')])

    def test_landmark_to_page_of_book_is_kept(self):
        self.assertEqual(self.landmarks(
            '<nav epub:type="landmarks"><ol><li><a epub:type="toc" '
            'href="text/c1.xhtml#spis">Spis</a></li></ol></nav>'),
            [('text/c1.xhtml#spis', 'Spis')])

    def test_guide_toc_with_fragment(self):
        self.assertEqual(self.landmarks('', guide_toc='text/toc.xhtml#t'),
                         [('text/toc.xhtml#t', 'Spis treści')])

    def test_epub2_book_without_nav(self):
        self.assertEqual(self.landmarks('', nav=False), [])


class FixNavInCoverFileTest(unittest.TestCase):

    BODY = ('<img src="c.jpg"/><nav epub:type="toc" id="toc"><ol><li>'
            '<a href="c1.xhtml">C1</a></li></ol></nav>'
            '<nav epub:type="landmarks"><ol><li>'
            '<a epub:type="toc" href="toc.xhtml">Spis</a></li></ol></nav>')

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def fix(self, toc_href):
        items = [('cover', 'cover.xhtml', 'application/xhtml+xml'),
                 ('c1', 'c1.xhtml', 'application/xhtml+xml'),
                 ('toc', 'toc.xhtml', 'application/xhtml+xml')]
        tree = etree.fromstring(
            opf(items, ['cover', 'c1', 'toc']).replace(
                'version="2.0"', 'version="3.0"').encode())
        tree.xpath('//opf:item[@id="cover"]', namespaces=OPFNS)[0].set(
            'properties', 'nav')
        guide = tree.xpath('//opf:guide', namespaces=OPFNS)[0]
        for kind, href in (('cover', 'cover.xhtml'), ('toc', toc_href)):
            etree.SubElement(guide, '{%s}reference' % OPFNS['opf'],
                             type=kind, title=kind, href=href)
        pages = {'cover.xhtml': self.BODY, 'c1.xhtml': '<p>text</p>',
                 'toc.xhtml': '<h1>Spis</h1>'}
        for href, body in pages.items():
            with open(os.path.join(self.dir, href), 'w',
                      encoding='utf-8') as f:
                f.write((XHTML % body).replace(
                    '<html ', '<html xmlns:epub='
                    '"http://www.idpf.org/2007/ops" '))
        with redirect_stdout(io.StringIO()):
            fix_nav_in_cover_file(tree, self.dir)
        navs = {}
        for href in ('cover.xhtml', 'toc.xhtml'):
            navs[href] = [n.get('{http://www.idpf.org/2007/ops}type')
                          for n in etree.parse(os.path.join(
                              self.dir, href)).xpath(
                              '//xhtml:nav', namespaces=XHTMLNS)]
        nav_items = tree.xpath('//opf:item[@properties="nav"]/@href',
                               namespaces=OPFNS)
        return navs, nav_items

    def test_all_navs_moved_to_toc(self):
        # the landmarks added by qfix to the nav in the cover go along
        navs, nav_items = self.fix('toc.xhtml')
        self.assertEqual(navs, {'cover.xhtml': [],
                                'toc.xhtml': ['toc', 'landmarks']})
        self.assertEqual(nav_items, ['toc.xhtml'])

    def test_toc_in_cover_file_is_left(self):
        # moving the nav to the file it is in doubled it
        navs, nav_items = self.fix('cover.xhtml#toc')
        self.assertEqual(navs['cover.xhtml'], ['toc', 'landmarks'])
        self.assertEqual(nav_items, ['cover.xhtml'])


class RenameFileNcxTest(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def rename(self, ncx_href, srcs, old, new):
        opftree = etree.fromstring(opf(
            [('t', old, 'application/xhtml+xml'),
             ('ncx', ncx_href, 'application/x-dtbncx+xml')], ['t']).encode())
        root = os.path.join(self.dir, 'OEBPS')
        os.makedirs(root)
        os.makedirs(os.path.dirname(os.path.normpath(
            os.path.join(root, old))), exist_ok=True)
        with open(os.path.join(root, old), 'w', encoding='utf-8') as f:
            f.write(XHTML % '<p>title</p>')
        ncxtree = etree.fromstring((NCX % ''.join(
            NAV_POINT % (n, n, n, src)
            for n, src in enumerate(srcs, 1))).encode()).getroottree()
        with redirect_stdout(io.StringIO()):
            rename_file(opftree, ncxtree, root, old, new)
        self.assertTrue(os.path.isfile(os.path.join(root, new)))
        return ncxtree.xpath('//ncx:content/@src', namespaces={
            'ncx': 'http://www.daisy.org/z3986/2005/ncx/'})

    def test_ncx_in_other_folder(self):
        # OEBPS/content.opf, toc.ncx and text/ in the root folder
        self.assertEqual(
            self.rename('../toc.ncx',
                        ['text/titlepage.xhtml', 'text/titlepage.xhtml#a',
                         'text/other.xhtml'],
                        '../text/titlepage.xhtml', '../text/cover.html'),
            ['text/cover.html', 'text/cover.html#a', 'text/other.xhtml'])

    def test_ncx_next_to_opf(self):
        self.assertEqual(
            self.rename('toc.ncx', ['text/titlepage.xhtml', 'other.xhtml'],
                        'text/titlepage.xhtml', 'text/cover.html'),
            ['text/cover.html', 'other.xhtml'])


class FixBodyIdLinksTest(unittest.TestCase):

    def test_file_name_with_a_space(self):
        # the OPF and the NCX name the file "CZ 1.xhtml" as CZ%201.xhtml
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'Text'))
            with open(os.path.join(d, 'Text', 'CZ 1.xhtml'), 'w',
                      encoding='utf-8') as f:
                f.write(XHTML.replace('<body>', '<body id="b1">')
                        % '<p>a</p>')
            opftree = etree.fromstring(opf(
                [('c1', 'Text/CZ%201.xhtml', 'application/xhtml+xml')],
                ['c1']).encode('utf-8')).getroottree()
            ncxtree = etree.fromstring((NCX % (NAV_POINT % (
                1, 1, 1, 'Text/CZ%201.xhtml#b1'))).encode('utf-8')
            ).getroottree()
            with redirect_stdout(io.StringIO()):
                fix_body_id_links(opftree, d, ncxtree)
        src = ncxtree.xpath('//ncx:content/@src', namespaces={
            'ncx': 'http://www.daisy.org/z3986/2005/ncx/'})
        self.assertEqual(src, ['Text/CZ%201.xhtml'])


if __name__ == '__main__':
    unittest.main()
