# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#

"""The KFX format of a fixed book, made with the KFX Output plugin (by
John Howell, it uses Amazon Kindle Previewer).

KFX Output is called the way of its command line (calibre-debug -r "KFX
Output" -- book.epub), on the fixed EPUB itself: a conversion by calibre
would remove the soft hyphens of the hyphenation (calibre's EPUB output
removes them from every book). Kindle hyphenates nothing in the text of a
language it has no hyphenation for (e.g. Polish), so for such a book
the copy given to KFX Output has <body xml:lang="en" lang="en"> on every
page, while the language of the book (dc:language) stays: Kindle then
hyphenates at the soft hyphens and still uses the dictionary and Wikipedia
of the language of the book (checked on a Kindle Paperwhite, 2026-12-04).

On Linux Kindle Previewer runs under Wine in a podman container prepared
by tools/prepare-kindle-previewer.sh. For KFX Output it looks like Wine
with Kindle Previewer installed: run_kfx_output() sets KP4_PATH,
WINEPREFIX and PATH (the stand-ins for wine64 and winepath) for the time of
the call, unless the user has set up Kindle Previewer for KFX Output in
another way.

Plain Python (calibre is imported only in kfx_output(), calibre_tweaks()
and run_kfx_output()), so it can be tested without calibre."""

import io
import os
import posixpath
import re
import sys
import zipfile
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from urllib.parse import unquote
from xml.etree import ElementTree

KFX_OUTPUT = 'KFX Output'

# languages Kindle Previewer 4 converts (KPR3_98_SUPPORTED_LANGUAGES and
# LANGUAGE_FIXUPS of KFX Output 2.23.0, kfxlib/original_source_epub.py):
# used when they cannot be read from the installed KFX Output
KINDLE_LANGUAGES = frozenset((
    'af', 'afr', 'ar', 'ara', 'br', 'bre', 'ca', 'cat', 'co', 'cos', 'cy',
    'cym', 'da', 'dan', 'de', 'deu', 'en', 'eng', 'es', 'eu', 'eus', 'fa',
    'fas', 'fi', 'fin', 'fr', 'fra', 'frp', 'frr', 'frs', 'fy', 'ga', 'gd',
    'gl', 'glg', 'gsw', 'gu', 'gv', 'he', 'heb', 'hi', 'is', 'isl', 'it',
    'ita', 'ja', 'kw', 'la', 'lat', 'lb', 'ml', 'mr', 'nb', 'nl', 'nld',
    'nn', 'nno', 'no', 'nor', 'pt', 'rm', 'ru', 'rus', 'sco', 'sv', 'sw',
    'ta', 'uk', 'ukr', 'zh', 'zh-hant', 'zho'))
LANGUAGE_FIXUPS = {
    'nob': 'nb', 'cor': 'kw', 'fry': 'fy', 'gle': 'ga', 'jpn': 'ja',
    'ltz': 'lb', 'glv': 'gv', 'por': 'pt', 'roh': 'rm', 'gla': 'gd',
    'spa': 'es', 'swe': 'sv', 'guj': 'gu', 'hin': 'hi', 'mal': 'ml',
    'mar': 'mr', 'tam': 'ta', 'bel': 'be', 'ben': 'bn', 'bos': 'bs',
    'bul': 'bg', 'mya': 'my', 'hrv': 'hr', 'ces': 'cs', 'est': 'et',
    'kat': 'ka', 'ell': 'el', 'heb': 'he', 'hun': 'hu', 'kor': 'ko',
    'lit': 'lt', 'mkd': 'mk', 'mlt': 'mt', 'fas': 'fa', 'pol': 'pl',
    'ron': 'ro', 'srp': 'sr', 'slk': 'sk', 'slv': 'sl', 'tha': 'th',
    'tur': 'tr', 'vie': 'vi', 'us': 'en', 'und': 'en'}

XHTML_TYPES = ('application/xhtml+xml', 'text/html')
CONTAINER_NS = '{urn:oasis:names:tc:opendocument:xmlns:container}'
OPF_NS = '{http://www.idpf.org/2007/opf}'
DC_NS = '{http://purl.org/dc/elements/1.1/}'

# the start tag of body with its attributes; the language attributes in it
BODY_RE = re.compile(
    r'<body((?:\s+[^\s=/>]+(?:\s*=\s*(?:"[^"]*"|\'[^\']*\'))?)*)\s*>')
LANG_ATTR_RE = re.compile(
    r'\s+(?:xml:)?lang\s*=\s*(?:"[^"]*"|\'[^\']*\')')

# a KFX Output message about an error ("ERROR: …", "EXCEPTION: …")
ERROR_RE = re.compile(r'^(?:ERROR|EXCEPTION): ', re.MULTILINE)
NO_PREVIEWER = 'Kindle Previewer was not found'

# why the KFX of a book was not made (results of the worker)
FAILED = 'failed'                   # KFX Output reported an error
NO_KINDLE_PREVIEWER = 'previewer'   # Kindle Previewer is not installed
NOT_TRIED = 'not tried'             # Kindle Previewer was not found for
#                                     an earlier book

# Kindle Previewer prepared on Linux by tools/prepare-kindle-previewer.sh:
# the folder (in the home folder) and the file written when it is finished
SETUP_SCRIPT = 'prepare-kindle-previewer.sh'
PREPARED_DIR = ('.local', 'share', 'epubQTools', 'kindle-previewer')
PREPARED_MARK = 'ready'
# calibre tweaks of KFX Output with the place of Kindle Previewer or Wine
KFX_OUTPUT_TWEAKS = ('kfx_output_previewer_path', 'kfx_output_wineprefix')


def kfx_output():
    """The KFX Output plugin installed and enabled in calibre, or None."""
    from calibre.customize.ui import find_plugin, is_disabled
    plugin = find_plugin(KFX_OUTPUT)
    if plugin is None or is_disabled(plugin):
        return None
    return plugin


def calibre_tweaks():
    """The tweaks of calibre (Preferences > Tweaks), {} outside calibre."""
    try:
        from calibre.utils.config import tweaks
    except ImportError:
        return {}
    return tweaks


def prepared_previewer(home=None):
    """The folder of Kindle Previewer prepared by prepare-kindle-previewer.sh
    when it is finished, otherwise None."""
    folder = os.path.join(home or os.path.expanduser('~'), *PREPARED_DIR)
    if os.path.isfile(os.path.join(folder, PREPARED_MARK)):
        return folder
    return None


def own_previewer(environ, tweaks, home=None):
    """True when the user has set up Kindle Previewer for KFX Output
    without the script: KP4_PATH, a tweak of KFX Output, or Kindle
    Previewer 3 installed in Wine (~/.wine)."""
    if environ.get('KP4_PATH') or any(tweaks.get(t)
                                      for t in KFX_OUTPUT_TWEAKS):
        return True
    userreg = os.path.join(
        environ.get('WINEPREFIX') or
        os.path.join(home or os.path.expanduser('~'), '.wine'), 'user.reg')
    try:
        with open(userreg, encoding='utf-8', errors='replace') as f:
            return 'Kindle Previewer' in f.read()
    except OSError:
        return False


def previewer_environment(environ=None, tweaks=None, platform=None,
                          home=None):
    """Environment variables with which KFX Output uses Kindle Previewer
    prepared by the script: {} when not on Linux, not prepared, or set up
    by the user in another way."""
    environ = os.environ if environ is None else environ
    tweaks = calibre_tweaks() if tweaks is None else tweaks
    if not (platform or sys.platform).startswith('linux'):
        return {}
    folder = prepared_previewer(home)
    if folder is None or own_previewer(environ, tweaks, home):
        return {}
    return {'KP4_PATH': os.path.join(folder, 'app'),
            'WINEPREFIX': os.path.join(folder, 'prefix'),
            'PATH': os.path.join(folder, 'bin') + os.pathsep +
            environ.get('PATH', os.defpath)}


def needs_linux_setup(environ=None, tweaks=None, platform=None, home=None):
    """True on Linux when Kindle Previewer is neither prepared by the
    script nor set up by the user (then the plugin says how to prepare
    it)."""
    environ = os.environ if environ is None else environ
    tweaks = calibre_tweaks() if tweaks is None else tweaks
    return ((platform or sys.platform).startswith('linux') and
            prepared_previewer(home) is None and
            not own_previewer(environ, tweaks, home))


@contextmanager
def environment(variables):
    """os.environ with variables for the time of the with block."""
    saved = {k: os.environ.get(k) for k in variables}
    os.environ.update(variables)
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def kindle_languages():
    """(languages, fixups) of Kindle Previewer from the installed KFX
    Output, or the copies above."""
    try:
        from calibre_plugins.kfx_output.kfxlib import original_source_epub
        return (frozenset(original_source_epub.KPR3_98_SUPPORTED_LANGUAGES),
                dict(original_source_epub.LANGUAGE_FIXUPS))
    except Exception:
        return KINDLE_LANGUAGES, LANGUAGE_FIXUPS


def kindle_has_language(lang, languages=KINDLE_LANGUAGES,
                        fixups=LANGUAGE_FIXUPS):
    """True if Kindle Previewer converts a book in the language lang
    without changing it to English (as KFX Output decides it)."""
    short = (lang or '').strip().lower().partition(' ')[0].partition('-')[0]
    short = fixups.get(short, short)
    return short in languages


def text_in_english(book_lang, hyphenate, languages=KINDLE_LANGUAGES,
                    fixups=LANGUAGE_FIXUPS):
    """True if the copy for KFX Output gets <body lang="en">: the book is
    hyphenated and Kindle has no hyphenation for its language."""
    return bool(hyphenate) and not kindle_has_language(book_lang, languages,
                                                       fixups)


def opf_path(z):
    root = ElementTree.fromstring(z.read('META-INF/container.xml'))
    for rootfile in root.iter(CONTAINER_NS + 'rootfile'):
        if rootfile.get('full-path'):
            return rootfile.get('full-path')
    raise ValueError('no OPF file in META-INF/container.xml')


def read_opf(z):
    """(language of the book or '', names in the zip of the XHTML files of
    the manifest)."""
    path = opf_path(z)
    root = ElementTree.fromstring(z.read(path))
    lang = ''
    for el in root.iter(DC_NS + 'language'):
        if (el.text or '').strip():
            lang = el.text.strip()
            break
    base = posixpath.dirname(path)
    pages = set()
    for item in root.iter(OPF_NS + 'item'):
        href = item.get('href')
        if href and item.get('media-type') in XHTML_TYPES:
            href = unquote(href.partition('#')[0])
            pages.add(posixpath.normpath(posixpath.join(base, href)))
    return lang, pages


def book_language(epub):
    """dc:language of the EPUB ('' if there is none)."""
    with zipfile.ZipFile(epub) as z:
        return read_opf(z)[0]


def body_in_english(xhtml):
    """xhtml (str) with xml:lang="en" lang="en" on body instead of the
    language attributes it had; unchanged without body."""
    def change(m):
        attrs = LANG_ATTR_RE.sub('', m.group(1))
        return '<body%s xml:lang="en" lang="en">' % attrs
    return BODY_RE.sub(change, xhtml, count=1)


def copy_for_kfx(epub, dest, english):
    """Copy the EPUB to dest for KFX Output; with english every page of the
    manifest gets <body xml:lang="en" lang="en"> (text_in_english)."""
    with zipfile.ZipFile(epub) as z:
        pages = read_opf(z)[1] if english else set()
        with zipfile.ZipFile(dest, 'w', zipfile.ZIP_DEFLATED) as out:
            infos = z.infolist()
            # mimetype first and not compressed (OCF)
            infos.sort(key=lambda i: i.filename != 'mimetype')
            for info in infos:
                data = z.read(info)
                if info.filename in pages:
                    try:
                        data = body_in_english(
                            data.decode('utf-8')).encode('utf-8')
                    except UnicodeDecodeError:
                        pass
                if info.filename == 'mimetype':
                    out.writestr(info.filename, data, zipfile.ZIP_STORED)
                else:
                    out.writestr(info.filename, data)


def kfx_problem(log, made):
    """Why the KFX was not made, from the messages of KFX Output: None
    (made without errors), NO_KINDLE_PREVIEWER or FAILED."""
    if NO_PREVIEWER in log:
        return NO_KINDLE_PREVIEWER
    if ERROR_RE.search(log) or not made:
        return FAILED
    return None


def run_kfx_output(epub, kfx):
    """Make kfx from epub with the command of KFX Output. Return (problem,
    messages of KFX Output): problem from kfx_problem(); with a problem
    kfx is removed, because KFX Output may write it in spite of errors."""
    plugin = kfx_output()
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        if plugin is None:
            print('ERROR: the %s plugin is not installed or is disabled'
                  % KFX_OUTPUT)
        else:
            try:
                with environment(previewer_environment()):
                    plugin.cli_main(['calibre-debug', epub, kfx])
            except (Exception, SystemExit) as e:    # SystemExit: argparse
                print('ERROR: %s' % (str(e) or type(e).__name__))
    log = out.getvalue()
    problem = kfx_problem(log, os.path.isfile(kfx))
    if problem and os.path.isfile(kfx):
        os.remove(kfx)
    return problem, log
