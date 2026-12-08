#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#
"""Regression check for epubQTools: process the same books with two
versions of the program and compare what they produce.

  run      process the books with the old and the new version, several
           books at a time, then compare the results
  compare  compare the results of a run again (e.g. with --ignore)

Examples:
  python3 tools/regression.py run --old v1.2.1 --scan ~/Books --work W
  python3 tools/regression.py run --old HEAD --books list.txt --work W -j 8
  python3 tools/regression.py compare W --ignore '<span id="eqt_page_\\d+"/>'

--old and --new take a git revision (tag, branch, commit), a directory
with the program, or the word "worktree": this repository as it is now,
with uncommitted changes (the default of --new). Both versions are copied
into W/src-old and W/src-new first, so the repository can be edited while
the books are being processed.

Every book is processed in its own directory, W/old/N and W/new/N (N =
line number in W/books.txt), with "python -I -B <version> <args> ." (args
default: "-l -e"). An interrupted run continues with --resume.

The comparison does not look at the .epub files as a whole (a zip keeps the
time each file was packed), but at every file inside them, byte by byte,
and at the messages of the program (out.txt and eQT-*.log), with dates,
temporary directories and source line numbers taken out.
"""

import argparse
import concurrent.futures
import difflib
import glob
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SIDES = ('old', 'new')
WORKTREE = 'worktree'
DEFAULT_ARGS = '-l -e'
# output directories of epubQTools: books there are results, not sources
SKIP_DIRS = {'MOH', 'TS2K', '__pycache__'}
OWN_FILES = {'out.txt', 'rc.txt'}
ZIP_EXT = ('.epub', '.zip')

TIMESTAMP = re.compile(
    r'\d{4}-?\d\d-?\d\d[ T_]?\d\d:?\d\d:?\d\d(?:[.,]\d+)?')
TEMP_DIR = re.compile(r'[^\s\'"]*(?:epubQTools|quiris)-tmp-[\w-]+')
SOURCE_LINE = re.compile(r'File "(?:[^"]*/)?([^"/]*)", line \d+')


# ---------------------------------------------------------------- books

def scan(dirs, exclude=()):
    """Paths of the .epub files under dirs, without results of epubQTools
    (*_moh.epub, MOH/, TS2K/), hidden directories and paths matching one
    of the exclude regular expressions."""
    exclude = [re.compile(e) for e in exclude]
    for top in dirs:
        for root, ds, fs in os.walk(top):
            ds[:] = sorted(
                d for d in ds
                if d not in SKIP_DIRS and not d.startswith('.') and
                not any(e.search(os.path.join(root, d)) for e in exclude))
            for f in sorted(fs):
                path = os.path.join(root, f)
                if (f.lower().endswith('.epub') and not f.startswith('.')
                        and not f.endswith('_moh.epub')
                        and not any(e.search(path) for e in exclude)):
                    yield path


def file_hash(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def unique_books(paths):
    """Absolute paths, each content once (the first path wins)."""
    seen, books = set(), []
    for path in paths:
        h = file_hash(path)
        if h not in seen:
            seen.add(h)
            books.append(os.path.abspath(path))
    return books


def read_list(path):
    with open(path, encoding='utf-8') as f:
        return [line.rstrip('\n') for line in f
                if line.strip() and not line.startswith('#')]


# -------------------------------------------------------------- versions

def git(*args):
    return subprocess.run(('git',) + args, cwd=REPO, check=True,
                          stdout=subprocess.PIPE).stdout


def make_source(spec, dest):
    """Copy the version of the program named by spec into dest and return
    a description of it."""
    if spec == WORKTREE:
        os.makedirs(dest)
        names = git('ls-files', '-z', '-c', '-o', '--exclude-standard')
        for name in filter(None, names.split(b'\0')):
            name = os.fsdecode(name)
            src = os.path.join(REPO, name)
            if os.path.isfile(src):     # a tracked file may be deleted
                os.makedirs(os.path.dirname(os.path.join(dest, name)),
                            exist_ok=True)
                shutil.copy2(src, os.path.join(dest, name))
        head = git('rev-parse', 'HEAD').decode().strip()
        dirty = git('status', '--porcelain', '--untracked-files=no').strip()
        return 'working tree at %s%s' % (
            head[:12], ' + uncommitted changes' if dirty else '')
    if os.path.isdir(spec):
        shutil.copytree(spec, dest, ignore=shutil.ignore_patterns(
            '__pycache__', '*.pyc', '.git'))
        return 'directory %s' % os.path.abspath(spec)
    sha = git('rev-parse', '--verify', spec + '^{commit}').decode().strip()
    os.makedirs(dest)
    with tarfile.open(fileobj=io.BytesIO(
            git('archive', '--format=tar', sha))) as t:
        if hasattr(tarfile, 'data_filter'):
            t.extractall(dest, filter='data')
        else:
            t.extractall(dest)
    return '%s (%s)' % (spec, sha[:12])


# ------------------------------------------------------------------- run

def process(work, side, nr, book, python, args, timeout):
    """Process one book with one version; rc.txt is written last, so a
    directory without it is an interrupted job."""
    d = os.path.join(work, side, str(nr))
    if os.path.exists(os.path.join(d, 'rc.txt')):
        return
    if os.path.isdir(d):
        shutil.rmtree(d)
    os.makedirs(d)
    copy = os.path.join(d, os.path.basename(book))
    shutil.copyfile(book, copy)
    with open(os.path.join(d, 'out.txt'), 'wb') as out:
        try:
            rc = subprocess.run(
                [python, '-I', '-B', os.path.join(work, 'src-' + side)] +
                args + ['.'], cwd=d, stdout=out, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, timeout=timeout
            ).returncode
        except subprocess.TimeoutExpired:
            rc = 'timeout'
    # with -n the copy may have a new name by now: it stays, to compare it
    if os.path.exists(copy):
        os.remove(copy)
    with open(os.path.join(d, 'rc.txt'), 'w') as f:
        f.write('%s\n' % rc)


def process_book(work, nr, book, python, args, timeout):
    for side in SIDES:
        process(work, side, nr, book, python, args, timeout)


def cmd_run(o):
    work = os.path.abspath(o.work)
    meta_path = os.path.join(work, 'meta.json')
    if o.resume:
        with open(meta_path, encoding='utf-8') as f:
            meta = json.load(f)
        books = read_list(os.path.join(work, 'books.txt'))
    else:
        if not (o.books or o.scan):
            sys.exit('give --books FILE or --scan DIR (or --resume)')
        if os.path.exists(work) and os.listdir(work):
            sys.exit('%s is not empty (continue a run with --resume)' % work)
        paths = read_list(o.books) if o.books else []
        paths += list(scan(o.scan, o.exclude))
        missing = [p for p in paths if not os.path.isfile(p)]
        for p in missing:
            print('missing, skipped: %s' % p, file=sys.stderr)
        books = unique_books(p for p in paths if os.path.isfile(p))
        if not books:
            sys.exit('no books')
        os.makedirs(work, exist_ok=True)
        with open(os.path.join(work, 'books.txt'), 'w',
                  encoding='utf-8') as f:
            f.writelines(b + '\n' for b in books)
        meta = {'args': o.args, 'python': os.path.abspath(o.python),
                'timeout': o.timeout,
                'started': time.strftime('%Y-%m-%d %H:%M:%S')}
        for side, spec in zip(SIDES, (o.old, o.new)):
            meta[side] = make_source(spec, os.path.join(work, 'src-' + side))
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(meta, f, indent=1, ensure_ascii=False)
    print('old: %s\nnew: %s\nbooks: %d, %d at a time'
          % (meta['old'], meta['new'], len(books), o.jobs), file=sys.stderr)
    args = shlex.split(meta['args'])
    start, done, step = time.time(), 0, max(1, len(books) // 20)
    with concurrent.futures.ThreadPoolExecutor(o.jobs) as pool:
        jobs = [pool.submit(process_book, work, nr, book, meta['python'],
                            args, meta['timeout'])
                for nr, book in enumerate(books, 1)]
        try:
            for job in concurrent.futures.as_completed(jobs):
                job.result()
                done += 1
                if done % step == 0 or done == len(books):
                    print('%d/%d books, %d s' % (
                        done, len(books), time.time() - start),
                        file=sys.stderr)
        except KeyboardInterrupt:
            for job in jobs:
                job.cancel()
            sys.exit('interrupted: continue with --resume')
    return report(work, o.ignore, o.show)


# --------------------------------------------------------------- compare

def normalize_log(text, work):
    """Messages without what differs from run to run: dates, temporary
    directories, the paths of the run, and in tracebacks the directories
    of the source files and the line numbers."""
    text = TIMESTAMP.sub('<time>', text)
    text = TEMP_DIR.sub('<tmp>', text)
    text = re.sub(re.escape(work) + r'/src-(?:old|new)', '<src>', text)
    text = re.sub(re.escape(work) + r'/(?:old|new)/\d+', '<dir>', text)
    return SOURCE_LINE.sub(r'File "\1", line N', text)


def read_log(d, work):
    parts = []
    for name in ['out.txt'] + sorted(
            os.path.basename(p) for p in glob.glob(d + '/eQT-*.log')):
        path = os.path.join(d, name)
        if os.path.isfile(path):
            with open(path, encoding='utf-8', errors='replace') as f:
                parts.append(f.read())
    return normalize_log(''.join(parts), work)


def output_files(d):
    """Relative paths of what the program produced in a book directory."""
    found = []
    for root, ds, fs in os.walk(d):
        ds.sort()
        for f in sorted(fs):
            rel = os.path.relpath(os.path.join(root, f), d)
            if rel in OWN_FILES or re.match(r'eQT-.*\.log$', rel):
                continue
            found.append(rel.replace(os.sep, '/'))
    return found


def first_difference(a, b, width=70):
    """Where two texts (or byte strings) first differ, with a bit of each
    around it."""
    k = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y),
             min(len(a), len(b)))
    lo = max(0, k - width // 2)
    return k, a[lo:k + width // 2], b[lo:k + width // 2]


def compare_data(a, b, ignores):
    """None when equal (after the ignore patterns), else a description of
    the first difference."""
    if a == b:
        return None
    try:
        a, b = a.decode('utf-8'), b.decode('utf-8')
    except UnicodeDecodeError:
        return 'binary, %d / %d bytes' % (len(a), len(b))
    for pattern in ignores:
        a, b = pattern.sub('', a), pattern.sub('', b)
    if a == b:
        return None
    k, x, y = first_difference(a, b)
    return 'at %d\n        old: %r\n        new: %r' % (k, x, y)


def compare_book(work, nr, ignores):
    """(category, differences in files, differences in messages) for one
    book."""
    o, n = (os.path.join(work, side, str(nr)) for side in SIDES)
    if not all(os.path.exists(os.path.join(d, 'rc.txt')) for d in (o, n)):
        return 'not processed', [], []
    rc = [open(os.path.join(d, 'rc.txt')).read().strip() for d in (o, n)]
    logs = [read_log(d, work) for d in (o, n)]
    for pattern in ignores:
        logs = [pattern.sub('', log) for log in logs]
    log_diff = list(difflib.unified_diff(
        logs[0].splitlines(), logs[1].splitlines(), n=0, lineterm=''))[2:]
    files = [output_files(d) for d in (o, n)]
    if rc[0] != rc[1] or bool(files[0]) != bool(files[1]):
        return 'DIFFERENT RESULT', ['exit code %s / %s, files: %s / %s' % (
            rc[0], rc[1], files[0] or '-', files[1] or '-')], log_diff
    if not files[0]:
        cat = ('without output in both, same messages' if not log_diff
               else 'without output in both, DIFFERENT MESSAGES')
        return cat, [], log_diff
    if files[0] != files[1]:
        return 'DIFFERENT FILES', ['%s / %s' % tuple(files)], log_diff
    details = []
    for rel in files[0]:
        a, b = (os.path.join(d, rel) for d in (o, n))
        if rel.lower().endswith(ZIP_EXT):
            try:
                za, zb = zipfile.ZipFile(a), zipfile.ZipFile(b)
            except zipfile.BadZipFile:
                za = zb = None
            if za and zb:
                with za, zb:
                    if za.namelist() != zb.namelist():
                        details.append('%s: different files inside' % rel)
                        continue
                    for name in za.namelist():
                        diff = compare_data(za.read(name), zb.read(name),
                                            ignores)
                        if diff:
                            details.append('%s: %s %s' % (rel, name, diff))
                continue
        with open(a, 'rb') as fa, open(b, 'rb') as fb:
            diff = compare_data(fa.read(), fb.read(), ignores)
        if diff:
            details.append('%s %s' % (rel, diff))
    if details:
        return 'DIFFERENT CONTENT', details, log_diff
    if log_diff:
        return 'same output, DIFFERENT MESSAGES', [], log_diff
    return 'same', [], []


QUIET = ('same', 'without output in both, same messages')


def report(work, ignore=(), show=3):
    """Print the comparison (also saved as WORK/report.txt); exit code 1
    when some book came out different."""
    work = os.path.abspath(work)
    ignores = [re.compile(p) for p in ignore]
    books = read_list(os.path.join(work, 'books.txt'))
    meta = {}
    if os.path.exists(os.path.join(work, 'meta.json')):
        with open(os.path.join(work, 'meta.json'), encoding='utf-8') as f:
            meta = json.load(f)
    counts, lines = {}, []
    for nr, book in enumerate(books, 1):
        cat, diffs, log_diff = compare_book(work, nr, ignores)
        counts[cat] = counts.get(cat, 0) + 1
        if cat in QUIET:
            continue
        lines.append('\n%s  #%d  %s' % (cat, nr, book))
        lines += ['    ' + d for d in diffs[:show]]
        if len(diffs) > show:
            lines.append('    ... and %d more' % (len(diffs) - show))
        if log_diff:
            lines.append('    messages (- old, + new):')
            lines += ['      ' + d for d in log_diff[:4 * show]]
            if len(log_diff) > 4 * show:
                lines.append('      ... and %d more lines'
                             % (len(log_diff) - 4 * show))
    head = ['Regression: %s' % work]
    head += ['%s: %s' % (k, meta[k]) for k in ('old', 'new', 'args')
             if k in meta]
    head += ['ignored: %s' % p for p in ignore]
    head += ['books: %d' % len(books), '']
    head += ['%5d  %s' % (v, k) for k, v in sorted(
        counts.items(), key=lambda kv: (kv[0] not in QUIET, kv[0]))]
    text = '\n'.join(head + lines) + '\n'
    with open(os.path.join(work, 'report.txt'), 'w', encoding='utf-8') as f:
        f.write(text)
    sys.stdout.write(text)
    return 0 if all(k in QUIET for k in counts) else 1


def cmd_compare(o):
    return report(o.work, o.ignore, o.show)


# ------------------------------------------------------------------ main

def main(argv=None):
    doc = __doc__ or ''  # None under python -OO (e.g. calibre-debug)
    p = argparse.ArgumentParser(
        description=doc.split('\n\n')[0],
        epilog='\n\n'.join(doc.split('\n\n')[1:]),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='command', required=True)
    r = sub.add_parser('run', help='process the books with both versions')
    r.add_argument('--work', required=True, metavar='DIR',
                   help='working directory (new or empty)')
    r.add_argument('--old', default='HEAD', metavar='REV|DIR',
                   help='old version (default: HEAD)')
    r.add_argument('--new', default=WORKTREE, metavar='REV|DIR',
                   help='new version (default: worktree)')
    r.add_argument('--books', metavar='FILE',
                   help='list of books, one path per line')
    r.add_argument('--scan', action='append', default=[], metavar='DIR',
                   help='take every .epub under DIR (repeatable)')
    r.add_argument('--exclude', action='append', default=[],
                   metavar='REGEX', help='skip paths matching REGEX in '
                   '--scan (repeatable)')
    r.add_argument('--args', default=DEFAULT_ARGS,
                   help='options for epubQTools (default: "%(default)s")')
    r.add_argument('-j', '--jobs', type=int, default=os.cpu_count() or 4,
                   help='books at a time (default: %(default)s)')
    r.add_argument('--timeout', type=int, default=600, metavar='SECONDS',
                   help='per book and version (default: %(default)s)')
    r.add_argument('--python', default=sys.executable,
                   help='Python that runs epubQTools (default: this one)')
    r.add_argument('--resume', action='store_true',
                   help='continue an interrupted run in --work')
    c = sub.add_parser('compare', help='compare the results of a run')
    c.add_argument('work', metavar='DIR')
    for x in (r, c):
        x.add_argument('--ignore', action='append', default=[],
                       metavar='REGEX', help='remove REGEX from the text '
                       'of both versions before comparing (repeatable)')
        x.add_argument('--show', type=int, default=3, metavar='N',
                       help='differences shown per book (default: 3)')
    o = p.parse_args(argv)
    return cmd_run(o) if o.command == 'run' else cmd_compare(o)


if __name__ == '__main__':
    sys.exit(main())
