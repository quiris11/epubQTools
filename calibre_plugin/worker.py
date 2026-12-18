# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#

"""Fixing the books in a calibre worker process (job 'arbitrary_n'), so
calibre does not stop responding and every job starts with a fresh state of
the modules of lib. Only basic types go in and out of the process."""

import io
import os
import sys
from contextlib import redirect_stderr, redirect_stdout


def add_dependencies(plugin_path):
    """Make the libraries bundled in the plugin (deps/ in the zip, e.g.
    tinycss2 and cssselect missing in calibre) importable."""
    deps = os.path.join(plugin_path, 'deps')
    if deps not in sys.path:
        sys.path.append(deps)


def fix_books(plugin_path, books, settings, notification=lambda x, y: y):
    """Fix every (book_id, path, title, pages) of books with qfix (pages:
    number of pages for the page list or None). The fixed file is written
    to the MOH folder next to the copy; with the setting make_kfx its KFX
    is made next to it (see kfx.py). Return a list of dicts: id, title,
    fixed (path of the fixed file or None), problems (the book finished
    with PROBLEMS), log (all messages of qfix and KFX Output), kfx (path
    of the KFX file or None), kfx_problem (why the KFX was not made: None
    or one of kfx.FAILED, kfx.NO_KINDLE_PREVIEWER, kfx.NOT_TRIED)."""
    add_dependencies(plugin_path)
    from . import kfx
    from .lib import epubqfix
    from .options import qfix_options, with_defaults
    settings = with_defaults(settings)
    options = qfix_options(settings)
    make_kfx = settings['make_kfx']
    if make_kfx:
        languages, fixups = kfx.kindle_languages()
    no_previewer = False
    steps = len(books) * (2 if make_kfx else 1)
    results = []
    for nr, (book_id, path, title, pages) in enumerate(books):
        step = nr * (2 if make_kfx else 1)
        notification(step / steps, title)
        root, name = os.path.split(path)
        moh_dir = os.path.join(root, 'MOH')
        fixed = os.path.join(moh_dir, os.path.splitext(name)[0] + '_moh.epub')
        before = len(epubqfix.problem_files)
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            epubqfix.qfix(root, name, moh_dir, **dict(options, pages=pages))
        result = {
            'id': book_id,
            'title': title,
            'fixed': fixed if os.path.isfile(fixed) else None,
            'problems': len(epubqfix.problem_files) > before,
            'log': out.getvalue(),
            'kfx': None,
            'kfx_problem': None,
        }
        results.append(result)
        if not (make_kfx and result['fixed']):
            continue
        if no_previewer:
            result['kfx_problem'] = kfx.NOT_TRIED
            continue
        notification((step + 1) / steps, 'KFX: ' + title)
        problem, log = make_book_kfx(kfx, fixed, settings['hyphenate'],
                                     languages, fixups)
        result['log'] += '\n--- KFX Output ---\n' + log
        if problem:
            result['kfx_problem'] = problem
            no_previewer = problem == kfx.NO_KINDLE_PREVIEWER
        else:
            result['kfx'] = os.path.splitext(fixed)[0] + '.kfx'
    notification(1.0, '')
    return results


def make_book_kfx(kfx, fixed, hyphenate, languages, fixups):
    """Make the KFX next to the fixed EPUB (same name, .kfx) from its copy
    for KFX Output. Return (problem, log) of kfx.run_kfx_output()."""
    base = os.path.splitext(fixed)[0]
    try:
        english = kfx.text_in_english(kfx.book_language(fixed), hyphenate,
                                      languages, fixups)
        copy = base + '_kfx.epub'
        kfx.copy_for_kfx(fixed, copy, english)
    except Exception as e:
        return kfx.FAILED, 'ERROR: the EPUB cannot be read: %s\n' % e
    note = ('The text of the copy for KFX is marked as English (<body '
            'lang="en">), so that Kindle hyphenates it.\n' if english
            else '')
    problem, log = kfx.run_kfx_output(copy, base + '.kfx')
    return problem, note + log
