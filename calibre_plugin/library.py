# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#

"""Work with the calibre library (db.new_api), without the GUI.

The fixed book becomes the EPUB format and the original is kept as a data
file of the book (ORIGINAL_FILE), not as the ORIGINAL_EPUB format: when
a book has ORIGINAL_EPUB, calibre converts from it (e.g. to MOBI), so the
fixes would be lost. The original is the oldest version of the book the
plugin finds: ORIGINAL_EPUB (calibre keeps there the EPUB from before its
last conversion or polishing) or else the EPUB. It is saved only once.

The plugin remembers the fingerprint (FINGERPRINT_FILE) of the EPUB it
saved. A second run fixes the book again from what the first one was
fixed from, not from the already fixed EPUB, unless the EPUB was changed
in calibre since (a conversion, polishing, the editor): then the changed
EPUB is fixed and kept as BEFORE_FIX_FILE, the file the next runs fix
from and "Undo the epubQTools fix" restores. "Restore the original"
restores ORIGINAL_FILE, without the changes made in calibre. Books fixed
by a plugin without fingerprints are fixed from ORIGINAL_FILE, unless
they have ORIGINAL_EPUB again (converted since)."""

import hashlib
import os
import re
import shutil

ORIGINAL = 'ORIGINAL_EPUB'
ORIGINAL_FILE = 'data/epubQTools original.epub'
BEFORE_FIX_FILE = 'data/epubQTools before fix.epub'
FINGERPRINT_FILE = 'data/epubQTools fixed.sha256'
# the sentence the LubimyCzytac metadata plugin appends to the description
# of the book: "Książka ma 152 strony." or, in its simplified form,
# "Liczba stron w książce: 152"
DESCRIPTION_PAGES_RE = re.compile(
    r'Książka\s+ma\s+(\d+)\s+stron|Liczba\s+stron\s+w\s+książce:\s*(\d+)')


def description_pages(comments):
    """Number of pages of the printed book from the description (the last
    sentence of the LubimyCzytac plugin), or None."""
    found = DESCRIPTION_PAGES_RE.findall(comments or '')
    if not found:
        return None
    pages = int(found[-1][0] or found[-1][1])
    return pages or None


def has_extra_file(db, book_id, relpath):
    return any(f.relpath == relpath for f in db.list_extra_files(book_id))


def has_original_file(db, book_id):
    return has_extra_file(db, book_id, ORIGINAL_FILE)


def has_original(db, book_id):
    """True if the book has a saved original (data file or ORIGINAL_EPUB)."""
    return (db.has_id(book_id) and
            (has_original_file(db, book_id) or
             db.has_format(book_id, ORIGINAL)))


def has_before_fix(db, book_id):
    """True if the book has the EPUB from before the fix, other than the
    original (e.g. converted in calibre)."""
    return db.has_id(book_id) and has_extra_file(db, book_id, BEFORE_FIX_FILE)


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def saved_fingerprint(db, book_id, work_dir):
    """The fingerprint of the EPUB the plugin saved, or None."""
    if not has_extra_file(db, book_id, FINGERPRINT_FILE):
        return None
    path = os.path.join(work_dir, 'fingerprint')
    db.copy_extra_file_to(book_id, FINGERPRINT_FILE, path)
    with open(path, encoding='ascii', errors='replace') as f:
        return f.read().strip() or None


def plan_fix(db, book_id, book_dir, path):
    """Copy what the book is fixed from to path and the files to save with
    the fixed book to book_dir/keep. Return the plan for store_fixed:
    {relpath of a data file: path of its copy}, or None if the book has
    nothing to fix from."""
    has_epub = db.has_format(book_id, 'EPUB')
    has_orig_epub = db.has_format(book_id, ORIGINAL)
    keep_dir = os.path.join(book_dir, 'keep')
    os.makedirs(keep_dir, exist_ok=True)
    epub = os.path.join(keep_dir, 'epub.epub')
    if has_epub:
        db.copy_format_to(book_id, 'EPUB', epub)
    if not has_original_file(db, book_id):
        if not has_epub and not has_orig_epub:
            return None
        plan = {}
        original = os.path.join(keep_dir, 'original.epub')
        if has_orig_epub:
            db.copy_format_to(book_id, ORIGINAL, original)
        else:
            os.replace(epub, original)
        plan[ORIGINAL_FILE] = original
        if has_epub and has_orig_epub and sha256(epub) != sha256(original):
            # converted or polished in calibre before the first fix
            plan[BEFORE_FIX_FILE] = epub
            source = epub
        else:
            source = original
    else:
        fingerprint = saved_fingerprint(db, book_id, keep_dir)
        if has_epub and (sha256(epub) != fingerprint
                         if fingerprint else has_orig_epub):
            # changed in calibre since the last fix
            plan = {BEFORE_FIX_FILE: epub}
            source = epub
        else:
            plan = {}
            source = os.path.join(keep_dir, 'source.epub')
            db.copy_extra_file_to(
                book_id, BEFORE_FIX_FILE if has_before_fix(db, book_id)
                else ORIGINAL_FILE, source)
    shutil.copyfile(source, path)
    return plan


def file_name(title, book_id):
    """Name of the copy of the book: the title (shown in the messages of
    qfix) without characters not allowed in file names."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', title or '').strip(' .')
    return (name[:100].strip(' .') or 'book %d' % book_id) + '.epub'


def copy_books(db, book_ids, work_dir, with_pages=False):
    """Copy what every book is fixed from to its own folder in work_dir.
    Return (books, skipped, plans): books - (book_id, path, title, pages)
    for qfix, pages - the number of pages from the description of the
    book (with_pages) or None, skipped - titles of the books without an
    EPUB, plans - {book_id: plan} for store_fixed."""
    books, skipped, plans = [], [], {}
    for book_id in book_ids:
        title = db.field_for('title', book_id)
        book_dir = os.path.join(work_dir, str(book_id))
        os.makedirs(book_dir, exist_ok=True)
        path = os.path.join(book_dir, file_name(title, book_id))
        plan = plan_fix(db, book_id, book_dir, path)
        if plan is None:
            shutil.rmtree(book_dir, ignore_errors=True)
            skipped.append(title)
            continue
        pages = (description_pages(db.field_for('comments', book_id))
                 if with_pages else None)
        books.append((book_id, path, title, pages))
        plans[book_id] = plan
    return books, skipped, plans


def store_fixed(db, book_id, fixed_path, plan):
    """Make the fixed file the EPUB of the book and save the data files of
    the plan (plan_fix) and the fingerprint of the fixed file. ORIGINAL_EPUB
    is removed, so that calibre converts the fixed EPUB. False if the book
    is gone (e.g. removed while the job was running)."""
    if not db.has_id(book_id):
        return False
    files = dict(plan)
    fingerprint = fixed_path + '.sha256'
    with open(fingerprint, 'w', encoding='ascii') as f:
        f.write(sha256(fixed_path) + '\n')
    files[FINGERPRINT_FILE] = fingerprint
    added = db.add_extra_files(book_id, files)
    if not all(added.get(relpath) for relpath in files):
        return False
    if db.has_format(book_id, ORIGINAL):
        db.remove_formats({book_id: (ORIGINAL,)})
    # no import hooks (e.g. other plugins), the file is not a new import
    return db.add_format(book_id, 'EPUB', fixed_path, run_hooks=False)


def store_kfx(db, book_id, kfx_path):
    """Make kfx_path the KFX format of the book (an older KFX is replaced)
    and write the metadata of the library (title, authors, cover…) into
    it, with the KFX metadata writer of KFX Output: KFX Output takes them
    from the EPUB, which calibre does not update when they are changed in
    the library. Return (saved, errors): errors - messages of writing the
    metadata (the KFX is saved anyway). saved is False if the book is
    gone."""
    if not db.has_id(book_id):
        return False, []
    if not db.add_format(book_id, 'KFX', kfx_path, run_hooks=False):
        return False, []
    errors = []

    def report_error(mi, fmt, tb):
        errors.append(tb)
    db.embed_metadata((book_id,), only_fmts=('KFX',),
                      report_error=report_error)
    return True, errors


def remove_data_files(db, book_id, relpaths):
    """Remove the data files of the book: only in calibre 8.0 and newer,
    which can remove data files (in older ones the fingerprint stays and
    does not match the restored EPUB, so the next fix starts from it)."""
    relpaths = tuple(r for r in relpaths if has_extra_file(db, book_id, r))
    if relpaths and hasattr(db, 'remove_extra_files'):
        db.remove_extra_files(book_id, relpaths)


def restore_data_file(db, book_id, relpath, work_dir):
    path = os.path.join(work_dir, '%d.epub' % book_id)
    db.copy_extra_file_to(book_id, relpath, path)
    return db.add_format(book_id, 'EPUB', path, run_hooks=False)


def restore_original(db, book_id, work_dir):
    """Replace the EPUB with the saved original; the original, the EPUB
    from before the fix and the fingerprint are removed (remove_data_files).
    False if the book has no saved original."""
    if not db.has_id(book_id):
        return False
    if has_original_file(db, book_id):
        if not restore_data_file(db, book_id, ORIGINAL_FILE, work_dir):
            return False
        remove_data_files(db, book_id, (ORIGINAL_FILE, BEFORE_FIX_FILE,
                                        FINGERPRINT_FILE))
        return True
    if db.has_format(book_id, ORIGINAL):
        return bool(db.restore_original_format(book_id, ORIGINAL))
    return False


UNDONE_TO_BEFORE_FIX = 'before fix'
UNDONE_TO_ORIGINAL = 'original'


def undo_fix(db, book_id, work_dir):
    """Replace the EPUB with the EPUB from before the fix (the original
    stays) or, if the book has none, with the original (restore_original).
    Return UNDONE_TO_BEFORE_FIX, UNDONE_TO_ORIGINAL or None if the book has
    nothing to restore. The fingerprint stays: it does not match the
    restored EPUB, so the next fix starts from it (without the fingerprint
    the book would be fixed from the original, like one fixed by an older
    plugin)."""
    if has_before_fix(db, book_id):
        if not restore_data_file(db, book_id, BEFORE_FIX_FILE, work_dir):
            return None
        remove_data_files(db, book_id, (BEFORE_FIX_FILE,))
        return UNDONE_TO_BEFORE_FIX
    if restore_original(db, book_id, work_dir):
        return UNDONE_TO_ORIGINAL
    return None


def copy_fixed_books(db, book_ids, dest_dir):
    """Copy the EPUB of the books fixed by epubQTools (with ORIGINAL_FILE)
    to dest_dir, every one named with its title only (Send to Kindle shows
    the file name). Return (paths, skipped): skipped - titles of the
    books not fixed by epubQTools or without an EPUB."""
    paths, skipped, used = [], [], set()
    for book_id in book_ids:
        if not db.has_id(book_id):
            continue
        title = db.field_for('title', book_id)
        if not (has_original_file(db, book_id) and
                db.has_format(book_id, 'EPUB')):
            skipped.append(title)
            continue
        name = file_name(title, book_id)
        base, number = name[:-len('.epub')], 2
        while name.lower() in used:
            name = '%s (%d).epub' % (base, number)
            number += 1
        used.add(name.lower())
        path = os.path.join(dest_dir, name)
        db.copy_format_to(book_id, 'EPUB', path)
        paths.append(path)
    return paths, skipped
