# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#
"""Parts of the calibre plugin which work without calibre: settings,
work with the library (on a fake library) and the built zip."""
import ast
import collections
import hashlib
import importlib.util
import inspect
import io
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
import zipfile

import build_calibre_plugin
from contextlib import redirect_stdout

from lib import epubqfix

PLUGIN = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), 'calibre_plugin')


def load(name):
    """A module of calibre_plugin/ without its package (its __init__.py
    needs calibre)."""
    spec = importlib.util.spec_from_file_location(
        'eqt_plugin_' + name, os.path.join(PLUGIN, name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


options = load('options')
library = load('library')
translations = load('translations')
update = load('update')
kfx = load('kfx')
worker = load('worker')
ORIG = library.ORIGINAL_FILE
BEFORE = library.BEFORE_FIX_FILE
PRINT = library.FINGERPRINT_FILE


class FakeDB(object):
    """The calls of db.new_api used by the plugin, with the behaviour of
    calibre 9.19. Data files are kept under their relpath next to the
    formats."""

    def __init__(self, books):
        self.books = books          # id -> {'title': str, fmt: bytes}

    def has_id(self, book_id):
        return book_id in self.books

    def has_format(self, book_id, fmt):
        return fmt in self.books.get(book_id, {}) and '/' not in fmt

    def field_for(self, field, book_id):
        # None for an empty field (e.g. a book without a description)
        return self.books[book_id].get(field)

    def copy_format_to(self, book_id, fmt, dest):
        with open(dest, 'wb') as f:
            f.write(self.books[book_id][fmt])

    def add_format(self, book_id, fmt, path, run_hooks=True):
        with open(path, 'rb') as f:
            self.books[book_id][fmt] = f.read()
        return True

    def remove_formats(self, formats_map):
        for book_id, fmts in formats_map.items():
            for fmt in fmts:
                self.books[book_id].pop(fmt, None)

    def restore_original_format(self, book_id, original_fmt):
        book = self.books[book_id]
        book[original_fmt[len('ORIGINAL_'):]] = book.pop(original_fmt)
        return True

    def list_extra_files(self, book_id):
        return tuple(collections.namedtuple('ExtraFile', 'relpath')(k)
                     for k in self.books[book_id] if '/' in k)

    def add_extra_files(self, book_id, files):
        for relpath, path in files.items():
            with open(path, 'rb') as f:
                self.books[book_id][relpath] = f.read()
        return dict.fromkeys(files, True)

    def copy_extra_file_to(self, book_id, relpath, dest):
        self.copy_format_to(book_id, relpath, dest)

    def remove_extra_files(self, book_id, relpaths):
        for relpath in relpaths:
            del self.books[book_id][relpath]
        return dict.fromkeys(relpaths)

    def embed_metadata(self, book_ids, only_fmts=None, report_error=None):
        # the KFX metadata writer of KFX Output: the title of the library
        for book_id in book_ids:
            for fmt in self.books[book_id]:
                if only_fmts is None or fmt.lower() in {
                        f.lower() for f in only_fmts}:
                    if b'BROKEN' in self.books[book_id][fmt]:
                        report_error(None, fmt, 'cannot write ' + fmt)
                        continue
                    self.books[book_id][fmt] += (
                        b' + ' + self.books[book_id]['title'].encode())


class OldFakeDB(FakeDB):
    """calibre < 8: no remove_extra_files."""

    @property
    def remove_extra_files(self):
        raise AttributeError('remove_extra_files')


class TestOptions(unittest.TestCase):

    def test_defaults_are_like_c_e(self):
        o = options.qfix_options({})
        self.assertEqual(o['_resetmargins'], False)     # -c
        self.assertEqual(o['arg_justify'], True)        # --skip-justify too
        self.assertEqual(o['arg_left'], False)
        self.assertEqual(o['skip_hyph'], False)
        self.assertEqual(o['skip_pages'], False)
        self.assertIsNone(o['pages'])
        self.assertEqual(options.DEFAULTS['description_pages'], False)
        self.assertEqual(options.DEFAULTS['make_kfx'], False)
        self.assertEqual(o['del_colors'], False)
        self.assertEqual(o['del_fonts'], False)
        self.assertIsNone(o['html_margin'])
        self.assertEqual(o['fix_container_only'], False)
        self.assertEqual(o['hyphen_min'], (2, 2))       # no --hyphen-min

    def test_names_are_arguments_of_qfix(self):
        params = list(inspect.signature(epubqfix._qfix).parameters)
        self.assertEqual(sorted(options.qfix_options({})),
                         sorted(params[3:]))

    def test_settings(self):
        o = options.qfix_options({
            'hyphenate': False, 'reset_css': False,
            'align': options.ALIGN_LEFT,
            'remove_colors': True, 'remove_fonts': True,
            'book_margin': 15, 'page_list': False})
        self.assertEqual(
            (o['skip_hyph'], o['_resetmargins'], o['arg_justify'],
             o['arg_left'], o['del_colors'], o['del_fonts'],
             o['html_margin'], o['skip_pages']),
            (True, False, False, True, True, True, '15', True))
        o = options.qfix_options({'align': options.ALIGN_KEEP})
        self.assertEqual((o['arg_justify'], o['arg_left']), (False, False))
        for left, right in ((2, 3), (3, 3), (5, 2)):
            o = options.qfix_options({'hyphen_min_left': left,
                                      'hyphen_min_right': right})
            self.assertEqual(o['hyphen_min'], (left, right))

    def test_kindle_site(self):
        self.assertEqual(options.kindle_site('amazon.de'), 'amazon.de')
        for wrong in (None, '', 'amazon.pl', 'evil.example'):
            self.assertEqual(options.kindle_site(wrong), 'amazon.com')
        self.assertEqual(options.send_to_kindle_url('amazon.co.uk'),
                         'https://www.amazon.co.uk/sendtokindle')
        self.assertEqual(options.send_to_kindle_url('x'),
                         'https://www.amazon.com/sendtokindle')

    def test_is_amazon_url(self):
        for url in ('https://www.amazon.com/sendtokindle',
                    'https://www.amazon.de/ap/signin?x=1',
                    'https://amazon.co.uk/', 'https://WWW.Amazon.COM/',
                    'https://www.amazon.com./', 'https://www.amazon.com:443/'):
            self.assertTrue(options.is_amazon_url(url), url)
        for url in ('http://www.amazon.com/sendtokindle',
                    'https://www.amazon.pl/', 'https://notamazon.com/',
                    'https://amazon.com.example.org/',
                    'https://amazon.com@example.org/',
                    'https://example.org/?amazon.com', 'file:///amazon.com',
                    'about:blank', '', 'https://[x/'):
            self.assertFalse(options.is_amazon_url(url), url)

    def test_wrong_values(self):
        s = options.with_defaults({'align': 'center', 'book_margin': 'x',
                                   'unknown': 1, 'hyphen_min_left': 6,
                                   'hyphen_min_right': '3'})
        self.assertEqual(s, options.DEFAULTS)
        for wrong in (1, 6, 0, -2, '3', None, True, [3]):
            s = options.with_defaults({'hyphen_min_left': wrong,
                                       'hyphen_min_right': wrong})
            self.assertEqual((s['hyphen_min_left'], s['hyphen_min_right']),
                             (2, 2), wrong)
        # settings of an older plugin, without the shortest parts
        self.assertEqual(options.qfix_options({'hyphenate': True})
                         ['hyphen_min'], (2, 2))
        self.assertIsNone(options.with_defaults({'book_margin': -3})
                          ['book_margin'])
        self.assertEqual(options.with_defaults({'book_margin': '7'})
                         ['book_margin'], 7)


class TestLibrary(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def fixed(self, data):
        path = os.path.join(self.dir, 'fixed.epub')
        with open(path, 'wb') as f:
            f.write(data)
        return path

    def test_file_name(self):
        self.assertEqual(library.file_name('Ala: ma/kota?', 1),
                         'Ala_ ma_kota_.epub')
        self.assertEqual(library.file_name('Żółć', 1), 'Żółć.epub')
        self.assertEqual(library.file_name('...', 7), 'book 7.epub')
        self.assertEqual(len(library.file_name('a' * 300, 1)), 105)

    def run_fix(self, db, book_ids):
        """Fix the books like the plugin: the fixed book is "fix(" + the
        file it was fixed from + ")". The books it was fixed from."""
        books, skipped, plans = library.copy_books(db, book_ids, self.dir)
        sources = {}
        for book_id, path, title, pages in books:
            with open(path, 'rb') as f:
                sources[book_id] = f.read()
            fixed = path + '.fixed'
            with open(fixed, 'wb') as f:
                f.write(b'fix(' + sources[book_id] + b')')
            self.assertTrue(library.store_fixed(db, book_id, fixed,
                                                plans[book_id]))
        return sources

    def convert(self, db, book_id, change=b'conv'):
        """A conversion EPUB to EPUB in calibre: from ORIGINAL_EPUB if the
        book has it, the EPUB before it becomes ORIGINAL_EPUB."""
        book = db.books[book_id]
        source = book.get('ORIGINAL_EPUB', book['EPUB'])
        book['ORIGINAL_EPUB'] = book['EPUB']
        book['EPUB'] = change + b'(' + source + b')'

    def test_copy_books_prefers_original(self):
        db = FakeDB({1: {'title': 'A', 'EPUB': b'fixed', ORIG: b'orig'},
                     2: {'title': 'B', 'EPUB': b'b'},
                     3: {'title': 'C', 'MOBI': b'c'},
                     4: {'title': 'D', 'EPUB': b'conv',
                         'ORIGINAL_EPUB': b'orig'}})
        books, skipped, plans = library.copy_books(db, [1, 2, 3, 4],
                                                   self.dir)
        self.assertEqual([(b[0], b[2]) for b in books],
                         [(1, 'A'), (2, 'B'), (4, 'D')])
        self.assertEqual(skipped, ['C'])
        # D: converted in calibre, the original from ORIGINAL_EPUB
        for book, data in zip(books, (b'orig', b'b', b'conv')):
            with open(book[1], 'rb') as f:
                self.assertEqual(f.read(), data)
        self.assertEqual(os.path.dirname(books[1][1]),
                         os.path.join(self.dir, '2'))
        self.assertEqual(sorted(plans), [1, 2, 4])
        self.assertEqual(plans[1], {})
        self.assertEqual(sorted(plans[4]), [BEFORE, ORIG])
        self.assertFalse(os.path.exists(os.path.join(self.dir, '3')))

    def test_fixed_again_from_the_same_file(self):
        db = FakeDB({1: {'title': 'A', 'EPUB': b'orig'}})
        self.assertEqual(self.run_fix(db, [1]), {1: b'orig'})
        self.assertEqual(self.run_fix(db, [1]), {1: b'orig'})
        book = db.books[1]
        self.assertEqual(book['EPUB'], b'fix(orig)')
        self.assertEqual(book[ORIG], b'orig')
        self.assertNotIn(BEFORE, book)
        self.assertEqual(book[PRINT].decode().strip(),
                         hashlib.sha256(b'fix(orig)').hexdigest())

    def test_converted_before_the_first_fix(self):
        """Tusk: calibre converted the book (ORIGINAL_EPUB from the
        publisher), the fix keeps the conversion."""
        db = FakeDB({1: {'title': 'A', 'EPUB': b'orig'}})
        self.convert(db, 1)
        self.assertEqual(self.run_fix(db, [1]), {1: b'conv(orig)'})
        self.assertEqual(self.run_fix(db, [1]), {1: b'conv(orig)'})
        book = db.books[1]
        self.assertEqual((book['EPUB'], book[ORIG], book[BEFORE]),
                         (b'fix(conv(orig))', b'orig', b'conv(orig)'))
        self.assertNotIn('ORIGINAL_EPUB', book)

    def test_converted_after_the_fix(self):
        """fix, convert (calibre converts the fixed EPUB and keeps it as
        ORIGINAL_EPUB), fix: the converted EPUB is fixed, the original of
        the publisher stays."""
        db = FakeDB({1: {'title': 'A', 'EPUB': b'orig'}})
        self.run_fix(db, [1])
        self.convert(db, 1)
        self.assertEqual(self.run_fix(db, [1]), {1: b'conv(fix(orig))'})
        book = db.books[1]
        self.assertEqual((book['EPUB'], book[ORIG], book[BEFORE]),
                         (b'fix(conv(fix(orig)))', b'orig',
                          b'conv(fix(orig))'))
        self.assertNotIn('ORIGINAL_EPUB', book)

    def test_changed_without_original_epub(self):
        """The editor or "Embed metadata" change the EPUB without
        ORIGINAL_EPUB: the fingerprint shows it."""
        db = FakeDB({1: {'title': 'A', 'EPUB': b'orig'}})
        self.run_fix(db, [1])
        db.books[1]['EPUB'] = b'edited'
        self.assertEqual(self.run_fix(db, [1]), {1: b'edited'})
        self.assertEqual(db.books[1][BEFORE], b'edited')

    def test_fixed_by_older_plugin(self):
        """No fingerprint: fixed from the original as before, unless
        converted since (ORIGINAL_EPUB)."""
        db = FakeDB({1: {'title': 'A', 'EPUB': b'fix(orig)', ORIG: b'orig'},
                     2: {'title': 'B', 'EPUB': b'conv(fix(orig))',
                         ORIG: b'orig', 'ORIGINAL_EPUB': b'fix(orig)'}})
        self.assertEqual(self.run_fix(db, [1, 2]),
                         {1: b'orig', 2: b'conv(fix(orig))'})
        self.assertNotIn(BEFORE, db.books[1])
        self.assertEqual(db.books[2][ORIG], b'orig')

    def test_undo_and_restore(self):
        db = FakeDB({1: {'title': 'A', 'EPUB': b'orig'},
                     2: {'title': 'B', 'EPUB': b'orig'}})
        self.convert(db, 1)
        self.run_fix(db, [1, 2])
        self.assertTrue(library.has_before_fix(db, 1))
        self.assertFalse(library.has_before_fix(db, 2))
        # 1: back to the converted EPUB, the original stays
        self.assertEqual(library.undo_fix(db, 1, self.dir),
                         library.UNDONE_TO_BEFORE_FIX)
        self.assertEqual(db.books[1]['EPUB'], b'conv(orig)')
        self.assertEqual(db.books[1][ORIG], b'orig')
        self.assertNotIn(BEFORE, db.books[1])
        # 2: not converted - the original
        self.assertEqual(library.undo_fix(db, 2, self.dir),
                         library.UNDONE_TO_ORIGINAL)
        self.assertEqual(db.books[2], {'title': 'B', 'EPUB': b'orig'})
        self.assertIsNone(library.undo_fix(db, 2, self.dir))
        # fixed again from the converted EPUB
        self.assertEqual(self.run_fix(db, [1]), {1: b'conv(orig)'})
        self.assertTrue(library.restore_original(db, 1, self.dir))
        self.assertEqual(db.books[1], {'title': 'A', 'EPUB': b'orig'})

    def test_undo_old_calibre(self):
        """calibre < 8 cannot remove data files: the next fix starts from
        the restored EPUB (the fingerprint does not match)."""
        db = OldFakeDB({1: {'title': 'A', 'EPUB': b'orig'}})
        self.convert(db, 1)
        self.run_fix(db, [1])
        self.assertEqual(library.undo_fix(db, 1, self.dir),
                         library.UNDONE_TO_BEFORE_FIX)
        self.assertEqual(db.books[1]['EPUB'], b'conv(orig)')
        self.assertEqual(self.run_fix(db, [1]), {1: b'conv(orig)'})
        self.assertTrue(library.restore_original(db, 1, self.dir))
        self.assertEqual(db.books[1]['EPUB'], b'orig')
        self.assertEqual(self.run_fix(db, [1]), {1: b'orig'})

    def test_copy_books_with_pages(self):
        lc = '<p>Opis.</p><p id="strony">Książka ma 152 strony.</p>'
        db = FakeDB({1: {'title': 'A', 'EPUB': b'a', 'comments': lc},
                     2: {'title': 'B', 'EPUB': b'b'}})
        books = library.copy_books(db, [1, 2], self.dir)[0]
        self.assertEqual([b[3] for b in books], [None, None])
        books = library.copy_books(db, [1, 2], self.dir, with_pages=True)[0]
        self.assertEqual([b[3] for b in books], [152, None])

    def test_description_pages(self):
        pages = library.description_pages
        self.assertEqual(pages('<p id="strony">Książka ma 1 strona.</p>'), 1)
        self.assertEqual(pages('<p id="strony">Książka ma 304 strony.</p>'),
                         304)
        self.assertEqual(pages('<p id="numberOfPages">Liczba stron w '
                               'książce: 512</p>'), 512)
        # the sentence of the plugin is the last one
        self.assertEqual(pages('<p>Książka ma 20 stron o wojnie.</p>'
                               '<p id="strony">Książka ma 225 stron.</p>'),
                         225)
        for text in (None, '', '<p>Opis bez liczby stron.</p>',
                     '<p>Książka ma 0 stron.</p>'):
            self.assertIsNone(pages(text), text)

    def test_copy_fixed_books(self):
        """Only the EPUB of the books fixed by epubQTools, named with the
        title only."""
        db = FakeDB({1: {'title': 'Kamizelka', 'EPUB': b'fix1',
                         ORIG: b'orig'},
                     2: {'title': 'Not fixed', 'EPUB': b'b'},
                     3: {'title': 'Polished', 'EPUB': b'p',
                         'ORIGINAL_EPUB': b'o'},
                     4: {'title': 'kamizelka', 'EPUB': b'fix4',
                         ORIG: b'orig'},
                     5: {'title': 'Ala: ma/kota?', 'EPUB': b'fix5',
                         ORIG: b'orig'},
                     6: {'title': 'Only original', ORIG: b'orig'}})
        paths, skipped = library.copy_fixed_books(
            db, [1, 2, 3, 4, 5, 6, 7], self.dir)
        self.assertEqual([os.path.basename(p) for p in paths],
                         ['Kamizelka.epub', 'kamizelka (2).epub',
                          'Ala_ ma_kota_.epub'])
        self.assertEqual(skipped, ['Not fixed', 'Polished', 'Only original'])
        for path, data in zip(paths, (b'fix1', b'fix4', b'fix5')):
            with open(path, 'rb') as f:
                self.assertEqual(f.read(), data)
        self.assertEqual(sorted(os.listdir(self.dir)),
                         sorted(os.path.basename(p) for p in paths))

    def test_store_keeps_first_original(self):
        db = FakeDB({1: {'title': 'A', 'EPUB': b'orig'}})
        self.run_fix(db, [1])
        self.run_fix(db, [1])
        self.assertEqual(db.books[1][ORIG], b'orig')
        self.assertEqual(sorted(db.books[1]), sorted(['title', 'EPUB', ORIG,
                                                      PRINT]))

    def test_store_book_gone(self):
        db = FakeDB({1: {'title': 'A', 'EPUB': b'a'}})
        books, skipped, plans = library.copy_books(db, [1], self.dir)
        del db.books[1]
        self.assertFalse(library.store_fixed(db, 1, self.fixed(b'x'),
                                             plans[1]))

    def test_store_epub_removed_original_kept(self):
        db = FakeDB({1: {'title': 'A', 'ORIGINAL_EPUB': b'orig'}})
        self.assertEqual(self.run_fix(db, [1]), {1: b'orig'})
        self.assertEqual(db.books[1]['EPUB'], b'fix(orig)')
        self.assertEqual(db.books[1][ORIG], b'orig')
        self.assertNotIn('ORIGINAL_EPUB', db.books[1])

    def test_store_kfx(self):
        """The KFX replaces the older one and gets the metadata of the
        library; the EPUB is not changed."""
        db = FakeDB({1: {'title': 'A', 'EPUB': b'fix', 'KFX': b'old'}})
        self.assertEqual(library.store_kfx(db, 1, self.fixed(b'kfx')),
                         (True, []))
        self.assertEqual(db.books[1], {'title': 'A', 'EPUB': b'fix',
                                       'KFX': b'kfx + A'})

    def test_store_kfx_metadata_error(self):
        db = FakeDB({1: {'title': 'A', 'EPUB': b'fix'}})
        self.assertEqual(library.store_kfx(db, 1, self.fixed(b'BROKEN')),
                         (True, ['cannot write KFX']))
        self.assertEqual(db.books[1]['KFX'], b'BROKEN')

    def test_store_kfx_book_gone(self):
        db = FakeDB({})
        self.assertEqual(library.store_kfx(db, 1, self.fixed(b'kfx')),
                         (False, []))

    def test_restore(self):
        db = FakeDB({1: {'title': 'A', 'EPUB': b'orig'},
                     2: {'title': 'B', 'EPUB': b'b'},
                     3: {'title': 'C', 'EPUB': b'fix',
                         'ORIGINAL_EPUB': b'orig'}})
        self.run_fix(db, [1])
        self.assertEqual([library.has_original(db, i) for i in (1, 2, 3, 4)],
                         [True, False, True, False])
        self.assertTrue(library.restore_original(db, 1, self.dir))
        self.assertEqual(db.books[1], {'title': 'A', 'EPUB': b'orig'})
        self.assertFalse(library.restore_original(db, 2, self.dir))
        self.assertTrue(library.restore_original(db, 3, self.dir))
        self.assertEqual(db.books[3], {'title': 'C', 'EPUB': b'orig'})
        self.assertFalse(library.has_original(db, 1))

    def test_restore_old_calibre(self):
        """calibre < 8 cannot remove data files: the original stays."""
        db = OldFakeDB({1: {'title': 'A', 'EPUB': b'orig'}})
        self.run_fix(db, [1])
        self.assertTrue(library.restore_original(db, 1, self.dir))
        self.assertEqual(db.books[1]['EPUB'], b'orig')
        self.assertEqual(db.books[1][ORIG], b'orig')


def release(tag='v1.1', zip_name='epubQTools-calibre-1.1.zip', **extra):
    """An answer of GitHub for the latest release."""
    answer = {'tag_name': tag, 'draft': False, 'prerelease': False,
              'html_url': 'https://github.com/quiris11/epubQTools/releases/'
                          'tag/' + tag,
              'assets': [{'name': zip_name}] if zip_name else []}
    answer.update(extra)
    return answer


CONTAINER = ('<?xml version="1.0"?><container version="1.0" xmlns="urn:'
             'oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
             '<rootfile full-path="OEBPS/content.opf" media-type="application'
             '/oebps-package+xml"/></rootfiles></container>')
KFX_OPF = ('<?xml version="1.0" encoding="utf-8"?>'
           '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" '
           'unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/'
           'elements/1.1/"><dc:title>T</dc:title><dc:identifier id="id">x'
           '</dc:identifier><dc:language>%s</dc:language></metadata>'
           '<manifest><item id="a" href="Text/a%%20b.xhtml" media-type='
           '"application/xhtml+xml"/><item id="c" href="Text/c.xhtml" '
           'media-type="application/xhtml+xml"/><item id="ncx" href="toc.ncx"'
           ' media-type="application/x-dtbncx+xml"/><item id="s" href='
           '"s.css" media-type="text/css"/></manifest><spine toc="ncx">'
           '<itemref idref="a"/><itemref idref="c"/></spine></package>')
KFX_NCX = ('<?xml version="1.0" encoding="utf-8"?>'
           '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" '
           'version="2005-1"><head/><docTitle><text>T</text></docTitle>'
           '<navMap><navPoint id="n" playOrder="1"><navLabel><text>T</text>'
           '</navLabel><content src="Text/c.xhtml"/></navPoint></navMap>'
           '</ncx>')
KFX_XHTML = ('<?xml version="1.0" encoding="utf-8"?>'
             '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>T'
             '</title></head>%s</html>')
POLISH_WORDS = ' '.join(['Przyszedł niespodziewanie kolorowy wieczór'] * 8)


class FakeKfxOutput(object):
    """cli_main of KFX Output: prints and writes like the real one."""

    def __init__(self, write=True, message='Successfully converted to KFX',
                 exception=None):
        self.write, self.message, self.exception = write, message, exception
        self.argv = None

    def cli_main(self, argv):
        self.argv = argv
        print('Converting %s' % argv[1])
        if self.write:
            with open(argv[2], 'wb') as f:
                f.write(b'KFX')
        print(self.message)
        if self.exception:
            raise self.exception


class TestKfx(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='eqt-test-')
        self.addCleanup(shutil.rmtree, self.dir)

    def make_epub(self, name, lang, pages):
        path = os.path.join(self.dir, name)
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('mimetype', 'application/epub+zip')
            z.writestr('META-INF/container.xml', CONTAINER)
            z.writestr('OEBPS/content.opf', KFX_OPF % lang)
            z.writestr('OEBPS/toc.ncx', KFX_NCX)
            z.writestr('OEBPS/s.css', 'body { margin: 0 }')
            z.writestr('OEBPS/Text/a b.xhtml', KFX_XHTML % pages[0])
            z.writestr('OEBPS/Text/c.xhtml', KFX_XHTML % pages[1])
        return path

    def read(self, path):
        with zipfile.ZipFile(path) as z:
            return {i.filename: (z.read(i).decode(), i.compress_type)
                    for i in z.infolist()}, z.namelist()

    def test_kindle_has_language(self):
        for lang in ('en', 'en-US', 'EN-us', 'de', 'deu', 'spa', 'es-ES',
                     'fr', 'it', 'ja', 'la', 'he', 'und'):
            self.assertTrue(kfx.kindle_has_language(lang), lang)
        for lang in ('pl', 'pl-PL', 'pol', 'cs', 'ces', 'hu', 'ro', 'ko',
                     '', None):
            self.assertFalse(kfx.kindle_has_language(lang), lang)

    def test_text_in_english(self):
        self.assertTrue(kfx.text_in_english('pl', True))
        self.assertTrue(kfx.text_in_english('pl-PL', True))
        self.assertFalse(kfx.text_in_english('pl', False))
        self.assertFalse(kfx.text_in_english('en', True))
        self.assertFalse(kfx.text_in_english('de', True))
        # the lists of the installed KFX Output
        self.assertFalse(kfx.text_in_english('pl', True, {'pl'}, {}))

    def test_kindle_languages(self):
        # from the installed KFX Output (in calibre) or the copies
        languages, fixups = kfx.kindle_languages()
        self.assertIn('en', languages)
        self.assertNotIn('pl', languages)
        self.assertEqual(fixups.get('pol'), 'pl')

    def test_body_in_english(self):
        en = '<body xml:lang="en" lang="en">'
        for body, expected in (
                ('<body>', en),
                ('<body >', en),
                ('<body class="x" xml:lang="pl-PL" lang=\'pl\'>',
                 '<body class="x" xml:lang="en" lang="en">'),
                ('<body\n  id="a"\n lang="pl">',
                 '<body\n  id="a" xml:lang="en" lang="en">'),
                ('<body title="a > b">',
                 '<body title="a > b" xml:lang="en" lang="en">')):
            self.assertEqual(kfx.body_in_english(
                '<head/>%s<p lang="pl">a</p></body>' % body),
                '<head/>%s<p lang="pl">a</p></body>' % expected, body)
        self.assertEqual(kfx.body_in_english('<svg><g/></svg>'),
                         '<svg><g/></svg>')
        self.assertEqual(kfx.body_in_english('<bodyx><body>'),
                         '<bodyx>' + en)

    def test_copy_for_kfx(self):
        epub = self.make_epub('b.epub', 'pl', (
            '<body lang="pl"><p>a</p></body>', '<body><p>c</p></body>'))
        self.assertEqual(kfx.book_language(epub), 'pl')
        copy = os.path.join(self.dir, 'copy.epub')
        kfx.copy_for_kfx(epub, copy, True)
        before, _ = self.read(epub)
        after, names = self.read(copy)
        self.assertEqual(names[0], 'mimetype')
        self.assertEqual(after['mimetype'],
                         ('application/epub+zip', zipfile.ZIP_STORED))
        self.assertEqual(sorted(after), sorted(before))
        self.assertIn('<body xml:lang="en" lang="en"><p>a</p>',
                      after['OEBPS/Text/a b.xhtml'][0])
        self.assertIn('<body xml:lang="en" lang="en"><p>c</p>',
                      after['OEBPS/Text/c.xhtml'][0])
        for name in ('OEBPS/content.opf', 'OEBPS/toc.ncx', 'OEBPS/s.css',
                     'META-INF/container.xml'):
            self.assertEqual(after[name][0], before[name][0], name)

    def test_copy_for_kfx_not_english(self):
        epub = self.make_epub('b.epub', 'en', (
            '<body lang="en"><p>a</p></body>', '<body><p>c</p></body>'))
        copy = os.path.join(self.dir, 'copy.epub')
        kfx.copy_for_kfx(epub, copy, False)
        before, _ = self.read(epub)
        after, names = self.read(copy)
        self.assertEqual(names[0], 'mimetype')
        self.assertEqual({k: v[0] for k, v in after.items()},
                         {k: v[0] for k, v in before.items()})

    def test_polish_book_fixed_by_qfix(self):
        """The language of the book on a wrapper of the page and on every
        paragraph is removed by qfix, so the copy for KFX has only "en" of
        body; a Polish word in a German quote keeps its language."""
        epub = self.make_epub('b.epub', 'pl-PL', (
            '<body><div xml:lang="pl-PL" lang="pl-PL"><p xml:lang="pl-PL" '
            'lang="pl-PL">%s</p><blockquote xml:lang="de" lang="de"><p>Ich '
            'fahre nach <span xml:lang="pl" lang="pl">Warszawa</span></p>'
            '</blockquote></div></body>' % POLISH_WORDS,
            '<body xml:lang="pl"><p lang="pl-PL">%s</p></body>' %
            POLISH_WORDS))
        out = io.StringIO()
        with redirect_stdout(out):
            epubqfix.qfix(self.dir, 'b.epub', os.path.join(self.dir, 'MOH'),
                          True, False, None, False, True, False, False,
                          False, False, None, False)
        fixed = os.path.join(self.dir, 'MOH', 'b_moh.epub')
        self.assertTrue(os.path.isfile(fixed), out.getvalue())
        lang = kfx.book_language(fixed)
        self.assertEqual(lang.split('-')[0], 'pl')
        self.assertTrue(kfx.text_in_english(lang, True))
        copy = os.path.join(self.dir, 'copy.epub')
        kfx.copy_for_kfx(fixed, copy, True)
        after, _ = self.read(copy)
        for name in ('OEBPS/Text/a_b.xhtml', 'OEBPS/Text/c.xhtml'):
            self.assertIn('\u00ad', after[name][0])     # hyphenated
        # every page, also the table of contents added by qfix
        pages = [after[n][0] for n in after if n.endswith('.xhtml')]
        self.assertEqual(len(pages), 3)
        langs = re.findall(r'<(\w+)[^>]*?\slang="([^"]*)"', ''.join(pages))
        self.assertEqual(sorted(langs), sorted(
            [('body', 'en')] * 3 + [('blockquote', 'de'), ('span', 'pl')]))
        # the language of the book stays
        self.assertIn('<dc:language>pl</dc:language>',
                      after['OEBPS/content.opf'][0])

    def test_kfx_problem(self):
        self.assertIsNone(kfx.kfx_problem(
            'Converting x\nSuccessfully converted to KFX\n', True))
        self.assertEqual(kfx.kfx_problem('Converting x\n', False),
                         kfx.FAILED)
        self.assertEqual(kfx.kfx_problem(
            'WARNING: a\nERROR: Missing x\nSuccessfully converted to KFX\n',
            True), kfx.FAILED)
        self.assertEqual(kfx.kfx_problem('EXCEPTION: x\n', True),
                         kfx.FAILED)
        self.assertIsNone(kfx.kfx_problem('Text with ERROR: inside\n', True))
        self.assertEqual(kfx.kfx_problem(
            'ERROR: Conversion error: Amazon Kindle Previewer was not found. '
            'That program must be installed…', False),
            kfx.NO_KINDLE_PREVIEWER)

    def run_fake(self, plugin):
        out = os.path.join(self.dir, 'b.kfx')
        original = kfx.kfx_output
        kfx.kfx_output = lambda: plugin
        try:
            problem, log = kfx.run_kfx_output('in.epub', out)
        finally:
            kfx.kfx_output = original
        return problem, log, os.path.isfile(out)

    def test_run_kfx_output(self):
        plugin = FakeKfxOutput()
        problem, log, made = self.run_fake(plugin)
        self.assertEqual((problem, made), (None, True))
        self.assertEqual(plugin.argv, ['calibre-debug', 'in.epub',
                                       os.path.join(self.dir, 'b.kfx')])
        self.assertIn('Successfully converted to KFX', log)

    def test_run_kfx_output_errors(self):
        # KFX written in spite of an error: removed
        problem, log, made = self.run_fake(FakeKfxOutput(
            message='ERROR: Missing resource'))
        self.assertEqual((problem, made), (kfx.FAILED, False))
        problem, log, made = self.run_fake(FakeKfxOutput(
            write=False, exception=Exception(
                'Conversion error: Amazon Kindle Previewer was not found.')))
        self.assertEqual((problem, made), (kfx.NO_KINDLE_PREVIEWER, False))
        self.assertIn('ERROR: Conversion error', log)
        problem, log, made = self.run_fake(FakeKfxOutput(
            write=False, exception=SystemExit(2)))
        self.assertEqual((problem, made), (kfx.FAILED, False))
        problem, log, made = self.run_fake(None)
        self.assertEqual((problem, made), (kfx.FAILED, False))
        self.assertIn('not installed or is disabled', log)

    def prepare(self, home, ready=True):
        folder = os.path.join(home, *kfx.PREPARED_DIR)
        os.makedirs(folder)
        if ready:
            with open(os.path.join(folder, kfx.PREPARED_MARK), 'w') as f:
                f.write('script=1\n')
        return folder

    def test_previewer_environment(self):
        """On Linux the Kindle Previewer prepared by the script is given to
        KFX Output, unless the user has set up their own."""
        home = os.path.join(self.dir, 'home')
        env = {'PATH': '/usr/bin'}
        self.assertEqual(kfx.previewer_environment(
            env, {}, 'linux', home), {})
        self.assertTrue(kfx.needs_linux_setup(env, {}, 'linux', home))
        self.assertFalse(kfx.needs_linux_setup(env, {}, 'darwin', home))
        self.assertFalse(kfx.needs_linux_setup(env, {}, 'win32', home))
        folder = self.prepare(home, ready=False)
        # unfinished (no "ready"): not used
        self.assertEqual(kfx.previewer_environment(
            env, {}, 'linux', home), {})
        self.assertTrue(kfx.needs_linux_setup(env, {}, 'linux', home))
        self.prepare(os.path.join(self.dir, 'home2'))
        home = os.path.join(self.dir, 'home2')
        folder = os.path.join(home, *kfx.PREPARED_DIR)
        self.assertEqual(kfx.previewer_environment(env, {}, 'linux', home), {
            'KP4_PATH': os.path.join(folder, 'app'),
            'WINEPREFIX': os.path.join(folder, 'prefix'),
            'PATH': os.path.join(folder, 'bin') + os.pathsep + '/usr/bin'})
        self.assertFalse(kfx.needs_linux_setup(env, {}, 'linux', home))
        self.assertEqual(kfx.previewer_environment(
            env, {}, 'darwin', home), {})
        # Kindle Previewer set up by the user: left alone
        for own_env, tweaks in (
                (dict(env, KP4_PATH='/opt/kpr'), {}),
                (env, {'kfx_output_previewer_path': '/opt/kpr'}),
                (env, {'kfx_output_wineprefix': '/opt/wine'})):
            self.assertEqual(kfx.previewer_environment(
                own_env, tweaks, 'linux', home), {})
            self.assertFalse(kfx.needs_linux_setup(
                own_env, tweaks, 'linux', os.path.join(self.dir, 'home')))
        wine = os.path.join(home, '.wine')
        os.makedirs(wine)
        with open(os.path.join(wine, 'user.reg'), 'w') as f:
            f.write('[Software\\\\Amazon\\\\Kindle Previewer 3] 1\n')
        self.assertEqual(kfx.previewer_environment(env, {}, 'linux', home),
                         {})

    def test_environment(self):
        os.environ.pop('EQT_TEST_A', None)
        os.environ['EQT_TEST_B'] = 'b'
        self.addCleanup(os.environ.pop, 'EQT_TEST_B', None)
        with kfx.environment({'EQT_TEST_A': 'a', 'EQT_TEST_B': 'c'}):
            self.assertEqual(os.environ['EQT_TEST_A'], 'a')
            self.assertEqual(os.environ['EQT_TEST_B'], 'c')
        self.assertNotIn('EQT_TEST_A', os.environ)
        self.assertEqual(os.environ['EQT_TEST_B'], 'b')
        with kfx.environment({}):
            pass

    def test_run_kfx_output_with_prepared_previewer(self):
        """KFX Output sees the variables only during its call."""
        seen = {}

        class Plugin(FakeKfxOutput):
            def cli_main(self, argv):
                seen.update(os.environ)
                FakeKfxOutput.cli_main(self, argv)

        original = kfx.previewer_environment
        kfx.previewer_environment = lambda: {'EQT_TEST_KP4': 'x'}
        self.addCleanup(setattr, kfx, 'previewer_environment', original)
        problem, log, made = self.run_fake(Plugin())
        self.assertEqual((problem, made), (None, True))
        self.assertEqual(seen.get('EQT_TEST_KP4'), 'x')
        self.assertNotIn('EQT_TEST_KP4', os.environ)

    def test_make_book_kfx(self):
        """The worker gives KFX Output the copy with "en" for a Polish
        book and the fixed EPUB as it is for an English one."""
        seen = []

        def run(copy, out):
            with zipfile.ZipFile(copy) as z:
                seen.append(z.read('OEBPS/Text/c.xhtml').decode())
            with open(out, 'wb') as f:
                f.write(b'KFX')
            return None, 'Successfully converted to KFX\n'
        original = kfx.run_kfx_output
        kfx.run_kfx_output = run
        self.addCleanup(setattr, kfx, 'run_kfx_output', original)
        for lang, english in (('pl', True), ('en', False)):
            epub = self.make_epub(lang + '.epub', lang, (
                '<body><p>a</p></body>', '<body><p>c</p></body>'))
            problem, log = worker.make_book_kfx(
                kfx, epub, True, kfx.KINDLE_LANGUAGES, kfx.LANGUAGE_FIXUPS)
            self.assertIsNone(problem)
            self.assertEqual('lang="en"' in seen[-1], english, lang)
            self.assertEqual('marked as English' in log, english, lang)
            self.assertTrue(os.path.isfile(os.path.join(
                self.dir, lang + '.kfx')))

    def test_make_book_kfx_broken_epub(self):
        epub = os.path.join(self.dir, 'x.epub')
        with open(epub, 'wb') as f:
            f.write(b'not a zip')
        problem, log = worker.make_book_kfx(
            kfx, epub, True, kfx.KINDLE_LANGUAGES, kfx.LANGUAGE_FIXUPS)
        self.assertEqual(problem, kfx.FAILED)
        self.assertIn('ERROR: the EPUB cannot be read', log)


class TestUpdate(unittest.TestCase):

    def test_versions(self):
        self.assertEqual(update.parse_version('v1.2'), (1, 2, 0))
        self.assertEqual(update.parse_version('1.2.3'), (1, 2, 3))
        self.assertEqual(update.parse_version('V2'), (2, 0, 0))
        for wrong in (None, '', 'v', 'v1.0-beta', 'latest', '1..2'):
            self.assertIsNone(update.parse_version(wrong), wrong)
        self.assertEqual(update.version_text((1, 0, 0)), '1.0')
        self.assertEqual(update.version_text((1, 2, 1)), '1.2.1')
        self.assertTrue(update.is_newer('1.10', (1, 9, 0)))
        self.assertTrue(update.is_newer('1.0.1', (1, 0, 0)))
        self.assertFalse(update.is_newer('1.0', (1, 0, 0)))
        self.assertFalse(update.is_newer('0.9', (1, 0, 0)))
        self.assertFalse(update.is_newer(None, (1, 0, 0)))

    def test_newer_release(self):
        self.assertEqual(update.newer_release(release(), (1, 0, 0)), {
            'version': '1.1',
            'url': 'https://github.com/quiris11/epubQTools/releases/tag/'
                   'v1.1'})
        self.assertEqual(update.newer_release(
            release('v1.0.2', 'epubQTools-calibre-1.0.2.zip'),
            (1, 0, 0))['version'], '1.0.2')

    def test_no_newer_release(self):
        current = (1, 0, 0)
        for answer in (release('v1.0'),            # the same version
                       release('v0.9'),            # older
                       release(zip_name=None),     # without the plugin
                       release(zip_name='epubQTools-1.1.zip'),
                       release(draft=True), release(prerelease=True),
                       release('nightly'),
                       release(html_url='https://example.com/x'),
                       release(assets=None), {}, None, [], 'v1.1'):
            self.assertIsNone(update.newer_release(answer, current), answer)

    def test_check_due(self):
        def at(day, hour, minute=0, second=0):     # local time, Nov 2026
            return time.mktime((2026, 11, day, hour, minute, second,
                                0, 0, -1))
        self.assertTrue(update.check_due(None, at(30, 8)))
        self.assertTrue(update.check_due('x', at(30, 8)))
        # the first start on a new day asks, though not 24 hours passed
        self.assertTrue(update.check_due(at(29, 21, 32), at(30, 8)))
        self.assertTrue(update.check_due(at(29, 23, 59, 59), at(30, 0, 0, 1)))
        # later starts the same day do not
        self.assertFalse(update.check_due(at(30, 8), at(30, 8)))
        self.assertFalse(update.check_due(at(30, 0, 0, 1), at(30, 23, 59)))
        self.assertTrue(update.check_due(at(29, 9), at(30, 22)))
        self.assertTrue(update.check_due(at(30, 9), at(30, 8)))  # clock back


class TestTranslations(unittest.TestCase):

    def texts(self):
        """The texts given to tr() in the modules of the plugin."""
        found = set()
        for name in os.listdir(PLUGIN):
            if not name.endswith('.py') or name == 'translations.py':
                continue
            with open(os.path.join(PLUGIN, name), encoding='utf-8') as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and
                        isinstance(node.func, ast.Name) and
                        node.func.id == 'tr'):
                    self.assertIsInstance(node.args[0], ast.Constant)
                    found.add(node.args[0].value)
        return found

    def test_every_text_has_polish(self):
        self.assertEqual(self.texts(), set(translations.POLISH))

    def test_same_placeholders(self):
        for en, pl in translations.POLISH.items():
            self.assertEqual(re.findall('%.', en), re.findall('%.', pl), en)
            self.assertNotEqual(en, pl)

    def test_language(self):
        tr = translations.tr
        self.assertEqual(tr('No change', 'pl'), 'Bez zmian')
        self.assertEqual(tr('No change', 'pl_PL'), 'Bez zmian')
        self.assertEqual(tr('No change', 'en'), 'No change')
        self.assertEqual(tr('No change', 'de'), 'No change')
        self.assertEqual(tr('Not translated', 'pl'), 'Not translated')
        # the numbers of letters: Polish words per number, not a suffix
        for en, pl in (('2 letters (default)', '2 litery (domyślnie)'),
                       ('3 letters', '3 litery'), ('4 letters', '4 litery'),
                       ('5 letters', '5 liter')):
            self.assertEqual(tr(en, 'pl'), pl)
            self.assertEqual(tr(en, 'en'), en)
        try:
            from calibre.utils.localization import get_lang
            expected = get_lang()       # in calibre: its language
        except ImportError:
            expected = 'en'             # without calibre
        self.assertEqual(translations.language(), expected)


class TestBuild(unittest.TestCase):

    def test_zip(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        out = os.path.join(tmp, 'plugin.zip')
        names = build_calibre_plugin.build(out)
        with zipfile.ZipFile(out) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(sorted(z.namelist()), sorted(names))
        for name in ('__init__.py', 'action.py', 'config.py', 'library.py',
                     'options.py', 'sendtokindle.py', 'translations.py',
                     'update.py', 'worker.py', 'kfx.py',
                     'plugin-import-name-epubqtools.txt', 'NOTICE',
                     'LICENSE', 'licenses/GPL-3.0.txt',
                     'licenses/LGPL-3.0.txt',
                     'licenses/tinycss2-BSD-3-Clause.txt',
                     'licenses/cssselect-BSD-3-Clause.txt',
                     'lib/__init__.py', 'lib/epubqfix.py',
                     'lib/resources/dictionaries/hyph_pl_PL.dic',
                     'deps/tinycss2/__init__.py',
                     'deps/cssselect/__init__.py', 'deps/cssselect/xpath.py'):
            self.assertIn(name, names)
        self.assertFalse([n for n in names
                          if n.endswith('.pyc') or '__pycache__' in n or
                          n.endswith('.DS_Store')])
        root = os.path.dirname(PLUGIN)
        tracked = subprocess.run(
            ['git', '-C', root, 'ls-files', 'lib', 'calibre_plugin'],
            capture_output=True, text=True).stdout.split()
        for path in tracked:
            name = path[len('calibre_plugin/'):] if path.startswith(
                'calibre_plugin/') else path
            self.assertIn(name, names)


if __name__ == '__main__':
    unittest.main()
