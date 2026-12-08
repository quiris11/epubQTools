# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#
import contextlib
import importlib.util
import io
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    'regression', os.path.join(HERE, '..', 'tools', 'regression.py'))
regression = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(regression)

# a stand-in for epubQTools: copies every book into MOH/<name>_moh.epub,
# writes "MARK" (from the program directory) into it and prints a message;
# with -n it first renames the book to "MARK - <name>"
FAKE_MAIN = '''import os, sys, zipfile
here = os.path.dirname(os.path.abspath(__file__))
mark = open(os.path.join(here, 'mark.txt')).read()
os.makedirs('MOH', exist_ok=True)
if '-n' in sys.argv:
    for f in os.listdir('.'):
        if f.endswith('.epub'):
            os.rename(f, mark + ' - ' + f)
for f in sorted(os.listdir('.')):
    if f.endswith('.epub'):
        if 'broken' in f:
            print('! CRITICAL! ' + mark)
            continue
        src = zipfile.ZipFile(f)
        with zipfile.ZipFile('MOH/' + f[:-5] + '_moh.epub', 'w') as z:
            for n in src.namelist():
                z.writestr(n, src.read(n).replace(b'MARK', mark.encode()))
        print('done ' + f)
'''

# under calibre-debug sys.executable is calibre-debug itself, which cannot
# run a Python program, so the tool cannot start the versions it compares
NO_PYTHON = unittest.skipIf(
    getattr(sys, 'frozen', False),
    'sys.executable cannot run Python programs (calibre-debug)')


def write_epub(path, text):
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip')
        z.writestr('OEBPS/a.xhtml', text)


def fake_program(path, mark):
    os.makedirs(path)
    with open(os.path.join(path, '__main__.py'), 'w') as f:
        f.write(FAKE_MAIN)
    with open(os.path.join(path, 'mark.txt'), 'w') as f:
        f.write(mark)


class RegressionToolTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def books(self):
        os.makedirs(self.path('books', 'MOH'))
        os.makedirs(self.path('books', '.hidden'))
        write_epub(self.path('books', 'same.epub'), '<p>no mark</p>')
        write_epub(self.path('books', 'changed.epub'), '<p>MARK</p>')
        write_epub(self.path('books', 'broken.epub'), '<p>x</p>')
        shutil.copy(self.path('books', 'same.epub'),
                    self.path('books', 'copy of same.epub'))
        write_epub(self.path('books', 'x_moh.epub'), 'result')
        write_epub(self.path('books', 'MOH', 'y.epub'), 'result')
        write_epub(self.path('books', '.hidden', 'z.epub'), 'hidden')

    def run_tool(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            rc = regression.main(list(argv))
        return rc, out.getvalue()

    def test_scan_skips_results_hidden_and_duplicates(self):
        self.books()
        found = list(regression.scan([self.path('books')]))
        self.assertEqual(sorted(os.path.basename(p) for p in found),
                         ['broken.epub', 'changed.epub', 'copy of same.epub',
                          'same.epub'])
        names = [os.path.basename(p) for p in regression.unique_books(found)]
        self.assertEqual(names, ['broken.epub', 'changed.epub',
                                 'copy of same.epub'])
        found = regression.scan([self.path('books')], exclude=['broken'])
        self.assertNotIn('broken.epub', [os.path.basename(p) for p in found])

    def test_normalize_log(self):
        work = '/w/reg'
        text = ('eQT-20261203103117.log 2026-12-03 10:31:17\n'
                '/var/folders/x/T/epubQTools-tmp-ab_12/OEBPS/a.xhtml\n'
                '  File "/w/reg/src-old/lib/epubqfix.py", line 1935, in f\n'
                '/w/reg/new/17/book.epub\n')
        self.assertEqual(
            regression.normalize_log(text, work),
            'eQT-<time>.log <time>\n<tmp>/OEBPS/a.xhtml\n'
            '  File "epubqfix.py", line N, in f\n<dir>/book.epub\n')

    def test_first_difference(self):
        k, a, b = regression.first_difference('abcdef', 'abcXef', width=4)
        self.assertEqual((k, a, b), (3, 'bcde', 'bcXe'))

    @NO_PYTHON
    def test_run_and_compare(self):
        self.books()
        fake_program(self.path('old'), 'one')
        fake_program(self.path('new'), 'two')
        work = self.path('work')
        rc, out = self.run_tool(
            'run', '--work', work, '--old', self.path('old'),
            '--new', self.path('new'), '--scan', self.path('books'),
            '--args', '', '-j', '2')
        self.assertEqual(rc, 1)
        self.assertIn('    1  same\n', out)
        self.assertIn('DIFFERENT CONTENT  #2  ', out)
        self.assertIn('MOH/changed_moh.epub: OEBPS/a.xhtml at 3', out)
        self.assertIn("old: '<p>one</p>'", out)
        self.assertIn("new: '<p>two</p>'", out)
        self.assertIn('without output in both, DIFFERENT MESSAGES  #1', out)
        self.assertIn('-! CRITICAL! one', out)
        self.assertIn('+! CRITICAL! two', out)
        with open(os.path.join(work, 'report.txt'), encoding='utf-8') as f:
            self.assertEqual(f.read(), out)
        # the book copies are removed, the results stay
        self.assertEqual(sorted(os.listdir(os.path.join(work, 'new', '2'))),
                         ['MOH', 'out.txt', 'rc.txt'])
        # ignoring what differs makes the books the same
        rc, out = self.run_tool('compare', work, '--ignore', 'one|two')
        self.assertEqual(rc, 0)
        self.assertIn('    2  same\n', out)
        self.assertIn('    1  without output in both, same messages\n', out)

    @NO_PYTHON
    def test_resume_processes_only_what_is_missing(self):
        self.books()
        fake_program(self.path('old'), 'one')
        fake_program(self.path('new'), 'one')
        work = self.path('work')
        self.run_tool('run', '--work', work, '--old', self.path('old'),
                      '--new', self.path('new'), '--scan',
                      self.path('books'), '--args', '', '-j', '1')
        os.remove(os.path.join(work, 'new', '3', 'rc.txt'))
        stamp = os.path.getmtime(os.path.join(work, 'old', '1', 'rc.txt'))
        rc, out = self.run_tool('run', '--work', work, '--resume')
        self.assertEqual(rc, 0)
        self.assertIn('    2  same\n', out)
        self.assertTrue(os.path.exists(os.path.join(work, 'new', '3',
                                                    'rc.txt')))
        self.assertEqual(stamp, os.path.getmtime(
            os.path.join(work, 'old', '1', 'rc.txt')))

    @NO_PYTHON
    def test_run_with_rename(self):
        # the book has a new name after -n: the run goes on and the
        # renamed copy stays, so the names are compared too
        os.makedirs(self.path('books'))
        write_epub(self.path('books', 'b.epub'), '<p>x</p>')
        fake_program(self.path('old'), 'one')
        fake_program(self.path('new'), 'two')
        work = self.path('work')
        rc, out = self.run_tool(
            'run', '--work', work, '--old', self.path('old'),
            '--new', self.path('new'), '--scan', self.path('books'),
            '--args=-n', '-j', '1')
        self.assertEqual(rc, 1)
        self.assertIn('DIFFERENT FILES  #1  ', out)
        self.assertEqual(sorted(os.listdir(os.path.join(work, 'new', '1'))),
                         ['MOH', 'out.txt', 'rc.txt', 'two - b.epub'])

    def test_run_refuses_a_used_directory(self):
        self.books()
        os.makedirs(self.path('work'))
        open(self.path('work', 'something'), 'w').close()
        with self.assertRaises(SystemExit):
            self.run_tool('run', '--work', self.path('work'),
                          '--scan', self.path('books'))


if __name__ == '__main__':
    unittest.main()
