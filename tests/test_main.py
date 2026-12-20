# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#
import os
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fake_epubcheck_tools(test):
    """A tools folder (removed after the test) with an EpubCheck ZIP and
    a fake java: for the books named bad* it prints an unknown error and
    a known one, for known* only a known one, and writes its arguments
    to java-args.txt."""
    tools = tempfile.mkdtemp(prefix='eqt-tools-')
    test.addCleanup(shutil.rmtree, tools)
    with zipfile.ZipFile(os.path.join(tools, 'epubcheck-5.4.0.zip'),
                         'w') as z:
        z.writestr('epubcheck-5.4.0/epubcheck.jar', '')
    java = os.path.join(tools, 'java')
    with open(java, 'w') as f:
        f.write('#!%s\nimport os, sys\nargs = sys.argv[1:]\n'
                'with open(os.path.join(%r, "java-args.txt"), "a") as f:\n'
                '    f.write(" ".join(args[:-1]) + "\\n")\n'
                'name = os.path.basename(args[-1])\n'
                'if name.startswith("bad"):\n'
                '    sys.stderr.write("ERROR(RSC-001): " + args[-1] + '
                '"\\n")\n'
                'if name.startswith(("bad", "known")):\n'
                '    sys.stderr.write("ERROR(RSC-005): " + args[-1] + '
                '"/a.html(1,2): attribute \\"role\\" not allowed '
                'here\\n")\n' % (sys.executable, tools))
    os.chmod(java, 0o755)
    return tools


class CommandLineTest(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='eqt-test-')
        for sub in ('a', 'b'):
            os.makedirs(os.path.join(self.dir, sub))
            open(os.path.join(self.dir, sub, 'x.epub'), 'wb').close()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def run_eqt(self, *args):
        return subprocess.run([sys.executable, REPO] + list(args),
                              capture_output=True, text=True, cwd=self.dir)

    def test_individual_without_number_before_directory(self):
        for args in (('-i', self.dir), (self.dir, '-i'),
                     ('--individual', self.dir)):
            with self.subTest(args):
                result = self.run_eqt(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('[b]\n  1  x.epub', result.stdout)

    def test_individual_list_alphabetical(self):
        for name in ('Żak.epub', 'zebra.epub', 'Łoś.epub', 'lis.epub',
                     'Ala.epub', 'Ala 2.epub'):
            open(os.path.join(self.dir, name), 'wb').close()
        result = self.run_eqt('-i', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        listed = [line.split(None, 1)[1] for line in
                  result.stdout.splitlines()
                  if line.startswith('  ') and line.split()[0].isdigit()]
        self.assertEqual(listed, ['Ala.epub', 'Ala 2.epub', 'lis.epub',
                                  'Łoś.epub', 'zebra.epub', 'Żak.epub',
                                  'x.epub', 'x.epub'])
        self.assertIn('[a]\n  6  x.epub\n\n[b]\n  7  x.epub',
                      result.stdout)
        self.assertIn('8 file(s)', result.stdout)

    def test_individual_number_list(self):
        # x.epub in a and b are numbers 0 and 1; --author needs one file
        for nr in ('0,1', '0-1', '1,0'):
            with self.subTest(nr):
                result = self.run_eqt('-i', nr, '--author', 'A, B', self.dir)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('work only with one file', result.stdout)
        for nr in ('2', '0,2', '1-3'):
            with self.subTest(nr):
                result = self.run_eqt('-i', nr, self.dir)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('File number "%s" not found' % nr,
                              result.stdout)

    def test_log_or_tools_without_value_before_directory(self):
        logs = tempfile.mkdtemp(prefix='eqt-logs-')
        self.addCleanup(shutil.rmtree, logs)
        for args, log_dir in ((('-i', '-l', self.dir), self.dir),
                              (('-i', '--log', self.dir), self.dir),
                              (('-i', '--tools', self.dir), None),
                              (('-i', '--tools', logs, '-l', self.dir),
                               self.dir),
                              (('-i', '-l', logs, self.dir), logs)):
            with self.subTest(args):
                result = self.run_eqt(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('[b]\n  1  x.epub', result.stdout)
                for d in (self.dir, logs):
                    found = [f for f in os.listdir(d) if f.endswith('.log')]
                    self.assertEqual(len(found), d == log_dir, d)
                    for f in found:
                        os.remove(os.path.join(d, f))

    def test_log_directory_named_1(self):
        # run_eqt runs in self.dir, so '1' is self.dir/1
        log_dir = os.path.join(self.dir, '1')
        os.makedirs(log_dir)
        result = self.run_eqt('-i', '-l', '1', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            len([f for f in os.listdir(log_dir) if f.endswith('.log')]), 1)
        self.assertFalse(
            [f for f in os.listdir(self.dir) if f.endswith('.log')])

    def test_old_moh_files_skipped(self):
        def touch(*path):
            os.makedirs(os.path.join(self.dir, *path[:-1]), exist_ok=True)
            open(os.path.join(self.dir, *path), 'wb').close()
        touch('a', 'A - T.epub')
        touch('MOH', 'a', 'A - T_moh.epub')
        touch('MOH', 'A - T_moh.epub')          # flat MOH of older versions
        touch('a', 'A - T_moh.epub')            # next to the original
        touch('MOH', 'A - U_moh.epub')          # original deleted: kept
        result = self.run_eqt('-t', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            sorted(os.listdir(os.path.join(self.dir, 'TS2K'))),
            ['T.epub', 'U.epub'])
        for path in (('MOH', 'A - T_moh.epub'), ('a', 'A - T_moh.epub')):
            self.assertIn('  - ' + os.path.join(self.dir, *path),
                          result.stdout)

    def test_send_to_kindle_individual(self):
        for sub, title in (('a', 'T'), ('b', 'U')):
            os.makedirs(os.path.join(self.dir, 'MOH', sub))
            open(os.path.join(self.dir, sub, 'A - %s.epub' % title),
                 'wb').close()
            open(os.path.join(self.dir, 'MOH', sub, 'A - %s_moh.epub' %
                              title), 'wb').close()
        # 0 A - T.epub, 1 x.epub, 2 A - U.epub, 3 x.epub
        result = self.run_eqt('-i', '2', '-t', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(os.listdir(os.path.join(self.dir, 'TS2K')),
                         ['U.epub'])

    def test_send_to_kindle_individual_keeps_other_files(self):
        os.makedirs(os.path.join(self.dir, 'MOH', 'b'))
        open(os.path.join(self.dir, 'b', 'A - U.epub'), 'wb').close()
        with open(os.path.join(self.dir, 'MOH', 'b', 'A - U_moh.epub'),
                  'wb') as f:
            f.write(b'new')
        os.makedirs(os.path.join(self.dir, 'TS2K'))
        for name in ('T.epub', 'U.epub'):
            with open(os.path.join(self.dir, 'TS2K', name), 'wb') as f:
                f.write(b'old')
        # 0 a/x.epub, 1 A - U.epub, 2 b/x.epub
        result = self.run_eqt('-i', '1', '-t', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        ts2k = os.path.join(self.dir, 'TS2K')
        self.assertEqual(sorted(os.listdir(ts2k)), ['T.epub', 'U.epub'])
        with open(os.path.join(ts2k, 'U.epub'), 'rb') as f:
            self.assertEqual(f.read(), b'new')

    # only macOS file systems treat NFD and NFC names as the same file
    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_send_to_kindle_composes_polish_letters(self):
        nfd = unicodedata.normalize('NFD', 'Ścieżka żółwia')
        os.makedirs(os.path.join(self.dir, 'MOH'))
        open(os.path.join(self.dir, 'A - %s.epub' % nfd), 'wb').close()
        open(os.path.join(self.dir, 'MOH', 'A - %s_moh.epub' % nfd),
             'wb').close()
        # an old decomposed copy from an earlier run
        os.makedirs(os.path.join(self.dir, 'TS2K'))
        open(os.path.join(self.dir, 'TS2K', nfd + '.epub'), 'wb').close()
        result = self.run_eqt('-i', '0', '-t', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(os.listdir(os.path.join(self.dir, 'TS2K')),
                         ['Ścieżka żółwia.epub'])

    def make_epub(self, name, title, creator, creator_id='', extra=''):
        with zipfile.ZipFile(os.path.join(self.dir, name), 'w') as z:
            z.writestr('mimetype', 'application/epub+zip')
            z.writestr(
                'META-INF/container.xml',
                '<?xml version="1.0"?><container version="1.0" xmlns="urn:'
                'oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                '<rootfile full-path="content.opf" media-type="application/'
                'oebps-package+xml"/></rootfiles></container>')
            z.writestr(
                'content.opf',
                '<?xml version="1.0"?><package xmlns="http://www.idpf.org/'
                '2007/opf" version="3.0"><metadata xmlns:dc="http://purl.org'
                '/dc/elements/1.1/"><dc:title>%s</dc:title><dc:creator%s>%s'
                '</dc:creator>%s</metadata></package>' % (
                    title, ' id="%s"' % creator_id if creator_id else '',
                    creator, extra))

    def make_full_epub(self, name, title, creator, text='Tekst.'):
        """A book qfix (-e) accepts: a nav document and one chapter."""
        page = ('<?xml version="1.0" encoding="utf-8"?><html xmlns="http://'
                'www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/'
                'ops"><head><title>%s</title></head><body>%s</body></html>')
        with zipfile.ZipFile(os.path.join(self.dir, name), 'w') as z:
            z.writestr('mimetype', 'application/epub+zip')
            z.writestr(
                'META-INF/container.xml',
                '<?xml version="1.0"?><container version="1.0" xmlns="urn:'
                'oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                '<rootfile full-path="content.opf" media-type="application/'
                'oebps-package+xml"/></rootfiles></container>')
            z.writestr(
                'content.opf',
                '<?xml version="1.0"?><package xmlns="http://www.idpf.org/'
                '2007/opf" version="3.0" unique-identifier="id"><metadata '
                'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier '
                'id="id">x</dc:identifier><dc:title>%s</dc:title><dc:creator>'
                '%s</dc:creator><dc:language>pl</dc:language></metadata>'
                '<manifest><item id="nav" href="nav.xhtml" properties="nav" '
                'media-type="application/xhtml+xml"/><item id="c1" '
                'href="c1.xhtml" media-type="application/xhtml+xml"/>'
                '</manifest><spine><itemref idref="c1"/></spine></package>'
                % (title, creator))
            z.writestr('nav.xhtml', page % (title, (
                '<nav epub:type="toc"><ol><li><a href="c1.xhtml">%s</a>'
                '</li></ol></nav>' % title)))
            z.writestr('c1.xhtml', page % (title, '<p>%s</p>' % text))

    def test_individual_rename_then_later_steps_use_new_name(self):
        self.make_full_epub('y.epub', 'Tytuł', 'Autor')
        self.make_full_epub('z.epub', 'Inny', 'Ktoś')
        # 0 y.epub, 1 z.epub, 2 a/x.epub, 3 b/x.epub
        result = self.run_eqt('-i', '0,1', '-n', '-e', '-t', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('No such file', result.stdout)
        self.assertNotIn('not found or already renamed', result.stdout)
        self.assertEqual(
            sorted(f for f in os.listdir(self.dir) if f.endswith('.epub')),
            ['Autor - Tytuł.epub', 'Ktoś - Inny.epub'])
        self.assertEqual(sorted(os.listdir(os.path.join(self.dir, 'MOH'))),
                         ['Autor - Tytuł_moh.epub', 'Ktoś - Inny_moh.epub'])
        self.assertEqual(sorted(os.listdir(os.path.join(self.dir, 'TS2K'))),
                         ['Inny.epub', 'Tytuł.epub'])

    def test_individual_rename_skips_broken_zip(self):
        # a/x.epub and b/x.epub are empty files, not ZIP archives
        result = self.run_eqt('-i', '0', '-n', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('! CRITICAL! Problem with file "x.epub"',
                      result.stdout)

    def test_fix_missing_container_repairs_mimetype(self):
        path = os.path.join(self.dir, 'y.epub')
        self.make_epub('y.epub', 'Tytuł', 'Autor')
        with zipfile.ZipFile(path) as z:
            entries = [(i.filename, z.read(i)) for i in z.infolist()]
        # mimetype last and compressed
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, data in entries[1:] + entries[:1]:
                z.writestr(name, data)
        result = self.run_eqt('-i', '0', '-e', '--fix-missing-container',
                              '-v', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Repaired: mimetype file', result.stdout)
        with zipfile.ZipFile(path) as z:
            first = z.infolist()[0]
            self.assertEqual(first.filename, 'mimetype')
            self.assertEqual(first.compress_type, zipfile.ZIP_STORED)
            self.assertEqual(z.read(first), b'application/epub+zip')
        result = self.run_eqt('-i', '0', '-e', '--fix-missing-container',
                              '-v', self.dir)
        self.assertIn('Repairing not needed', result.stdout)

    def test_rename_repairs_kindlegensrc(self):
        # like kindlegensrc.epub unpacked from a MOBI file: no mimetype and
        # no META-INF/container.xml, the OPF file after the images
        self.make_epub('kindlegensrc.epub', 'Czarne światło',
                       'Marta Guzowska')
        path = os.path.join(self.dir, 'kindlegensrc.epub')
        with zipfile.ZipFile(path) as z:
            opf = z.read('content.opf')
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('image/a.jpeg', b'jpeg')
            z.writestr('content.opf', opf)
        # without -v: the repair is shown, not only the problem
        result = self.run_eqt('-i', '0', '-n', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('WARNING! Repaired in the original file: mimetype',
                      result.stdout)
        self.assertIn('Repaired in the original file: missing or broken '
                      'META-INF/container.xml', result.stdout)
        self.assertNotIn('CRITICAL', result.stdout)
        self.assertEqual(self.epub_names(),
                         ['Marta Guzowska - Czarne światło.epub'])
        with zipfile.ZipFile(os.path.join(
                self.dir, 'Marta Guzowska - Czarne światło.epub')) as z:
            first = z.infolist()[0]
            self.assertEqual(first.filename, 'mimetype')
            self.assertEqual(first.compress_type, zipfile.ZIP_STORED)
            self.assertIn(b'full-path="content.opf"',
                          z.read('META-INF/container.xml'))
            self.assertEqual(z.read('image/a.jpeg'), b'jpeg')
            self.assertEqual(z.read('content.opf'), opf)

    def test_rename_leaves_correct_book_unchanged(self):
        self.make_epub('y.epub', 'Tytuł', 'Autor')
        with open(os.path.join(self.dir, 'y.epub'), 'rb') as f:
            before = f.read()
        result = self.run_eqt('-i', '0', '-n', '-v', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('Repaired', result.stdout)
        with open(os.path.join(self.dir, 'Autor - Tytuł.epub'), 'rb') as f:
            self.assertEqual(f.read(), before)

    def epub_names(self):
        return [f for f in os.listdir(self.dir) if f.endswith('.epub')]

    def test_rename_composes_polish_letters(self):
        self.make_epub('y.epub', unicodedata.normalize('NFD', 'Żółw'),
                       'Łucja Ślęzak')
        # 0 y.epub, 1 a/x.epub, 2 b/x.epub
        result = self.run_eqt('-i', '0', '-n', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.epub_names(), ['Łucja Ślęzak - Żółw.epub'])

    def test_rename_decomposed_name_in_place(self):
        name = unicodedata.normalize('NFD', 'Łucja Ślęzak - Żółw.epub')
        self.make_epub(name, 'Żółw', 'Łucja Ślęzak')
        result = self.run_eqt('-i', '0', '-n', '-v', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.epub_names(), ['Łucja Ślęzak - Żółw.epub'])
        self.assertIn('to composed letters', result.stdout)

    def test_rename_skips_translator(self):
        self.make_epub(
            'y.epub', 'Agrypa', 'Robert Harris',
            creator_id='c1', extra='<meta refines="#c1" property="role">aut'
            '</meta><dc:creator id="c2">Andrzej Szulc</dc:creator>'
            '<meta refines="#c2" property="role">trl</meta>')
        result = self.run_eqt('-i', '0', '-n', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.epub_names(), ['Robert Harris - Agrypa.epub'])

    def test_rename_composed_name_not_needed(self):
        self.make_epub('Łucja Ślęzak - Żółw.epub', 'Żółw', 'Łucja Ślęzak')
        result = self.run_eqt('-i', '0', '-n', '-v', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.epub_names(), ['Łucja Ślęzak - Żółw.epub'])
        self.assertIn('is not needed', result.stdout)

    def test_quiet_output_shows_problems_with_book_name(self):
        # a/x.epub and b/x.epub are not ZIP files, y.epub is fine
        self.make_epub('y.epub', 'Żółw', 'Łucja Ślęzak')
        result = self.run_eqt('-n', '-l', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        for sub in ('a', 'b'):
            self.assertIn('--- %s\n! CRITICAL! Problem with file "x.epub"'
                          % os.path.join(sub, 'x.epub'), result.stdout)
        self.assertNotIn('y.epub', result.stdout)
        self.assertNotIn('* ', result.stdout)
        # the log gets all messages, without book names
        logs = [f for f in os.listdir(self.dir) if f.endswith('.log')]
        with open(os.path.join(self.dir, logs[0]), encoding='utf-8') as f:
            log = f.read()
        self.assertIn('* Renamed file "y.epub"', log)
        self.assertNotIn('--- ', log)

    def test_skip_hyphenate_headers_removed(self):
        # headings are never hyphenated now, so -r is gone
        self.make_full_epub('y.epub', 'Tytuł', 'Autor')
        with_r = self.run_eqt('-r', '-e', '-l', self.dir)
        self.assertEqual(with_r.returncode, 2)
        self.assertIn('unrecognized arguments: -r', with_r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'MOH')))

    def test_quiet_output_hides_start_and_finish(self):
        result = self.run_eqt('-e', self.dir)
        self.assertNotIn('START ', result.stdout)
        self.assertIn('--- %s\n* EPUB file "x.epub" is corrupted! Trying '
                      'to fix it... NOT FIXED' % os.path.join('a', 'x.epub'),
                      result.stdout)
        self.assertIn('* Files finished with PROBLEMS (2 of 2):\n'
                      '  - %s\n  - %s'
                      % (os.path.join('a', 'x.epub'),
                         os.path.join('b', 'x.epub')),
                      result.stdout)

    def test_verbose_output(self):
        self.make_epub('y.epub', 'Żółw', 'Łucja Ślęzak')
        result = self.run_eqt('-n', '-v', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('* Renamed file "y.epub"', result.stdout)
        self.assertNotIn('--- ', result.stdout)

    def folder_contents(self, folder):
        """Every file of folder: the entries of an EPUB (without the dates
        of the ZIP), the text of a log (under one name)."""
        contents = {}
        for root, dirs, files in os.walk(folder):
            for f in files:
                path = os.path.join(root, f)
                name = os.path.relpath(path, folder)
                if f.endswith('.log'):
                    with open(path, encoding='utf-8') as log:
                        contents['LOG'] = log.read().replace(folder, 'X')
                elif zipfile.is_zipfile(path):
                    with zipfile.ZipFile(path) as z:
                        contents[name] = [(i, z.read(i)) for i in z.namelist()]
                else:
                    with open(path, 'rb') as data:
                        contents[name] = data.read()
        return contents

    def run_one_at_a_time_and_at_once(self, *args):
        """Run the program with args on two copies of the books: without -j
        and with -j 2. Return both (stdout, stderr, files of the folder),
        with the name of the folder replaced by X."""
        results = []
        for name, jobs in (('one', []), ('two', ['-j', '2'])):
            folder = os.path.join(self.dir, name)
            shutil.copytree(self.dir, folder,
                            ignore=shutil.ignore_patterns('one', 'two'))
            result = self.run_eqt(*(list(args) + jobs + [folder]))
            self.assertEqual(result.returncode, 0, result.stderr)
            results.append((result.stdout.replace(folder, 'X'),
                            result.stderr.replace(folder, 'X'),
                            self.folder_contents(folder)))
        return results

    def test_jobs_fix_same_as_one_at_a_time(self):
        self.make_full_epub('y.epub', 'Tytuł', 'Autor')
        self.make_full_epub('z.epub', 'Inny', 'Ktoś')
        self.make_epub('w.epub', 'Bez rozdziałów', 'Ktoś')
        # 0 w.epub, 1 y.epub, 2 z.epub, 3 a/x.epub, 4 b/x.epub
        for args in (['-e', '-t', '-l'], ['-e', '-t', '-v'],
                     ['-i', '0,2', '-n', '-e', '-t']):
            one, two = self.run_one_at_a_time_and_at_once(*args)
            self.assertEqual(one, two, args)
            if args[0] == '-e':
                self.assertIn('* Files finished with PROBLEMS (5 of 5):',
                              one[0])
                self.assertIn(os.path.join('MOH', 'y_moh.epub'), one[2])
            shutil.rmtree(os.path.join(self.dir, 'one'))
            shutil.rmtree(os.path.join(self.dir, 'two'))
        self.assertIn(os.path.join('MOH', 'Ktoś - Inny_moh.epub'), one[2])

    def fixed_chapter(self, folder, name):
        with zipfile.ZipFile(os.path.join(folder, 'MOH',
                                          name + '_moh.epub')) as z:
            return z.read('c1.xhtml').decode('utf-8').replace('\u00ad', '-')

    def test_hyphen_min(self):
        self.make_full_epub('y.epub', 'Tytuł', 'Autor',
                            'Tylko sobie kolorowa.')
        for args, text, log in (
                ([], 'Tyl-ko so-bie ko-lo-ro-wa.', False),
                (['--hyphen-min', '2/2'], 'Tyl-ko so-bie ko-lo-ro-wa.',
                 False),
                (['--hyphen-min', '2/3'], 'Tylko so-bie ko-lo-rowa.', True),
                (['--hyphen-min', '3/3'], 'Tylko sobie kolo-rowa.', True),
                (['--hyphen-min', '5/5', '-j', '2'], 'Tylko sobie kolorowa.',
                 True)):
            result = self.run_eqt('-e', '-f', '-v', *(args + [self.dir]))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(text, self.fixed_chapter(self.dir, 'y'), args)
            if log:
                self.assertIn('* Hyphenation minimum: ' + args[1],
                              result.stdout)
            else:
                self.assertNotIn('* Hyphenation minimum', result.stdout)

    def test_hyphen_min_wrong(self):
        for value in ('1/3', '2/6', '2-3', '3', 'x'):
            result = self.run_eqt('-e', '--hyphen-min', value, self.dir)
            self.assertEqual(result.returncode, 2, value)
            self.assertIn('"%s" is not two numbers from 2 to 5' % value,
                          result.stderr)
            self.assertFalse(os.path.exists(os.path.join(self.dir, 'MOH')))

    def test_hyphen_min_ignored(self):
        result = self.run_eqt('-n', '--hyphen-min', '2/3', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('! WARNING! --hyphen-min was ignored because it works '
                      'only with -e.', result.stdout)
        self.make_full_epub('y.epub', 'Tytuł', 'Autor', 'Tylko sobie.')
        result = self.run_eqt('-e', '-s', '--hyphen-min', '3/3', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('! WARNING! --hyphen-min was ignored because the books '
                      'are not hyphenated (-s).', result.stdout)
        self.assertIn('Tylko sobie.', self.fixed_chapter(self.dir, 'y'))

    def test_jobs_without_number_before_directory(self):
        result = self.run_eqt('-ej', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('* Files finished with PROBLEMS (2 of 2):',
                      result.stdout)

    def test_jobs_ignored_without_fix_or_epubcheck(self):
        result = self.run_eqt('-n', '-j', '2', self.dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('! WARNING! -j was ignored because it works only with '
                      '-e or -p.', result.stdout)

    def test_jobs_zero(self):
        result = self.run_eqt('-e', '-j', '0', self.dir)
        self.assertEqual(result.returncode, 2)
        self.assertIn('N must be at least 1', result.stderr)

    @unittest.skipIf(sys.platform == 'win32', 'the fake java is a script')
    def test_jobs_epubcheck_same_as_one_at_a_time(self):
        """-p with a fake java (see fake_epubcheck_tools)."""
        tools = fake_epubcheck_tools(self)
        self.make_epub('bad.epub', 'T', 'A')
        self.make_epub('y.epub', 'T', 'A')
        env = dict(os.environ, PATH=tools + os.pathsep + os.environ['PATH'])
        run_eqt = self.run_eqt
        self.run_eqt = lambda *args: subprocess.run(
            [sys.executable, REPO, '--tools', tools] + list(args),
            capture_output=True, text=True, cwd=self.dir, env=env)
        try:
            one, two = self.run_one_at_a_time_and_at_once('-p', '-v')
        finally:
            self.run_eqt = run_eqt
        self.assertEqual(one, two)
        self.assertIn('bad.epub: PROBLEMS FOUND (2, 1 not known - check it)'
                      '...\nDetails:\nERROR(RSC-001): X%sbad.epub' % os.sep,
                      one[0])
        # a message already analysed: its explanation under it
        self.assertIn('role\" not allowed here\n  = known: an EPUB 3 mark',
                      one[0])
        self.assertIn('y.epub: OK!', one[0])
        with open(os.path.join(tools, 'java-args.txt')) as f:
            calls = f.read().splitlines()
        # -version, then 4 books one at a time, -version, 4 books at once
        self.assertEqual(len(calls), 10)
        self.assertEqual(len([c for c in calls
                              if '-XX:+UseSerialGC' in c]), 4)
        self.assertNotIn('-XX:+UseSerialGC', ' '.join(calls[:5]))

    def test_missing_directory(self):
        result = self.run_eqt('-q')
        self.assertEqual(result.returncode, 2)
        self.assertIn('required: directory', result.stderr)
        self.assertNotIn('[directory]', result.stderr)


@unittest.skipIf(sys.platform == 'win32', 'needs a pseudo-terminal')
class TerminalColorsTest(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='eqt-test-')

    def tearDown(self):
        shutil.rmtree(self.dir)

    def run_in_terminal(self, *args, path=None):
        import pty
        master, slave = pty.openpty()
        env = dict(os.environ, TERM='xterm')
        if path:
            env['PATH'] = path + os.pathsep + env['PATH']
        env.pop('NO_COLOR', None)
        proc = subprocess.Popen([sys.executable, REPO] + list(args),
                                stdout=slave, stderr=slave, cwd=self.dir,
                                env=env)
        os.close(slave)
        out = b''
        while True:
            try:
                data = os.read(master, 4096)
            except OSError:         # Linux: the program has ended
                break
            if not data:
                break
            out += data
        os.close(master)
        proc.wait()
        return out.decode('utf-8', 'replace').replace('\r\n', '\n')

    def test_css_warnings_grey(self):
        with zipfile.ZipFile(os.path.join(self.dir, 'b.epub'), 'w') as z:
            z.writestr('mimetype', 'application/epub+zip')
            z.writestr(
                'META-INF/container.xml',
                '<?xml version="1.0"?><container version="1.0" xmlns="urn:'
                'oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                '<rootfile full-path="content.opf" media-type="application/'
                'oebps-package+xml"/></rootfiles></container>')
            z.writestr(
                'content.opf',
                '<?xml version="1.0"?><package xmlns="http://www.idpf.org/'
                '2007/opf" version="2.0" unique-identifier="id"><metadata '
                'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>T'
                '</dc:title><dc:identifier id="id">x</dc:identifier>'
                '<dc:language>en</dc:language></metadata><manifest><item '
                'id="c" href="c.xhtml" media-type="application/xhtml+xml"/>'
                '<item id="s" href="s.css" media-type="text/css"/>'
                '</manifest><spine><itemref idref="c"/></spine></package>')
            z.writestr('c.xhtml', '<?xml version="1.0"?><html xmlns="http://'
                       'www.w3.org/1999/xhtml"><head><title>t</title></head>'
                       '<body><p>Text.</p></body></html>')
            z.writestr('s.css', 'p { position: fixed }\np { colr: red }\n')
        out = self.run_in_terminal('-q', '-v', self.dir)
        self.assertIn('\033[90m* CSS WARNING! Problem in "s.css" (line 1)',
                      out)
        self.assertIn('\033[31m* CSS ERROR! Problem in "s.css" (line 2)', out)
        self.assertIn('\033[33m* HTML cover is NOT defined.', out)

    @unittest.skipIf(sys.platform == 'win32', 'the fake java is a script')
    def test_known_epubcheck_messages_yellow(self):
        tools = fake_epubcheck_tools(self)
        for name in ('bad.epub', 'known.epub'):
            with zipfile.ZipFile(os.path.join(self.dir, name), 'w') as z:
                z.writestr('mimetype', 'application/epub+zip')
        out = self.run_in_terminal('--tools', tools, '-p', self.dir,
                                   path=tools)
        red, yellow = '\033[31m', '\033[33m'
        self.assertIn(red + 'bad.epub: PROBLEMS FOUND (2, 1 not known', out)
        self.assertIn(red + 'ERROR(RSC-001): ', out)
        self.assertIn(yellow + 'known.epub: PROBLEMS FOUND (1, all known '
                      'and harmless)...', out)
        # the known message is yellow also in a book with unknown ones
        self.assertEqual(out.count(yellow + 'ERROR(RSC-005): '), 2)
        self.assertNotIn(red + 'ERROR(RSC-005): ', out)


if __name__ == '__main__':
    unittest.main()
