#!/usr/bin/env python
# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#


import base64
import binascii
import copy
import hashlib
import html
import logging
import os
import posixpath
import re
import tempfile
import shutil
import struct
import subprocess
import sys
import zipfile
import zlib
import uuid
import unicodedata
import io
import traceback

from urllib.parse import quote, unquote
from itertools import cycle
from .htmlconstants import entities
from .epubqcheck import best_cover_image_item
from .csscheck import (class_rules, fix_missing_semicolons,
                          fix_property_typos, fix_unusual_spaces,
                          font_face_families, is_inert_class,
                          remove_class_rules, remove_page_descriptors,
                          remove_src_descriptors)
from .hyphenation import (HYPHEN_MIN_DEFAULT, KINDLE_HYPHENATED,
                          POLISH_WORD_RE, WORD_RE,
                          hyphenator_for, is_no_language, is_polish,
                          looks_polish, polish_hyphenator, primary_language)
from .pagelang import (XML_LANG, PageLanguages, language_mark,
                       remove_language_mark, text_owner,
                       wrongly_marked_languages)
from .resource_data import read_resource
from .centered import StyleSheets, centered_elements, is_centered_text
from .beautify_book import beautify_book
from collections import Counter
from functools import reduce

try:
    from lxml import etree
except ImportError as e:
    sys.exit('! CRITICAL! ' + str(e))

try:
    import css_parser
except ImportError as e:
    sys.exit('! CRITICAL! ' + str(e) + ' (install with: '
             'python -m pip install css-parser)')

# css_parser logs a warning for every non-CSS2.1 quirk it meets (vendor
# prefixes, @font-face, epub-specific properties, etc.) - real-world epub
# CSS is full of these, so silence the logger instead of drowning stdout.
css_parser.log.setLevel(logging.CRITICAL)
css_parser.log.raiseExceptions = False

# set up recover parser for malformed XML
recover_parser = etree.XMLParser(recover=True)

hyph = polish_hyphenator()
# the language of books whose text is Polish but whose language is
# missing or wrong
MY_LANGUAGE = 'pl'
# the language of books without one whose text is not Polish
# ("undetermined": such a book is not hyphenated)
UNKNOWN_LANGUAGE = 'und'
# the heading of the new HTML TOC page (and the name of the "toc"
# landmark) by the language of the book; other languages get English
TOC_TITLES = {
    'pl': 'Spis treści', 'en': 'Contents', 'de': 'Inhalt',
    'fr': 'Table des matières', 'es': 'Índice', 'it': 'Indice',
    'pt': 'Índice', 'ca': 'Índex', 'gl': 'Índice', 'eu': 'Aurkibidea',
    'nl': 'Inhoud', 'da': 'Indhold', 'no': 'Innhold', 'nb': 'Innhold',
    'nn': 'Innhald', 'sv': 'Innehåll', 'is': 'Efnisyfirlit',
    'fi': 'Sisällys', 'et': 'Sisukord', 'lv': 'Saturs', 'lt': 'Turinys',
    'cs': 'Obsah', 'sk': 'Obsah', 'sl': 'Kazalo', 'hr': 'Sadržaj',
    'bs': 'Sadržaj', 'hu': 'Tartalom', 'ro': 'Cuprins',
    'ru': 'Содержание', 'uk': 'Зміст', 'be': 'Змест', 'bg': 'Съдържание',
    'mk': 'Содржина', 'el': 'Περιεχόμενα', 'tr': 'İçindekiler',
    'eo': 'Enhavo',
}
HYPHEN_MARK = '\u00AD'
HIDDEN_DIV_TEXT_RE = re.compile(r'[A-Za-z0-9_-]+')
# classes of the reset spans of marked texts (a Legimi watermark)
MARKED_CLASSES = ('black', 'black-fore', 'black2', 'dark-gray', 'dark-gray2')
# a font size that makes a text invisible (0 or at most 1px or 1pt)
TINY_FONT_SIZE_RE = re.compile(
    r'0+(?:\.0*)?(?:[a-z]+|%)?|(?:0*\.\d+|0*1(?:\.0*)?)(?:px|pt)')
# start tag of <nav> and its aria-labelledby/aria-label attribute
NAV_START_TAG_RE = re.compile(r'<nav\b[^>]*>')
NAV_ARIA_LABEL_RE = re.compile(
    r'\s+aria-label(?:ledby)?\s*=\s*(?:"[^"]*"|\'[^\']*\')')
# approximate pages: a block takes ceil(chars / 68) lines, a page 29 lines
PAGE_LINE_CHARS = 68
PAGE_LINES = 29
# a page of the given number of pages (from the description of the book in
# calibre) has from PAGE_LINES_MIN to PAGE_LINES_MAX lines, otherwise the
# number doesn't fit the text (e.g. another edition) and PAGE_LINES is used
PAGE_LINES_MIN = 10
PAGE_LINES_MAX = 90
PAGE_ID = 'eqt_page_%d'
PAGE_TAG_RE = re.compile(
    r'(<!--.*?-->|<(?:"[^"]*"|\'[^\']*\'|[^>"\'])*>)', re.S)
PAGE_BLOCK_RE = re.compile(r'</?(?:p|h[1-6]|li|div|blockquote|tr|br)\b',
                           re.I)
PAGE_SKIP_RE = re.compile(r'<(/?)(script|style|svg)\b', re.I)
PAGE_NAV_RE = re.compile(r'<(/?)nav\b', re.I)
PAGE_CHAR_RE = re.compile(r'&[#\w]+;|[ \t\r\n]+|.', re.S)
SOFT_HYPHENS = ('­', '&shy;', '&#173;', '&#xad;', '&#xAD;')
PAGEBREAK_RE = re.compile(
    r'(?:epub:type|role)\s*=\s*["\'][^"\']*\b(?:doc-)?pagebreak\b')
PAGE_LIST_RE = re.compile(
    r'<pageList\b|epub:type\s*=\s*["\'][^"\']*\bpage-list\b')

DTD = ('<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" '
       '"http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">')
DTDN = '<!DOCTYPE html>'
OPFNS = {'opf': 'http://www.idpf.org/2007/opf'}
XHTMLNS = {'xhtml': 'http://www.w3.org/1999/xhtml'}
DCNS = {'dc': 'http://purl.org/dc/elements/1.1/'}
NCXNS = {'ncx': 'http://www.daisy.org/z3986/2005/ncx/'}
# an xhtml file is a table of contents when it links to most of the
# files of the chapters of the NCX (at least TOC_MIN_FILES files)
TOC_MIN_FILES = 3
TOC_LINKED_SHARE = 0.8
MBPNS = {'mbp': 'https://kindlegen.s3.amazonaws.com/'
         'AmazonKindlePublishingGuidelines.pdf'}
SVGNS = {'svg': 'http://www.w3.org/2000/svg'}
EPUBNS = {'epub': 'http://www.idpf.org/2007/ops'}
ADOBE_OBFUSCATION = 'http://ns.adobe.com/pdf/enc#RC'
IDPF_OBFUSCATION = 'http://www.idpf.org/2008/embedding'
CRNS = {'cr': 'urn:oasis:names:tc:opendocument:xmlns:container'}

# Languages for which dc:language attributes (xsi:type, id, etc.) are
# LEFT ALONE. For any other language, all attributes on dc:language are
# stripped. Codes below are lowercase BCP-47/ISO 639 primary subtags.
LANGS_EXEMPT_FROM_ATTR_STRIP = {
    'af',       # Afrikaans
    'gsw',      # Alsatian
    'ar',       # Arabic
    'eu',       # Basque
    'nb',       # Bokmål Norwegian
    'br',       # Breton
    'ca',       # Catalan
    'kw',       # Cornish
    'co',       # Corsican
    'da',       # Danish
    'nl',       # Dutch
    'stq',      # Eastern Frisian
    'en',       # English
    'fi',       # Finnish
    'fr',       # French
    'fy',       # Frisian
    'gl',       # Galician
    'de',       # German
    'is',       # Icelandic
    'ga',       # Irish
    'it',       # Italian
    'lb',       # Luxembourgish
    'gv',       # Manx
    'frr',      # Northern Frisian
    'no',       # Norwegian
    'nn',       # Nynorsk Norwegian
    'pt',       # Portuguese
    'oc',       # Provençal (Occitan)
    'prv',
    'rm',       # Romansh
    'ru',       # Russian
    'sco',      # Scots
    'gd',       # Scottish Gaelic
    'es',       # Spanish
    'sw',       # Swahili
    'sv',       # Swedish
    'cy',       # Welsh
    'ml',       # Malayalam
    'ta',       # Tamil
    'hi',       # Hindi
    'gu',       # Gujarati
    'mr',       # Marathi
}
# Chinese needs special-casing: only Chinese (Simplified) is exempt,
# Traditional-Chinese subtags must NOT match.
ZH_TRADITIONAL_TAGS = {'zh-hant', 'zh-tw', 'zh-hk', 'zh-mo'}


def is_lang_exempt_from_attr_strip(lang_code):
    if not lang_code:
        return False
    code = lang_code.strip().lower()
    primary = code.split('-')[0]
    if primary == 'zh':
        return code not in ZH_TRADITIONAL_TAGS
    return primary in LANGS_EXEMPT_FROM_ATTR_STRIP


def set_dtd(opftree):
    version = opftree.xpath('//opf:package',
                            namespaces=OPFNS)[0].get('version')
    if version == '3.0':
        return DTDN
    else:
        return DTD


# characters not allowed in file names on Windows (Linux forbids only '/',
# macOS also ':'), mapped to safe replacements; control characters are removed
UNSAFE_FILE_NAME_CHARS = {':': ' - ', '/': '-', '\\': '-', '|': '-', '<': '(',
                          '>': ')', '"': "'", '?': '', '*': ''}
MAX_FILE_NAME_BYTES = 230   # 255 bytes limit minus ' (NN).epub' and margin


def safe_file_name(name):
    """File name (without extension) safe on Windows, macOS and Linux, keeping
    as many characters as possible (&, comma, #, apostrophes, letters...)."""
    name = re.sub(r'\s+', ' ', name)        # tabs, new lines -> one space
    name = re.sub(r'(?<=\d):(?=\d)', '.', name)  # time 10:30 -> 10.30
    name = ''.join(UNSAFE_FILE_NAME_CHARS.get(x, x) for x in name
                   if ord(x) >= 32 and x != '\x7f')
    name = re.sub(r' +', ' ', name).strip()
    # NFD (used on macOS) takes more bytes than NFC, so measure it
    while len(unicodedata.normalize('NFD', name).encode('utf-8')) > \
            MAX_FILE_NAME_BYTES:
        name = name[:-1]
    # Windows does not allow trailing dots and spaces; a colon at the end
    # would leave a dangling ' -'
    name = name.rstrip(' .')
    if name.endswith(' -'):
        name = name[:-2].rstrip(' .')
    return name


def creator_role(creator, opftree):
    """MARC relator code of a dc:creator ('aut', 'trl'...), lowercase, or ''
    when not given. EPUB 3 keeps it in <meta refines="#id" property="role">,
    EPUB 2 in the opf:role attribute."""
    cid = creator.get('id')
    if cid:
        for meta in opftree.xpath('//opf:meta[@property="role"]',
                                  namespaces=OPFNS):
            if (meta.get('refines') or '').strip() == '#' + cid and \
                    (meta.text or '').strip():
                return meta.text.strip().lower()
    return (creator.get('{%s}role' % OPFNS['opf']) or '').strip().lower()


def author_names(opftree):
    """Names of dc:creator for the file name: authors (role 'aut' or no
    role) only, without translators, editors, illustrators... A book
    with no author at all keeps every creator."""
    named = []
    for c in opftree.xpath('//dc:creator', namespaces=DCNS):
        name = ''.join(c.itertext())
        if name.strip():
            named.append((name, creator_role(c, opftree)))
    authors = [name for name, role in named if role in ('', 'aut')]
    return authors or [name for name, role in named]


def rename_files(opf_path, _root, _epubfile, _filename, _file_dec):
    """Rename the book to 'author - title.epub'. Return the name the file
    has afterwards (the old one if renaming was not needed or failed), so
    the later steps of -i find the book."""
    import unicodedata

    if _filename.endswith('_moh.epub'):
        return _filename
    try:
        opftree = etree.fromstring(_epubfile.read(opf_path))
    except etree.XMLSyntaxError as e:
        print('! CRITICAL! XML file "%s" is not well '
              'formed: "%s"' % (os.path.basename(opf_path), e))
        opfstring = io.BytesIO(_epubfile.read(opf_path))
        try:
            opftree = etree.parse(opfstring, recover_parser)
        except etree.XMLSyntaxError:
            return _filename
    try:
        tit = etree.XPath('//dc:title/text()', namespaces=DCNS)(opftree)[0]
    except Exception:
        print('! ERROR! Renaming file "%s" failed - dc:title (book title) '
              'not found.' % _file_dec)
        return _filename
    crs = author_names(opftree)
    if len(crs) == 0:
        print('! ERROR! Renaming file "%s" failed - dc:creator (book author) '
              'not found.' % _file_dec)
        return _filename
    else:
        cr = ''
        for c in crs:
            cr = cr + ' ' + c
        cr = cr[1:]
    if tit.isupper():
        tit = tit.title()
    if cr.isupper():
        cr = cr.title()
    tit = tit.replace('\n', ' ').replace('\r', ' ').strip()
    cr = cr.replace('\n', ' ').replace('\r', ' ').strip()
    if cr == '':
        print('! ERROR! Renaming file "%s" failed - dc:creator (book author) '
              'is empty.' % _file_dec)
        return _filename
    if tit == '':
        print('! ERROR! Renaming file "%s" failed - dc:title (book title) '
              'is empty.' % _file_dec)
        return _filename
    # Composed (NFC) letters: APFS keeps names as given, so NFD names would
    # stay decomposed and Send to Kindle shows them so.
    nfname = unicodedata.normalize('NFC', safe_file_name(cr + ' - ' + tit))
    nfc_filename = unicodedata.normalize('NFC', _filename)
    counter = 1
    while True:
        if nfc_filename in (nfname + '.epub',
                            nfname + ' (' + str(counter - 1) + ').epub'):
            if _filename != nfc_filename:
                # Only the normalization differs. APFS treats both forms as
                # the same name, so rename in place instead of adding " (1)".
                _epubfile.close()
                os.rename(os.path.join(_root, _filename),
                          os.path.join(_root, nfc_filename))
                print('* Renamed file "%s" to composed letters.' % _file_dec)
                return nfc_filename
            break
        elif not os.path.exists(os.path.join(_root, nfname + '.epub')):
            _epubfile.close()
            os.rename(os.path.join(_root, _filename),
                      os.path.join(_root, nfname + '.epub'))
            print('* Renamed file "%s" to "%s.epub".' % (
                _file_dec, nfname
            ))
            return nfname + '.epub'
        elif not os.path.exists(os.path.join(_root, nfname + ' (' +
                                str(counter) + ').epub')):
            _epubfile.close()
            os.rename(os.path.join(_root, _filename),
                      os.path.join(_root, nfname + ' (' + str(counter) +
                                   ').epub'))
            print('* Renamed file "%s" to "%s (%s).epub"' % (
                _file_dec, nfname, str(counter)
            ))
            return nfname + ' (' + str(counter) + ').epub'
        else:
            counter += 1
    print('* Renaming file "%s" is not needed.' % _file_dec)
    return _filename


def check_font(path):
    with open(path, 'rb') as f:
        raw = f.read()
    signature = raw[:4]
    return (signature in {b'\x00\x01\x00\x00', b'OTTO', b'ttcf'},
            signature)


# based on calibre code (GPL-3, Kovid Goyal), see NOTICE
def unquote_urls(tree):
    def get_href(item):
        raw = unquote(item.get('href', ''))
        if not isinstance(raw, str):
            raw = raw.decode('utf-8')
        return raw
    for item in tree.xpath('//opf:item', namespaces=OPFNS):
        item.set('href', get_href(item))
    for item in tree.xpath('//opf:reference', namespaces=OPFNS):
        item.set('href', get_href(item))
    return tree


# ASCII characters not allowed in an IRI path (RFC 3987); "%" too, since the
# hrefs were decoded by unquote_urls; non-ASCII letters are valid in an IRI
IRI_UNSAFE = set(' "<>\\^`{|}[]%') | {chr(c) for c in range(0x21)} | {'\x7f'}


def quote_path(path, extra=''):
    return ''.join('%%%02X' % ord(c) if c in IRI_UNSAFE or c in extra else c
                   for c in path)


def quote_urls(tree):
    """Undo unquote_urls before writing the OPF: percent-encode the
    characters that are invalid in a URL (EpubCheck RSC-020)."""
    for item in tree.xpath('//opf:item', namespaces=OPFNS):
        if item.get('href') is not None:
            item.set('href', quote_path(item.get('href'), '#?'))
    for item in tree.xpath('//opf:reference', namespaces=OPFNS):
        if item.get('href') is not None:
            path, sep, frag = item.get('href').partition('#')
            item.set('href', quote_path(path, '?') + sep + quote_path(frag))
    return tree


def remove_node(node):
    parent = node.getparent()
    index = parent.index(node)
    if node.tail is not None:
        if index == 0:
            try:
                parent.text += node.tail
            except TypeError:
                parent.text = node.tail
        else:
            try:
                parent[index - 1].tail += node.tail
            except TypeError:
                parent[index - 1].tail = node.tail
    parent.remove(node)


# based on calibre code (GPL-3, Kovid Goyal), see NOTICE
def process_encryption(encfile, opftree):
    print('* Font decrypting started...')
    root = etree.parse(encfile)
    for em in root.xpath(
            'descendant::*[contains(name(), "EncryptionMethod")]'
    ):
        algorithm = em.get('Algorithm', '')
        if algorithm not in {ADOBE_OBFUSCATION, IDPF_OBFUSCATION}:
            return False
        cr = em.getparent().xpath(
            'descendant::*[contains(name(), "CipherReference")]'
        )[0]
        uri = cr.get('URI')
        font_path = os.path.abspath(os.path.join(os.path.dirname(encfile),
                                    '..', *uri.split('/')))
        key = find_encryption_key(opftree, algorithm)
        if os.path.exists(font_path):
            decrypt_font(font_path, [(key, algorithm)])
    return True


def decrypt_unlisted_fonts(opftree, rootepubdir):
    """Decrypt obfuscated fonts which are not listed in encryption.xml
    (e.g. the file was removed from the book, but the fonts were left
    obfuscated). The obfuscation method is unknown, so both are tried."""
    attempts = None
    for item in opftree.xpath('//opf:item[@href]', namespaces=OPFNS):
        if not item.get('href').lower().endswith(('.otf', '.ttf')):
            continue
        path = os.path.join(rootepubdir, *item.get('href').split('/'))
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            continue
        is_font, signature = check_font(path)
        if is_font or signature in (b'wOFF', b'wOF2'):
            continue
        if attempts is None:
            attempts = [(find_encryption_key(opftree, method, quiet=True),
                         method)
                        for method in (IDPF_OBFUSCATION, ADOBE_OBFUSCATION)]
        print('* Font file "%s" is not listed in encryption.xml, but it is '
              'not a font (obfuscated?).' % os.path.basename(path))
        decrypt_font(path, attempts)


def find_encryption_key(opftree, method, quiet=False):
    uid = None
    if method == ADOBE_OBFUSCATION:
        # find first UUID URN-based unique identifier
        for dcid in opftree.xpath("//dc:identifier", namespaces=DCNS):
            if 'urn:uuid:' in str(dcid.text):
                uid = dcid.text
                break
        if uid is None:
            if not quiet:
                print('! WARNING! UUID URN-based unique identifier in '
                      'content.opf not found')
            return uid
        uid = uid.replace('\x20', '').replace('\x09', '').\
            replace('\x0D', '').replace('\x0A', '').\
            replace('-', '').replace('urn:uuid:', '').\
            replace(':', '')
        try:
            uid = uuid.UUID(uid).bytes
        except ValueError:
            if not quiet:
                raise
            return None
    elif method == IDPF_OBFUSCATION:
        # find unique-identifier
        uniq_id = opftree.xpath('//opf:package',
                                namespaces=OPFNS)[0].get('unique-identifier')
        if uniq_id is not None:
            for elem in opftree.xpath("//dc:identifier", namespaces=DCNS):
                if elem.get('id') == uniq_id:
                    uid = elem.text
                    break
        if uid is None:
            if not quiet:
                print('! WARNING! Unique identifier in content.opf not found')
            return uid
        uid = uid.replace('\x20', '').replace('\x09', '').\
            replace('\x0D', '').replace('\x0A', '')
        uid = hashlib.sha1(uid.encode('utf-8')).digest()
    return uid


def name_table_postscript_name(name):
    """PostScript name (nameID 6) from raw name table data or None."""
    count, string_offset = struct.unpack('>HH', name[2:6])
    for i in range(count):
        platform, encoding, _, name_id, length, offset = struct.unpack(
            '>HHHHHH', name[6 + 12 * i:18 + 12 * i])
        if name_id != 6:
            continue
        raw = name[string_offset + offset:string_offset + offset + length]
        if platform in (0, 3):
            return raw.decode('utf-16-be', 'ignore')
        if platform == 1:
            return raw.decode('latin-1')
    return None


def sfnt_table_records(data, offset):
    """Table records (tag, checksum, offset, length) of the font whose
    offset table starts at offset in data."""
    num_tables = struct.unpack('>H', data[offset + 4:offset + 6])[0]
    return [struct.unpack('>4sIII', data[offset + 12 + 16 * i:
                                         offset + 28 + 16 * i])
            for i in range(num_tables)]


def ttc_face_offsets(data):
    """Offsets of the fonts in a TTC collection."""
    num_fonts = struct.unpack('>I', data[8:12])[0]
    return list(struct.unpack('>%dI' % num_fonts,
                              data[12:12 + 4 * num_fonts]))


def ttc_face_postscript_name(data, offset):
    for tag, _, table_offset, length in sfnt_table_records(data, offset):
        if tag == b'name':
            return name_table_postscript_name(
                data[table_offset:table_offset + length])
    return None


def sfnt_checksum(data):
    data += b'\x00' * (-len(data) % 4)
    return sum(struct.unpack('>%dI' % (len(data) // 4), data)) & 0xFFFFFFFF


def extract_ttc_face(data, offset):
    """Standalone TTF/OTF built from the font at offset in TTC data.
    DSIG is dropped, because the signature is not valid for the new file."""
    records = [r for r in sfnt_table_records(data, offset)
               if r[0] != b'DSIG']
    records.sort(key=lambda r: r[0])
    num_tables = len(records)
    entry_selector = num_tables.bit_length() - 1
    search_range = 16 * 2 ** entry_selector
    header = data[offset:offset + 4] + struct.pack(
        '>HHHH', num_tables, search_range, entry_selector,
        num_tables * 16 - search_range)
    table_offset = 12 + 16 * num_tables
    directory = b''
    body = b''
    head_offset = None
    for tag, checksum, src_offset, length in records:
        table = data[src_offset:src_offset + length]
        if tag == b'head':
            head_offset = table_offset + len(body)
            table = table[:8] + b'\x00' * 4 + table[12:]
            checksum = sfnt_checksum(table)
        directory += struct.pack('>4sIII', tag, checksum,
                                 table_offset + len(body), length)
        body += table + b'\x00' * (-length % 4)
    font = header + directory + body
    if head_offset is not None:
        adjustment = (0xB1B0AFBA - sfnt_checksum(font)) & 0xFFFFFFFF
        font = (font[:head_offset + 8] + struct.pack('>I', adjustment) +
                font[head_offset + 12:])
    return font


def normalize_font_name(name):
    return re.sub(r'[\s_-]', '', name).lower()


FONT_SIGNATURES = (b'\x00\x01\x00\x00', b'OTTO', b'ttcf')


def deobfuscate_font_data(raw, key, crypt_len):
    """Return the font data with the obfuscation removed.

    OCF 3 allows a font to be compressed (raw Deflate) before it is
    obfuscated (e.g. Adobe InDesign does it), so the XOR-ed data may need
    inflating. A font listed in encryption.xml but stored unobfuscated is
    returned unchanged."""
    if raw.startswith(FONT_SIGNATURES):
        return raw
    key = cycle(bytearray(key))
    data = bytes(x ^ next(key) for x in raw[:crypt_len]) + raw[crypt_len:]
    if data.startswith(FONT_SIGNATURES):
        return data
    try:
        inflater = zlib.decompressobj(-zlib.MAX_WBITS)
        inflated = inflater.decompress(data) + inflater.flush()
    except zlib.error:
        return data
    if inflater.eof and inflated.startswith(FONT_SIGNATURES):
        return inflated
    return data


# Table tags tried as the first and the fifth entry of the table directory
# when the obfuscation key is recovered from the font itself.
SFNT_TABLE_TAGS = tuple(tag.encode('ascii') for tag in (
    'BASE', 'CBDT', 'CBLC', 'CFF ', 'CFF2', 'COLR', 'CPAL', 'DSIG', 'EBDT',
    'EBLC', 'EBSC', 'FFTM', 'GDEF', 'GPOS', 'GSUB', 'HVAR', 'JSTF', 'LTSH',
    'MATH', 'MVAR', 'OS/2', 'PCLT', 'STAT', 'SVG ', 'VDMX', 'VORG', 'avar',
    'cmap', 'cvt ', 'feat', 'fpgm', 'fvar', 'gasp', 'glyf', 'gvar', 'hdmx',
    'head', 'hhea', 'hmtx', 'kern', 'loca', 'maxp', 'meta', 'morx', 'name',
    'post', 'prep', 'prop', 'sbix', 'vhea', 'vmtx'))
SFNT_TAG_BYTES = frozenset(range(0x20, 0x7f))


def sfnt_header(version, num_tables):
    """The first 12 bytes of a font with num_tables tables."""
    entry_selector = num_tables.bit_length() - 1
    search_range = 16 << entry_selector
    return version + struct.pack('>HHHH', num_tables, search_range,
                                 entry_selector,
                                 num_tables * 16 - search_range)


def is_consistent_sfnt(data):
    """True if data is a complete font: the header matches the number of
    tables, every table lies within the data and has a correct checksum
    (the checksum of the "head" table is not checked)."""
    if len(data) < 12:
        return False
    num_tables = struct.unpack('>H', data[4:6])[0]
    dir_end = 12 + 16 * num_tables
    if (num_tables == 0 or dir_end > len(data) or
            data[:12] != sfnt_header(data[:4], num_tables)):
        return False
    for pos in range(12, dir_end, 16):
        tag, checksum, offset, length = struct.unpack('>4sIII',
                                                      data[pos:pos + 16])
        if (not SFNT_TAG_BYTES.issuperset(tag) or offset < dir_end or
                offset + length > len(data)):
            return False
        if tag == b'head':
            # depends on checkSumAdjustment and is often left outdated by
            # font subsetters (e.g. Adobe InDesign)
            continue
        table = data[offset:offset + length] + b'\0' * (-length % 4)
        if sum(struct.unpack('>%dI' % (len(table) // 4),
                             table)) & 0xffffffff != checksum:
            return False
    return True


def recover_font_key(raw, key_len, crypt_len):
    """Return the obfuscation key recovered from the obfuscated font itself
    or None.

    The key is short (16 or 20 bytes) and repeated, and the beginning of
    a font is predictable: the 12-byte header depends only on the font type
    and the number of tables, and the table directory starts with a table
    tag. A candidate key is accepted only if the whole deobfuscated font is
    consistent (checksums of all tables), so a wrong key is never returned.
    Fonts compressed before the obfuscation cannot be recovered this way."""
    def xor(key, start, end):
        return bytes(raw[i] ^ key[i % key_len] for i in range(start, end))

    if key_len not in (16, 20) or len(raw) < 12 + 16 * 5:
        return None
    for version in (b'OTTO', b'\x00\x01\x00\x00'):
        for num_tables in range(5, 100):
            header = sfnt_header(version, num_tables)
            key = bytearray(key_len)
            key[:12] = bytes(a ^ b for a, b in zip(raw[:12], header))
            dir_end = min(12 + 16 * num_tables, crypt_len, len(raw))
            # cheap rejection: tags which fall on the 12 known key bytes
            if not all(SFNT_TAG_BYTES.issuperset(xor(key, pos, pos + 4))
                       for pos in range(28, dir_end - 3, 16)
                       if pos % key_len <= 8):
                continue
            for first_tag in SFNT_TABLE_TAGS:
                key[12:16] = bytes(a ^ b for a, b in zip(raw[12:16],
                                                         first_tag))
                fifth_tags = SFNT_TABLE_TAGS if key_len == 20 else (None,)
                for fifth_tag in fifth_tags:
                    if fifth_tag:
                        key[16:20] = bytes(a ^ b for a, b in zip(raw[76:80],
                                                                 fifth_tag))
                    data = (xor(key, 0, min(crypt_len, len(raw))) +
                            raw[crypt_len:])
                    if is_consistent_sfnt(data):
                        return bytes(key)
    return None


# based on calibre code (GPL-3, Kovid Goyal), see NOTICE
def decrypt_font(path, attempts):
    """Decrypt the font file with the first of attempts - pairs (key from
    the unique identifier or None, obfuscation method) - which gives a font.
    If none does, the key is recovered from the font itself."""
    global qfixerr
    sizes = {ADOBE_OBFUSCATION: (1024, 16), IDPF_OBFUSCATION: (1040, 20)}
    with open(path, 'rb') as f:
        raw = f.read()
    print('* Starting decryption of font file "%s"...'
          % os.path.basename(path), end=' ')
    data = raw
    recovered = False
    for key, method in attempts:
        if key and not data.startswith(FONT_SIGNATURES):
            data = deobfuscate_font_data(raw, key, sizes[method][0])
    if not data.startswith(FONT_SIGNATURES):
        # a failed decryption leaves the file as it was
        data = raw
        # the standard key does not work (e.g. the unique identifier was
        # changed after the obfuscation) - recover the key from the font
        for key, method in attempts:
            crypt_len, key_len = sizes[method]
            new_key = recover_font_key(raw, key_len, crypt_len)
            if new_key:
                data = deobfuscate_font_data(raw, new_key, crypt_len)
                recovered = True
                break
    with open(path, 'wb') as f:
        f.write(data)
    is_font, signature = check_font(path)
    if not is_font:
        qfixerr = True
        print('FAILED!')
    elif recovered:
        print('OK! Decrypted with the key recovered from the font.')
    else:
        print('OK! Decrypted.')


def convert_ttc_fonts(opftree, rootepubdir):
    """Replace TTC collections (not supported by e-book readers) with the
    TTF/OTF font whose PostScript name matches the file name (the first font
    of the collection otherwise) and update references in OPF and CSS."""
    for item in etree.XPath('//opf:item[@href]', namespaces=OPFNS)(opftree):
        href = item.get('href')
        if not href.lower().endswith('.ttc'):
            continue
        path = os.path.join(rootepubdir, href)
        try:
            with open(path, 'rb') as f:
                data = f.read()
        except (OSError, IOError):
            continue
        if data[:4] != b'ttcf':
            continue
        new_href = href[:-4] + '.ttf'
        new_path = os.path.join(rootepubdir, new_href)
        if os.path.exists(new_path):
            print('! WARNING! TTC font "%s" not converted. File "%s" '
                  'already exists.' % (href, new_href))
            continue
        try:
            offsets = ttc_face_offsets(data)
            wanted = normalize_font_name(
                os.path.splitext(os.path.basename(href))[0])
            face = offsets[0]
            for offset in offsets:
                ps_name = ttc_face_postscript_name(data, offset)
                if ps_name and normalize_font_name(ps_name) == wanted:
                    face = offset
                    break
            font = extract_ttc_face(data, face)
        except (struct.error, IndexError):
            print('! WARNING! TTC font "%s" not converted. Unable to read '
                  'the collection.' % href)
            continue
        with open(new_path, 'wb') as f:
            f.write(font)
        os.remove(path)
        item.set('href', new_href)
        item.set('media-type', 'application/font-sfnt')
        old_name = os.path.basename(href)
        url_re = re.compile(r'(url\(\s*["\']?[^)"\']*?)' +
                            re.escape(old_name) + r'(?=["\']?\s*\))', re.I)
        for c in opftree.xpath('//opf:item[@media-type="text/css"]',
                               namespaces=OPFNS):
            css_path = os.path.join(rootepubdir, c.get('href'))
            try:
                with open(css_path, encoding='utf-8') as f:
                    css = f.read()
            except (OSError, IOError, UnicodeDecodeError):
                continue
            new_css = url_re.sub(
                lambda m: m.group(1) + old_name[:-4] + '.ttf', css)
            if new_css != css:
                with open(css_path, 'w', encoding='utf-8') as f:
                    f.write(new_css)
        print('* Converted TTC font collection "%s" to "%s" (font "%s").'
              % (href, new_href,
                 ttc_face_postscript_name(data, face) or 'first'))


def xml2html_extension(opftree, rootepubdir):
    is_xml_ext_fixed = False
    items = etree.XPath('//opf:item[@href]', namespaces=OPFNS)(opftree)
    for i in items:
        if (i.get('media-type') == 'application/xhtml+xml' and
                i.get('href').lower().endswith('.xml')):
            is_xml_ext_fixed = True
            os.rename(
                os.path.join(rootepubdir, i.get('href')),
                os.path.join(rootepubdir, i.get('href')[:-4] + '.html')
            )
            i.set('href', i.get('href')[:-4] + '.html')
    items = etree.XPath('//opf:reference[@href]', namespaces=OPFNS)(opftree)
    for i in items:
        url = i.get('href')
        if (
            not os.path.isfile(os.path.join(rootepubdir, url)) and
            os.path.isfile(os.path.join(rootepubdir, url[:-4] + '.html')) and
            url.lower().endswith('.xml')
        ):
            i.set('href', i.get('href')[:-4] + '.html')
    return opftree, is_xml_ext_fixed


# references to files in XHTML, NCX and CSS files
REF_ATTR = re.compile(
    r'''(\s(?:xlink:)?(?:href|src)\s*=\s*)("[^"]*"|'[^']*')''')
REF_CSS = re.compile(r'''(url\(\s*|@import\s+)("[^"]*"|'[^']*'|[^)'"\s]+)''',
                     re.I)
URL_SCHEME = re.compile(r'[a-zA-Z][a-zA-Z0-9+.-]*:')
REF_MEDIA_TYPES = ('application/xhtml+xml', 'application/x-dtbncx+xml',
                   'text/css', 'image/svg+xml')


def unique_href(href, taken, rootepubdir):
    """href, or with _2, _3... before the extension when it is taken."""
    base, ext = posixpath.splitext(href)
    n, new = 1, href
    while new in taken or os.path.exists(os.path.join(rootepubdir, new)):
        n += 1
        new = '%s_%d%s' % (base, n, ext)
    return new


def renamed_reference(value, old_dir, new_dir, renamed, rootepubdir):
    """The new value of a reference (relative to a file that was in old_dir
    and is now in new_dir), or None when it does not change."""
    if not value or value.startswith(('#', '/')) or URL_SCHEME.match(value):
        return None
    path, sep, frag = value.partition('#')
    target = posixpath.normpath(posixpath.join(old_dir, unquote(path)))
    new = renamed.get(target)
    if new is None:
        if posixpath.normpath(posixpath.join(
                new_dir, unquote(path))) == target:
            return None
        new = target    # the file moved, the target did not
    return quote_path(relative_href(new, new_dir, rootepubdir)) + sep + frag


def remove_spaces_from_names(opftree, rootepubdir):
    """Rename the files of the book with spaces in their path (CZ 1.xhtml
    to CZ_1.xhtml) and change the references to them. Some reading systems
    do not open such files (EPUBCheck PKG-010). The hrefs of the OPF are
    decoded here (unquote_urls)."""
    items = opftree.xpath('//opf:item[@href]', namespaces=OPFNS)
    taken = {posixpath.normpath(i.get('href')) for i in items}
    renamed = {}
    for i in items:
        old = posixpath.normpath(i.get('href'))
        if (' ' not in old or old.startswith('../') or
                not os.path.isfile(os.path.join(rootepubdir, old))):
            continue
        new = unique_href(old.replace(' ', '_'), taken, rootepubdir)
        taken.add(new)
        renamed[old] = new
    if not renamed:
        return opftree
    for old, new in renamed.items():
        os.renames(os.path.join(rootepubdir, old),
                   os.path.join(rootepubdir, new))
    for i in items:
        old = posixpath.normpath(i.get('href'))
        if old in renamed:
            i.set('href', renamed[old])
        if i.get('media-type') not in REF_MEDIA_TYPES:
            continue
        old_dir = posixpath.dirname(old)
        new_dir = posixpath.dirname(renamed.get(old, old))
        path = os.path.join(rootepubdir, renamed.get(old, old))
        try:
            with open(path, encoding='utf-8') as f:
                text = f.read()
        except (IOError, UnicodeDecodeError):
            continue

        def fix(m):
            quote = m.group(2)[0] if m.group(2)[0] in '"\'' else ''
            value = m.group(2)[1:-1] if quote else m.group(2)
            new = renamed_reference(value, old_dir, new_dir, renamed,
                                    rootepubdir)
            if new is None:
                return m.group(0)
            return m.group(1) + quote + new + quote

        new_text = REF_CSS.sub(fix, REF_ATTR.sub(fix, text))
        if new_text != text:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(new_text)
    for r in opftree.xpath('//opf:reference[@href]', namespaces=OPFNS):
        path, sep, frag = r.get('href').partition('#')
        new = renamed.get(posixpath.normpath(path))
        if new:
            r.set('href', new + sep + frag)
    print('* Replaced spaces with "_" in the names of %d files...'
          % len(renamed))
    return opftree


def xml2html_fix_references(tree, file_dir, ncx):
    if ncx:
        items = etree.XPath('//ncx:content', namespaces=NCXNS)(tree)
    else:
        items = etree.XPath('//xhtml:*[@href or @src]',
                            namespaces=XHTMLNS)(tree)
    exclude_urls = ('http://', 'https://', 'mailto:', 'tel:', 'data:', '#')
    for u in items:
        if u.get('src'):
            url = u.get('src')
        elif u.get('href'):
            url = u.get('href')
        if url.lower().startswith(exclude_urls):
            continue
        url = unquote(url)
        if '#' in url:
            frag_url = '#' + url.split('#')[1]
            url = url.split('#')[0]
        else:
            frag_url = ''
        if (
            not os.path.isfile(os.path.join(file_dir, url)) and
            os.path.isfile(os.path.join(file_dir, url[:-4] + '.html')) and
            url.lower().endswith('.xml')
        ):
            if u.get('src'):
                u.set('src', url[:-4] + '.html' + frag_url)
            elif u.get('href'):
                u.set('href', url[:-4] + '.html' + frag_url)
    return tree


def fix_ncx(opftree, rootepubdir):
    try:
        toc_ncx_file = etree.XPath(
            '//opf:item[@media-type="application/x-dtbncx+xml"]',
            namespaces=OPFNS
        )(opftree)[0].get('href')
    except IndexError:
        return None
    ncxtree = etree.parse(
        os.path.join(rootepubdir, toc_ncx_file),
        parser=etree.XMLParser(recover=True)
    )
    ncxtree = xml2html_fix_references(ncxtree, rootepubdir, True)

    # fix incorrect ids set by one publisher
    navPoints = etree.XPath('//ncx:navPoint', namespaces=NCXNS)(ncxtree)
    for i in navPoints:
        chid = i.get('id')
        if chid[0].isdigit():
            chid = 'eqt' + chid
        i.set('id', re.sub('[^0-9a-zA-Z_.-]+', '', chid))

    # write all NCX changes back to file
    with open(os.path.join(rootepubdir, toc_ncx_file), 'wb') as f:
        f.write(etree.tostring(ncxtree.getroot(), pretty_print=True,
                standalone=False, xml_declaration=True, encoding='utf-8'))


def find_epub3_nav_item(opftree):
    """Return the manifest <opf:item> for the EPUB 3 navigation
    document (the item whose "properties" attribute contains the
    "nav" token), or None if the book doesn't declare one."""
    for item in opftree.xpath('//opf:item[@properties]', namespaces=OPFNS):
        if 'nav' in item.get('properties', '').split():
            return item
    return None


def strip_nav_aria_labels(raw):
    """Remove aria-labelledby/aria-label attributes from <nav> start tags.
    Returns a tuple (new_text, number_of_removed_attributes)."""
    count = [0]

    def strip(m):
        tag, n = NAV_ARIA_LABEL_RE.subn('', m.group(0))
        count[0] += n
        return tag
    return NAV_START_TAG_RE.sub(strip, raw), count[0]


def remove_nav_aria_labels(opftree, rootepubdir):
    """EpubCheck doesn't allow aria-labelledby/aria-label on <nav> elements
    of the EPUB 3 navigation document (the heading inside <nav> stays)."""
    nav_item = find_epub3_nav_item(opftree)
    if nav_item is None:
        return
    nav_href = unquote(nav_item.get('href'))
    nav_path = os.path.join(rootepubdir, nav_href)
    if not os.path.isfile(nav_path):
        return
    with open(nav_path, 'r', encoding='utf-8', newline='') as f:
        raw = f.read()
    raw, count = strip_nav_aria_labels(raw)
    if count:
        print('* Removed %d aria-labelledby/aria-label attribute(s) from '
              '<nav> elements in "%s"...' % (count, nav_href))
        with open(nav_path, 'w', encoding='utf-8', newline='') as f:
            f.write(raw)


def build_ncx_navpoints_from_nav_ol(ol_element, counter, depth):
    """Recursively turn a nested <ol>/<li> tree from an EPUB 3
    navigation document into a list of NCX <navPoint> elements.

    Returns a tuple (list_of_navpoint_elements, max_depth_reached).
    """
    ncx = 'http://www.daisy.org/z3986/2005/ncx/'
    navpoints = []
    max_depth = depth
    for li in ol_element.xpath('./xhtml:li', namespaces=XHTMLNS):
        anchors = li.xpath('./xhtml:a', namespaces=XHTMLNS)
        sub_ols = li.xpath('./xhtml:ol', namespaces=XHTMLNS)
        if anchors:
            href = anchors[0].get('href', '') or ''
            label = ' '.join(''.join(anchors[0].itertext()).split())
            if not label:
                label = ' '
            counter[0] += 1
            navpoint = etree.Element(
                '{%s}navPoint' % ncx,
                attrib={'id': 'epubQTools-navPoint-%d' % counter[0],
                        'playOrder': str(counter[0])}
            )
            navlabel = etree.SubElement(navpoint, '{%s}navLabel' % ncx)
            text_el = etree.SubElement(navlabel, '{%s}text' % ncx)
            text_el.text = label
            etree.SubElement(navpoint, '{%s}content' % ncx,
                             attrib={'src': href})
            if sub_ols:
                children, child_depth = build_ncx_navpoints_from_nav_ol(
                    sub_ols[0], counter, depth + 1
                )
                for child in children:
                    navpoint.append(child)
                max_depth = max(max_depth, child_depth)
            navpoints.append(navpoint)
        elif sub_ols:
            # a heading with no anchor/link of its own (rare, but
            # allowed by the EPUB 3 spec) - promote its children to
            # this level instead of losing them
            children, child_depth = build_ncx_navpoints_from_nav_ol(
                sub_ols[0], counter, depth
            )
            navpoints.extend(children)
            max_depth = max(max_depth, child_depth)
    return navpoints, max_depth


def generate_ncx_from_nav(opftree, opf_dir_abs):
    """Build a toc.ncx file out of the EPUB 3 navigation document and
    register it in the OPF manifest/spine, for EPUB 3 books that don't
    ship an NCX file at all (EPUB 3 doesn't require one).
    """
    ncx = 'http://www.daisy.org/z3986/2005/ncx/'
    nav_item = find_epub3_nav_item(opftree)
    if nav_item is None:
        print('! ERROR! No EPUB 3 navigation document (nav) declared in '
              'OPF either. Unable to generate a NCX file.')
        return opftree
    nav_href = unquote(nav_item.get('href'))
    nav_path_abs = os.path.join(opf_dir_abs, nav_href)
    if not os.path.isfile(nav_path_abs):
        print('! ERROR! EPUB 3 navigation document "%s" declared in OPF '
              'is missing from the EPUB file.' % nav_href)
        return opftree
    try:
        navtree = etree.parse(nav_path_abs,
                              parser=etree.XMLParser(recover=True))
    except etree.XMLSyntaxError as e:
        print('! ERROR! Unable to parse EPUB 3 navigation document '
              '"%s": %s' % (nav_href, e))
        return opftree

    toc_nav_ns = dict(XHTMLNS)
    toc_nav_ns.update(EPUBNS)
    nav_elements = etree.XPath(
        '//xhtml:nav[@epub:type="toc"]', namespaces=toc_nav_ns
    )(navtree)
    if not nav_elements:
        nav_elements = etree.XPath(
            '//xhtml:nav[@id="toc"]', namespaces=XHTMLNS
        )(navtree)
    if not nav_elements:
        nav_elements = etree.XPath('//xhtml:nav', namespaces=XHTMLNS)(navtree)
    if not nav_elements:
        print('! ERROR! No <nav> element found in EPUB 3 navigation '
              'document "%s". Unable to generate a NCX file.' % nav_href)
        return opftree
    top_ols = nav_elements[0].xpath('./xhtml:ol', namespaces=XHTMLNS)
    if not top_ols:
        print('! ERROR! The table of contents <nav> element in "%s" has '
              'no <ol> list. Unable to generate a NCX file.' % nav_href)
        return opftree

    counter = [0]
    navpoints, max_depth = build_ncx_navpoints_from_nav_ol(
        top_ols[0], counter, 1
    )
    if not navpoints:
        print('! ERROR! Could not extract any table of contents entries '
              'from "%s". Unable to generate a NCX file.' % nav_href)
        return opftree

    try:
        book_title = opftree.xpath('//dc:title/text()', namespaces=DCNS)[0]
    except IndexError:
        book_title = 'Untitled'
    try:
        book_lang = opftree.xpath(
            '//dc:language/text()', namespaces=DCNS
        )[0]
    except IndexError:
        book_lang = 'en'

    ncxroot = etree.Element(
        '{%s}ncx' % ncx, nsmap={None: ncx},
        attrib={'version': '2005-1',
                '{http://www.w3.org/XML/1998/namespace}lang': book_lang}
    )
    head = etree.SubElement(ncxroot, '{%s}head' % ncx)
    # dtb:uid content is filled in later by fix_ncx_dtd_uid()
    for meta_name, meta_content in (('dtb:uid', ''),
                                    ('dtb:depth', str(max_depth)),
                                    ('dtb:totalPageCount', '0'),
                                    ('dtb:maxPageNumber', '0')):
        etree.SubElement(head, '{%s}meta' % ncx,
                         attrib={'name': meta_name, 'content': meta_content})
    doctitle = etree.SubElement(ncxroot, '{%s}docTitle' % ncx)
    doctitle_text = etree.SubElement(doctitle, '{%s}text' % ncx)
    doctitle_text.text = book_title
    navmap = etree.SubElement(ncxroot, '{%s}navMap' % ncx)
    for navpoint in navpoints:
        navmap.append(navpoint)

    # Place the new NCX file next to the nav document, so the hrefs
    # copied straight out of the nav document keep pointing to the
    # right place without having to be rewritten.
    nav_dir_abs = os.path.dirname(nav_path_abs)
    ncx_abs_path = os.path.join(nav_dir_abs, 'epubQTools-toc.ncx')
    dedup_counter = 1
    while os.path.exists(ncx_abs_path):
        ncx_abs_path = os.path.join(
            nav_dir_abs, 'epubQTools-toc-%d.ncx' % dedup_counter
        )
        dedup_counter += 1
    with open(ncx_abs_path, 'wb') as f:
        f.write(etree.tostring(ncxroot, pretty_print=True,
                standalone=False, xml_declaration=True, encoding='utf-8'))
    ncx_href = os.path.relpath(ncx_abs_path, opf_dir_abs).replace('\\', '/')

    existing_ids = set(opftree.xpath('//*/@id'))
    ncx_id = 'ncx'
    id_suffix = 1
    while ncx_id in existing_ids:
        ncx_id = 'ncx-%d' % id_suffix
        id_suffix += 1
    ncx_manifest_item = etree.Element(
        '{http://www.idpf.org/2007/opf}item',
        attrib={'id': ncx_id, 'href': ncx_href,
                'media-type': 'application/x-dtbncx+xml'}
    )
    opftree.xpath('//opf:manifest', namespaces=OPFNS)[0].append(
        ncx_manifest_item
    )
    spine = opftree.xpath('//opf:spine', namespaces=OPFNS)[0]
    if not spine.get('toc'):
        spine.set('toc', ncx_id)
    print('* Generated NCX file "%s" from EPUB 3 navigation document '
          '"%s" (%d TOC entries).' % (ncx_href, nav_href, len(navpoints)))
    return opftree


# temporary directories in use (removed after an unexpected error) and
# books finished with problems (summary at the end of the batch)
open_tempdirs = []
problem_files = []


def finish_with_problems(f):
    print('FINISH (with PROBLEMS) qfix for: ' + f)
    # every call, also for books with the same name in another subfolder
    problem_files.append(f)


def write_atomically(output_filename, write):
    """Call write(path) for a temporary file next to output_filename and
    then move it into place, so an interrupted write (an error, a full
    disk or Ctrl+C) never leaves a truncated file behind and never
    destroys the previous version of output_filename."""
    out_dir = os.path.dirname(os.path.abspath(output_filename))
    fd, tmp = tempfile.mkstemp(dir=out_dir, prefix='.epubQTools-',
                               suffix='.tmp')
    os.close(fd)
    try:
        write(tmp)
        try:
            mode = os.stat(output_filename).st_mode & 0o7777
        except OSError:
            umask = os.umask(0)
            os.umask(umask)
            mode = 0o666 & ~umask
        os.chmod(tmp, mode)
        os.replace(tmp, output_filename)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def mimetype_problem(epub):
    """Describe what is wrong with the mimetype file of the opened EPUB
    (None if correct).

    OCF requires mimetype to be the first, uncompressed entry containing
    exactly 'application/epub+zip'.
    """
    infos = epub.infolist()
    if not infos or infos[0].filename != 'mimetype':
        return 'missing or not the first file in the archive'
    if infos[0].compress_type != zipfile.ZIP_STORED:
        return 'compressed'
    if epub.read(infos[0]) != b'application/epub+zip':
        return 'incorrect MIME type'
    return None


def rebuilt_container(epub):
    """New META-INF/container.xml for the opened EPUB when the existing
    one is missing or broken: None if it is fine, False if there is no
    OPF file to point to."""
    try:
        cr_tree = etree.fromstring(epub.read('META-INF/container.xml'))
        cr_tree.xpath('//cr:rootfile', namespaces=CRNS)[0].get('full-path')
        return None
    except Exception:
        pass
    for name in epub.namelist():
        if name.endswith('.opf'):
            cr_tree = etree.fromstring(
                read_resource('container.xml'))
            cr_tree.xpath('//cr:rootfile',
                          namespaces=CRNS)[0].set('full-path', name)
            return etree.tostring(cr_tree, pretty_print=True,
                                  standalone=False, xml_declaration=True,
                                  encoding='utf-8')
    return False


def strip_zip64_extra(extra):
    """Remove the Zip64 extra field: zipfile adds its own when needed."""
    out = b''
    i = 0
    while i + 4 <= len(extra):
        tag, size = struct.unpack('<HH', extra[i:i + 4])
        if tag != 1:
            out += extra[i:i + 4 + size]
        i += 4 + size
    return out


def repair_epub_structure(source_epub, output_filename):
    """Fix the mimetype file and a missing or broken
    META-INF/container.xml without unpacking the EPUB: every other entry
    is copied unchanged, in its original order and with its date,
    attributes, extra fields and comment, so are the archive comment,
    directories and duplicates. The output is written only when something
    needs fixing. Returns the list of fixed problems, or None when the
    EPUB has no OPF file."""
    with zipfile.ZipFile(source_epub) as zin:
        problems = []
        mime_problem = mimetype_problem(zin)
        if mime_problem:
            problems.append('mimetype file ' + mime_problem)
        container = rebuilt_container(zin)
        if container is False:
            return None
        if container:
            problems.append('missing or broken META-INF/container.xml')
        if not problems:
            return problems
        # read everything first: an unreadable (e.g. encrypted) entry
        # stops the repair before anything is written
        entries = [(i, zin.read(i)) for i in zin.infolist()
                   if i.filename != 'mimetype' and not (
                       container and
                       i.filename == 'META-INF/container.xml')]
        comment = zin.comment

    def write(path):
        with zipfile.ZipFile(path, 'w') as zout:
            zout.comment = comment
            zout.writestr(zipfile.ZipInfo('mimetype'),
                          b'application/epub+zip',
                          compress_type=zipfile.ZIP_STORED)
            for old, data in entries:
                new = zipfile.ZipInfo(old.filename, old.date_time)
                new.compress_type = old.compress_type
                new.comment = old.comment
                new.extra = strip_zip64_extra(old.extra)
                new.create_system = old.create_system
                new.internal_attr = old.internal_attr
                new.external_attr = old.external_attr
                zout.writestr(new, data)
            if container:
                zout.writestr('META-INF/container.xml', container,
                              compress_type=zipfile.ZIP_DEFLATED)
    write_atomically(output_filename, write)
    return problems


def unpack_epub(source_epub):
    epubzipfile = zipfile.ZipFile(source_epub)
    tempdir = tempfile.mkdtemp(suffix='', prefix='epubQTools-tmp-')
    open_tempdirs.append(tempdir)
    epubzipfile.extractall(tempdir)
    try:
        os.remove(os.path.join(tempdir, 'mimetype'))
    except OSError:
        pass
    for f in epubzipfile.namelist():
        if '../' in f:
            orgf = os.path.join(tempdir, f.replace('../', ''))
            newf = os.path.join(tempdir, os.path.relpath(f))
            shutil.move(orgf, newf)
    return tempdir


def pack_epub(output_filename, source_dir):
    write_atomically(output_filename,
                     lambda path: _pack_epub(path, source_dir))


def _pack_epub(output_filename, source_dir):
    with zipfile.ZipFile(output_filename, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
    relroot = source_dir
    with zipfile.ZipFile(output_filename, "a", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(source_dir):
            for f in files:
                filename = os.path.join(root, f)
                if os.path.isfile(filename):
                    arcname = os.path.join(os.path.relpath(root, relroot),
                                           f)
                    if sys.platform == 'darwin':
                        arcname = unicodedata.normalize('NFC', arcname)
                    z.write(filename, arcname)


def clean_temp(sourcedir):
    # remove only this temporary directory - removing every
    # 'epubQTools-tmp-*' directory broke other running instances
    if sourcedir in open_tempdirs:
        open_tempdirs.remove(sourcedir)
    if os.path.isdir(sourcedir):
        try:
            shutil.rmtree(sourcedir)
        except Exception:
            if sys.platform == 'win32':
                os.system('rmdir /S /Q \"{}\"'.format(sourcedir))
            else:
                raise


def find_roots(tempdir):
    global qfixerr
    try:
        cr_tree = etree.parse(os.path.join(tempdir, 'META-INF',
                                           'container.xml'))
        opf_path = cr_tree.xpath('//cr:rootfile',
                                 namespaces=CRNS)[0].get('full-path')
    except Exception:
        # try to find OPF file other way and rebuild META-INF/container.xml
        for r, d, fs in os.walk(tempdir):
            for f in fs:
                if f.endswith('.opf'):
                    reldir = os.path.relpath(r, tempdir)
                    if reldir == '.':
                        reldir = ''
                    cont_file = os.path.join(tempdir, 'META-INF',
                                             'container.xml')
                    opf_path = os.path.join(reldir, f)
                    cr_tree = etree.fromstring(
                        read_resource('container.xml')
                    )
                    cr_tree.xpath(
                        '//cr:rootfile',
                        namespaces=CRNS
                    )[0].set('full-path', opf_path)
                    if not os.path.exists(os.path.dirname(cont_file)):
                        os.makedirs(os.path.dirname(cont_file))
                    with open(cont_file, 'wb') as c:
                        c.write(
                            etree.tostring(
                                cr_tree,
                                pretty_print=True,
                                standalone=False,
                                xml_declaration=True,
                                encoding='utf-8'
                            )
                        )
                    return os.path.dirname(opf_path), opf_path, True
        print('! CRITICAL! Parsing container.xml failed. Not an EPUB file?')
        qfixerr = True
        return None, None, False
    return os.path.dirname(opf_path), opf_path, False


def find_xhtml_files(rootepubdir, opftree):
    global qfixerr
    try:
        xhtml_items = etree.XPath(
            '//opf:item[@media-type="application/xhtml+xml" or '
            '@media-type="text/html"]',
            namespaces=OPFNS
        )(opftree)
    except Exception:
        print('! ERROR! XHTML files not found...')
        qfixerr = True
    xhtml_files = []
    xhtml_file_paths = []
    for xhtml_item in xhtml_items:
        xhtml_files.append(os.path.join(rootepubdir, xhtml_item.get('href')))
        xhtml_file_paths.append(xhtml_item.get('href'))
    return xhtml_files, xhtml_file_paths


# letter-spaced words written with spaces, e.g. "t o  j e s t": letters
# apart by one space, words by two or more; at least two such words in a row
# (a new line in the source is not taken as a gap between words: it may also
# fall between two letters of a word); one-letter words ("w  l a s") belong
# to them too, but some word has more letters and all have at least four,
# so that "i  w domu" in ordinary text is not taken for letter-spaced words
_SPACED_LETTER = r'[^\W\d_]'
_SPACED_WORD = _SPACED_LETTER + r'(?:\s' + _SPACED_LETTER + r')*'
_SPACED_WORDS_GAP = r'[^\S\r\n\t]{2,}'
SPACED_WORDS = re.compile(r'(?<![^\W_])' + _SPACED_WORD + r'(?:'
                          + _SPACED_WORDS_GAP + _SPACED_WORD
                          + r')+(?![^\W_])')
SPACED_WORDS_GAP = re.compile(_SPACED_WORDS_GAP)
SINGLE_LETTER_GAP = re.compile(r'(?<=\s\w)\s+|(?<=^\w)\s+')


def are_spaced_words(text):
    words = [re.sub(r'\s', '', w) for w in SPACED_WORDS_GAP.split(text)]
    return (max(len(w) for w in words) >= 2
            and sum(len(w) for w in words) >= 4)


def keep_single_letters_with_next_word(text):
    """A non-breaking space after a single letter (a Polish conjunction).

    The gap between two letter-spaced words ("t o  j e s t") stays a gap
    between words: a non-breaking space and a space, so the words do not
    run together ("t o j e s t") and the line can break between them.
    """
    word_gaps = set()
    for m in SPACED_WORDS.finditer(text):
        if not are_spaced_words(m.group(0)):
            continue
        for g in SPACED_WORDS_GAP.finditer(m.group(0)):
            word_gaps.add((m.start() + g.start(), m.start() + g.end()))
    return SINGLE_LETTER_GAP.sub(
        lambda g: '\u00A0 ' if g.span() in word_gaps else '\u00A0', text)


def remove_marks_of_hyphenated_text(langs, hyphenators):
    """Remove the language marks (lang, xml:lang) that would stop Kindle
    from breaking words at the soft hyphens, and the marks that are wrong.

    Text in the language of the book gets no language, also inside the page
    (a wrapper <body><div xml:lang="pl-PL">, every paragraph <p
    lang="pl-PL"> of InDesign), so Kindle takes the language of the book
    metadata (Send to Kindle sets "en" for "pl") - a Kindle without a
    dictionary for the language of a paragraph ignores its soft hyphens. A
    page in another language keeps it when Kindle has a dictionary for it,
    or when there are no soft hyphens because epubQTools has none. Nothing
    is changed inside a quote in yet another language (a Polish word in an
    English quote keeps its language)."""
    book = primary_language(langs.book)

    def is_kept(lang):
        return lang in KINDLE_HYPHENATED or hyphenators.get(lang) is None

    base = primary_language(langs.base)
    base_kept = base != book and is_kept(base)
    marked = [el for el in langs.bodies + [langs.html]
              if language_mark(el) is not None]
    for i, el in enumerate(marked):
        # <html> with another language than its <body> goes too
        if not base_kept or el in langs.wrong or i and primary_language(
                language_mark(el)) != base:
            remove_language_mark(el)
    stack = [(body, base_kept) for body in langs.bodies]
    while stack:
        parent, in_kept = stack.pop()
        for el in parent.iterchildren('*'):
            if el not in langs.marks:
                stack.append((el, in_kept))
                continue
            lang = primary_language(langs.marks[el])
            if lang not in hyphenators:
                continue
            # the language of the book is needed again inside a page in
            # another one, if Kindle knows it
            kept = is_kept(lang) and (lang != book or in_kept)
            if not kept or el in langs.wrong:
                remove_language_mark(el)
            stack.append((el, kept or in_kept))


HEADINGS = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}


def in_heading(el):
    """Whether an element is a heading or is inside one."""
    while el is not None:
        if isinstance(el.tag, str) and etree.QName(el).localname in HEADINGS:
            return True
        el = el.getparent()
    return False


def hyphenate_and_fix_conjunctions(source_file, hyphen_mark, hyph,
                                   skip_hyph, book_lang=MY_LANGUAGE,
                                   centered=frozenset(), hyphen_min=None,
                                   wrong_langs=frozenset()):
    """Hyphenate the text and keep single letters with the next word.

    hyph hyphenates the text in the language of the book. A page in another
    language (see PageLanguages, also for wrong_langs) is hyphenated with
    the dictionary for that language, if there is one. Quotes in other
    languages inside a page are left as they are.

    Headings (h1-h6) and centered text (centered: the elements from
    centered_elements) are not hyphenated and their old soft hyphens are
    removed: a heading is short and a word split in it looks like a
    mistake, centered text has both edges ragged anyway."""
    langs = PageLanguages(source_file, book_lang, wrong_langs)
    page_lang = primary_language(langs.page)
    hyphenators = {primary_language(book_lang): hyph}
    if page_lang not in hyphenators:
        hyphenators[page_lang] = (
            None if skip_hyph else hyphenator_for(langs.page, hyphen_min)[0])

    def place_back(t, txt, is_pl):
        if is_pl:
            # single letters are kept with the next word in Polish texts
            # only, also when a paragraph starts with a single letter
            # (aesthetic reasons only)
            txt = keep_single_letters_with_next_word(txt)
        if t.is_text:
            t.getparent().text = txt
        elif t.is_tail:
            t.getparent().tail = txt

    if skip_hyph:
        # set correct xml:lang attribute for html tag: the reader hyphenates
        # the text itself (hyphens: auto) with a dictionary for this language
        for el in langs.wrong:
            remove_language_mark(el)
        remove_language_mark(langs.html)
        langs.html.set(XML_LANG, MY_LANGUAGE if is_polish(langs.base)
                       else langs.base)
    else:
        remove_marks_of_hyphenated_text(langs, hyphenators)

    for t in source_file.xpath('//xhtml:body//text()', namespaces=XHTMLNS):
        owner = text_owner(t)
        lang = primary_language(langs.of(owner))
        is_pl = lang == MY_LANGUAGE
        if in_heading(owner):
            place_back(t, t.replace(HYPHEN_MARK, ''), is_pl)
            continue
        if lang not in hyphenators:
            continue
        in_centered = bool(centered) and is_centered_text(t, centered)
        if skip_hyph or in_centered:
            place_back(t, t.replace(HYPHEN_MARK, ''), is_pl)
            continue
        text_hyph = hyphenators[lang]
        if text_hyph is None:
            # no dictionary for this page
            continue
        # not Polish: with combining marks inside words (e.g. Indic vowel
        # signs)
        word_re = POLISH_WORD_RE if is_pl else WORD_RE
        # a word with soft hyphens (of the publisher or of an earlier qfix)
        # is hyphenated anew as a whole: its parts hyphenated one by one
        # would get wrong hyphens
        newt = ''.join(text_hyph.inserted(w.replace(HYPHEN_MARK, ''),
                                          hyphen_mark)
                       for w in word_re.findall(t))
        # a soft hyphen next to a tag is kept: there the word goes on in
        # the next element ("kar\u00ad</em><em>miło"), and its parts are
        # hyphenated one by one
        if t.startswith(HYPHEN_MARK):
            newt = hyphen_mark + newt
        if t.endswith(HYPHEN_MARK) and len(t) > 1:
            newt += hyphen_mark
        place_back(t, newt, is_pl)
    return source_file


def fix_styles(source_file):
    try:
        links = etree.XPath(
            '//xhtml:link',
            namespaces=XHTMLNS
        )(source_file)
    except Exception:
        print('* No links found...')
    for link in links:
        if link.get('type') is None:
            link.set('type', 'text/css')
    return source_file


def fix_nav_in_cover_file(opftree, tempdir):

    def move_nav_to_new_toc(tempdir, cover_href, toc_href):
        print('* Moving problematic nav element from a cover file '
              'to a toc file...')
        cover_tree = etree.parse(os.path.join(tempdir, cover_href),
                                 parser=etree.XMLParser(
                                    recover=True))
        toc_tree = etree.parse(os.path.join(tempdir, toc_href),
                               parser=etree.XMLParser(
                                recover=True))
        # all navs: the toc and e.g. the landmarks added by qfix
        toc_body = etree.XPath('//xhtml:body',
                               namespaces=XHTMLNS)(toc_tree)[0]
        for nav in etree.XPath('//xhtml:nav',
                               namespaces=XHTMLNS)(cover_tree):
            remove_node(nav)
            toc_body.append(nav)
        with open(os.path.join(tempdir, cover_href),
                  'wb') as f:
            f.write(etree.tostring(
                cover_tree,
                pretty_print=True,
                xml_declaration=True,
                standalone=False,
                encoding="utf-8",
                doctype=set_dtd(opftree)
            ))
        with open(os.path.join(tempdir, toc_href),
                  'wb') as f:
            f.write(etree.tostring(
                toc_tree,
                pretty_print=True,
                xml_declaration=True,
                standalone=False,
                encoding="utf-8",
                doctype=set_dtd(opftree)
            ))
    if opftree.xpath('//opf:package', namespaces=OPFNS)[0].get(
        'version'
    ) != '3.0':
        return opftree
    reftocs = etree.XPath('//opf:reference[@type="toc"]',
                          namespaces=OPFNS)(opftree)
    refcovers = etree.XPath('//opf:reference[@type="cover"]',
                            namespaces=OPFNS)(opftree)
    if len(refcovers) != 1:
        return opftree
    else:
        cover_href = refcovers[0].get('href')
    if len(reftocs) != 1:
        return opftree
    else:
        toc_href = reftocs[0].get('href')
    # the nav would be moved to the file it is in (and doubled)
    if is_cover_file(toc_href, cover_paths(opftree)):
        return opftree
    items = etree.XPath('//opf:item', namespaces=OPFNS)(opftree)
    for i in items:
        if i.get('href') == cover_href and i.get('properties') == 'nav':
            i.attrib.pop('properties')
            for e in items:
                if e.get('href') == toc_href:
                    e.set('properties', 'nav')
                    move_nav_to_new_toc(tempdir, cover_href, toc_href)
                    break
            break
    return opftree


def ncx_href(opftree):
    """The href of the NCX file (relative to the OPF file), or None."""
    items = opftree.xpath(
        '//opf:item[@media-type="application/x-dtbncx+xml"]',
        namespaces=OPFNS)
    return items[0].get('href') if items else None


def ncx_targets(opftree, tempdir):
    """The files (paths relative to the OPF file) the chapters of the NCX
    point to, in the order of the NCX, and the number of chapters."""
    href = ncx_href(opftree)
    if href is None:
        return [], 0
    try:
        ncxtree = etree.parse(os.path.join(tempdir, href),
                              etree.XMLParser(recover=True))
    except (OSError, etree.Error):
        return [], 0
    if ncxtree.getroot() is None:
        return [], 0
    files = []
    points = ncxtree.xpath('//ncx:navMap//ncx:navPoint/ncx:content/@src',
                           namespaces=NCXNS)
    for src in points:
        path = unquote(src.split('#')[0])
        if path:
            path = posixpath.normpath(posixpath.join(
                posixpath.dirname(href), path))
            if path not in files:
                files.append(path)
    return files, len(points)


def links_to_book_files(xhtml_file, xhtml_file_path):
    """The links of an xhtml file to other files, as paths relative to
    the OPF file, or None when the file cannot be read."""
    try:
        tree = etree.parse(xhtml_file, parser=etree.XMLParser(recover=True))
    except (OSError, etree.Error):
        return None
    if tree.getroot() is None:
        return None
    links = []
    for href in tree.xpath('//xhtml:a/@href', namespaces=XHTMLNS):
        path = unquote(href.split('#')[0].strip())
        if not path or ':' in path:
            continue
        path = posixpath.normpath(posixpath.join(
            posixpath.dirname(xhtml_file_path), path))
        if path != posixpath.normpath(xhtml_file_path):
            links.append(path)
    return links


def spine_hrefs(opftree):
    """The hrefs of the pages of the book (the files of the spine), not
    e.g. a hidden EPUB 3 nav document."""
    return set(opftree.xpath(
        '//opf:manifest/opf:item[@id = //opf:spine/opf:itemref/@idref]'
        '/@href', namespaces=OPFNS))


def is_book_page(href, spine):
    """Whether an href (relative to the OPF file, maybe with a fragment)
    points to a page of the book."""
    path = posixpath.normpath(unquote(href.split('#')[0]))
    return any(posixpath.normpath(unquote(s)) == path for s in spine)


def cover_paths(opftree):
    """The files of the HTML cover from the guide (paths relative to the
    OPF file)."""
    hrefs = opftree.xpath('//opf:reference[@type="cover"]/@href',
                          namespaces=OPFNS)
    return {posixpath.normpath(unquote(h.split('#')[0])) for h in hrefs}


def is_cover_file(href, covers):
    """Whether an href (relative to the OPF file) is the HTML cover. A
    cover page may hold the hidden EPUB 3 nav (e.g. Albatros), which is
    not a TOC the reader can see."""
    return posixpath.normpath(unquote(href.split('#')[0])) in covers


def find_toc_by_links(opftree, tempdir, xhtml_files, xhtml_file_paths):
    """The href of an xhtml file which links to most of the chapters of
    the NCX (a table of contents in any language), or None."""
    files, chapters = ncx_targets(opftree, tempdir)
    spine = spine_hrefs(opftree)
    covers = cover_paths(opftree)
    for xhtml_file, xhtml_file_path in zip(xhtml_files, xhtml_file_paths):
        if xhtml_file_path not in spine or is_cover_file(xhtml_file_path,
                                                         covers):
            continue
        this = posixpath.normpath(unquote(xhtml_file_path))
        others = [f for f in files if f != this]
        if len(others) < TOC_MIN_FILES:
            continue
        links = links_to_book_files(xhtml_file, unquote(xhtml_file_path))
        if not links:
            continue
        # most of the chapters linked, but not many more links than
        # chapters (e.g. a page of notes links back to every note)
        linked = set(links)
        if (sum(f in linked for f in others) >=
                TOC_LINKED_SHARE * len(others) and
                len(links) <= 2 * chapters + TOC_MIN_FILES):
            return xhtml_file_path
    return None


def css_href_from(textdir, css_href, tempdir):
    """The href of a CSS file (relative to the OPF file) for an xhtml
    file in textdir (relative to the OPF file)."""
    href = os.path.join(
        os.path.relpath(tempdir, os.path.join(tempdir, textdir)),
        css_href).replace('\\', '/')
    # e.g. "../OEBPS/../styles/a.css" when the texts are outside the
    # folder of the OPF file
    return posixpath.normpath(href) if textdir.startswith('..') else href


def toc_title(book_lang):
    """The heading of a table of contents in the language of the book
    (English for a book without a language: its text is not Polish, or
    it would have "pl" by now)."""
    return TOC_TITLES.get(primary_language(book_lang), TOC_TITLES['en'])


def fix_html_toc(soup, tempdir, xhtml_files, xhtml_file_paths,
                 book_lang=''):
    reftocs = etree.XPath('//opf:reference[@type="toc"]',
                          namespaces=OPFNS)(soup)
    spine = spine_hrefs(soup)
    # a TOC which is not a page of the book (e.g. a hidden EPUB 3 nav
    # document) is never seen by the reader turning the pages
    if reftocs and not any(is_book_page(r.get('href', ''), spine)
                           for r in reftocs):
        print('* HTML TOC is not a page of the book. Looking for another...')
        for r in reftocs:
            remove_node(r)
        reftocs = []
    # the texts of the HTML cover are removed later, so a TOC in it (e.g.
    # its hidden EPUB 3 nav) would lose its texts: the nav goes to another
    # TOC page
    covers = cover_paths(soup)
    cover_tocs = [r for r in reftocs
                  if is_cover_file(r.get('href', ''), covers)]
    if cover_tocs:
        print('* HTML TOC is the HTML cover. Looking for another...')
        for r in cover_tocs:
            remove_node(r)
        reftocs = [r for r in reftocs if r not in cover_tocs]
    if len(reftocs) == 0:
        html_toc = None
        for xhtml_file, xhtml_file_path in zip(xhtml_files,
                                               xhtml_file_paths):
            if (not is_book_page(xhtml_file_path, spine) or
                    is_cover_file(xhtml_file_path, covers)):
                continue
            try:
                xhtmltree = etree.parse(xhtml_file,
                                        parser=etree.XMLParser(
                                            recover=True))
            except (etree.XMLSyntaxError, IOError):
                continue
            alltexts = etree.XPath('//text()', namespaces=XHTMLNS)(xhtmltree)
            alltext = ' '.join(alltexts)
            if alltext.find('Spis treści') != -1:
                html_toc = xhtml_file_path
                break
        if html_toc is None:
            html_toc = find_toc_by_links(soup, tempdir, xhtml_files,
                                         xhtml_file_paths)
        if html_toc is not None:
            newtocreference = etree.Element(
                '{http://www.idpf.org/2007/opf}reference', title='TOC',
                type='toc', href=html_toc
            )
        else:
            print('* Fix for a missing HTML TOC file. Generating a new TOC...')
            parser = etree.XMLParser(remove_blank_text=True)
            transform = etree.XSLT(etree.fromstring(
                read_resource('ncx2end-0.2.xsl')))
            toc_ncx_file = ncx_href(soup)
            if toc_ncx_file is None:
                return soup
            try:
                ncxtree = etree.parse(os.path.join(tempdir, toc_ncx_file),
                                      parser)
            except Exception:
                return soup
            result = transform(ncxtree, **{
                'contents-str': etree.XSLT.strparam(toc_title(book_lang))})
            # the paths in the NCX are relative to the NCX file, which
            # may be in another folder than the OPF file
            ncx_dir = posixpath.dirname(toc_ncx_file)

            def from_opf(src):
                path, sep, frag = src.partition('#')
                if path:
                    path = posixpath.normpath(posixpath.join(ncx_dir, path))
                return path, sep + frag

            ncx_contents = ncxtree.xpath('//ncx:content', namespaces=NCXNS)
            dirs = set(posixpath.dirname(from_opf(x.get('src', ''))[0])
                       for x in ncx_contents)
            # the new TOC goes to the folder of the texts when they all
            # are in one folder, otherwise next to the OPF file
            textdir = dirs.pop() if len(dirs) == 1 else ''
            for a in result.xpath('//xhtml:a', namespaces=XHTMLNS):
                if textdir:
                    a.set('href', posixpath.basename(a.get('href')))
                elif ncx_dir:
                    path, frag = from_opf(a.get('href', ''))
                    if path:
                        a.set('href', path + frag)
            head = result.xpath('//xhtml:head', namespaces=XHTMLNS)[0]
            # an NCX without docTitle text gives an empty <title>,
            # invalid in XHTML
            for title in result.xpath('//xhtml:title', namespaces=XHTMLNS):
                if not ''.join(title.itertext()).strip():
                    title.text = toc_title(book_lang)
            for ci in soup.xpath('//opf:item[@media-type="text/css"]',
                                 namespaces=OPFNS):
                head.append(etree.fromstring(
                    '<link href="%s" rel="stylesheet" type="text/css" />'
                    % css_href_from(textdir, ci.get('href'), tempdir)
                ))
            with open(os.path.join(tempdir, textdir, 'epubQTools-toc.xhtml'),
                      'wb') as f:
                f.write(etree.tostring(
                    result,
                    pretty_print=True,
                    xml_declaration=True,
                    standalone=False,
                    encoding="utf-8",
                    doctype=set_dtd(soup)
                ))
            newtocmanifest = etree.Element(
                '{http://www.idpf.org/2007/opf}item',
                attrib={'media-type': 'application/xhtml+xml',
                        'href': os.path.join(
                            textdir, 'epubQTools-toc.xhtml'
                        ).replace('\\', '/'),
                        'id': 'epubQTools-toc'}
            )
            soup.xpath('//opf:manifest',
                       namespaces=OPFNS)[0].append(newtocmanifest)
            newtocspine = etree.Element(
                '{http://www.idpf.org/2007/opf}itemref',
                idref='epubQTools-toc'
            )
            soup.xpath('//opf:spine', namespaces=OPFNS)[0].append(newtocspine)
            newtocreference = etree.Element(
                '{http://www.idpf.org/2007/opf}reference',
                title='TOC',
                type='toc',
                href=os.path.join(textdir,
                                  'epubQTools-toc.xhtml').replace('\\', '/')
            )
        try:
            soup.xpath('//opf:guide',
                       namespaces=OPFNS)[0].append(newtocreference)
        except IndexError:
            newguide = etree.Element('{http://www.idpf.org/2007/opf}guide')
            newguide.append(newtocreference)
            soup.xpath('//opf:package',
                       namespaces=OPFNS)[0].append(newguide)
    return soup


def has_epub_type(element, value):
    return value in element.get('{%s}type' % EPUBNS['epub'], '').split()


def fix_toc_landmark(opftree, rootepubdir, book_lang=''):
    """Point the "toc" landmark of the EPUB 3 navigation document to the
    HTML TOC of the guide. Send to Kindle takes the "Go to - Table of
    Contents" of an EPUB 3 book from the landmarks, not from the guide."""
    refs = opftree.xpath('//opf:reference[@type="toc"]/@href',
                         namespaces=OPFNS)
    spine = spine_hrefs(opftree)
    nav_item = find_epub3_nav_item(opftree)
    if not refs or not is_book_page(refs[0], spine) or nav_item is None:
        return
    toc_href = refs[0]
    nav_href = unquote(nav_item.get('href'))
    nav_path = os.path.join(rootepubdir, nav_href)
    try:
        navtree = etree.parse(nav_path,
                              etree.XMLParser(remove_blank_text=True))
    except (IOError, etree.XMLSyntaxError):
        return
    navs = navtree.xpath('//xhtml:nav', namespaces=XHTMLNS)
    if not navs:
        return
    path, sep, frag = toc_href.partition('#')
    href = quote(relative_href(posixpath.normpath(unquote(path)),
                               posixpath.dirname(nav_href),
                               rootepubdir)) + sep + frag
    x = '{%s}' % XHTMLNS['xhtml']
    landmarks = [n for n in navs if has_epub_type(n, 'landmarks')]
    if landmarks:
        tocs = [a for a in landmarks[0].iter(x + 'a')
                if has_epub_type(a, 'toc')]
        if tocs and is_book_page(
                resolve_href(nav_href, tocs[0].get('href', ''),
                             rootepubdir), spine):
            return
        if tocs:
            tocs[0].set('href', href)
            print('* Pointing the "toc" landmark to the HTML TOC...')
        else:
            ol = landmarks[0].find(x + 'ol')
            if ol is None:
                ol = etree.SubElement(landmarks[0], x + 'ol')
            a = etree.SubElement(etree.SubElement(ol, x + 'li'), x + 'a',
                                 href=href)
            a.set('{%s}type' % EPUBNS['epub'], 'toc')
            a.text = toc_title(book_lang)
            print('* Adding the HTML TOC to the landmarks...')
    else:
        # Kindle ignores the hidden attribute (see the page-list)
        nav = etree.Element(x + 'nav', hidden='hidden', style='display:none')
        nav.set('{%s}type' % EPUBNS['epub'], 'landmarks')
        a = etree.SubElement(etree.SubElement(
            etree.SubElement(nav, x + 'ol'), x + 'li'), x + 'a', href=href)
        a.set('{%s}type' % EPUBNS['epub'], 'toc')
        a.text = toc_title(book_lang)
        tocnav = [n for n in navs if has_epub_type(n, 'toc')]
        (tocnav or navs)[0].addnext(nav)
        print('* Adding landmarks with the HTML TOC...')
    with open(nav_path, 'wb') as f:
        f.write(etree.tostring(navtree, pretty_print=True,
                               xml_declaration=True, encoding='utf-8'))


def fix_mismatched_covers(opftree, tempdir):
    global qfixerr
    refcvs = opftree.xpath('//opf:reference[@type="cover"]', namespaces=OPFNS)
    if len(refcvs) > 1:
        print('! ERROR! Too many cover references in OPF. Giving up...')
        qfixerr = True
        return opftree
    try:
        cover_xhtml_file = os.path.join(tempdir, refcvs[0].get('href'))
    except Exception:
        print('! ERROR! HTML cover reference not found. Giving up...')
        qfixerr = True
        return opftree
    try:
        xhtmltree = etree.parse(cover_xhtml_file,
                                parser=etree.XMLParser(
                                    recover=True))
    except Exception:
        print('! WARNING! Unable to parse HTML cover file. Giving up...')
        qfixerr = True
        return opftree
    if not etree.tostring(xhtmltree):
        print('* HTML cover file is empty...')
        qfixerr = True
        return opftree
    allimgs = etree.XPath('//xhtml:img', namespaces=XHTMLNS)(xhtmltree)
    if not allimgs:
        allsvgimgs = etree.XPath('//svg:image', namespaces=SVGNS)(xhtmltree)
        len_svg_images = len(allsvgimgs)
    else:
        len_svg_images = 0
    if len(allimgs) > 1:
        new_docs = split_extra_cover_images(allimgs, opftree)
        if new_docs:
            write_cover_xhtml(xhtmltree, cover_xhtml_file, opftree)
            add_cover_image_pages(new_docs, refcvs[0].get('href'), opftree,
                                  tempdir)
    if len(allimgs) != 1 and len_svg_images != 1:
        print('! ERROR! HTML cover should have only one image. Giving up...')
        qfixerr = True
        return opftree
    if allimgs:
        html_cover_img_file = allimgs[0].get('src').split('/')[-1]
    elif allsvgimgs:
        html_cover_img_file = allsvgimgs[0].get(
            '{http://www.w3.org/1999/xlink}href'
        ).split('/')[-1]
    try:
        meta_cover_id = opftree.xpath(
            '//opf:meta[@name="cover"]',
            namespaces=OPFNS
        )[0].get('content')
    except IndexError:
        meta_cover_id = ''
    try:
        meta_cover_image_file = opftree.xpath(
            '//opf:item[@id="' + meta_cover_id + '"]',
            namespaces=OPFNS
        )[0].get('href').split('/')[-1]
    except IndexError:
        if html_cover_img_file is not None:
            for i in opftree.xpath('//opf:item', namespaces=OPFNS):
                if html_cover_img_file in i.get('href'):
                    opftree = set_cover_meta_elem(opftree, i.get('id'))
        meta_cover_image_file = html_cover_img_file
    if html_cover_img_file != meta_cover_image_file:
        print('* Mismatched meta and HTML covers. Fixing...')
        if allimgs:
            img, attr = allimgs[0], 'src'
        else:
            img, attr = allsvgimgs[0], '{http://www.w3.org/1999/xlink}href'
        img.set(attr, img.get(attr).replace(
            html_cover_img_file, meta_cover_image_file))
        write_cover_xhtml(xhtmltree, cover_xhtml_file, opftree)
    return opftree


def write_cover_xhtml(xhtmltree, cover_xhtml_file, opftree):
    with open(cover_xhtml_file, 'wb') as f:
        f.write(etree.tostring(
            xhtmltree,
            pretty_print=True,
            xml_declaration=True,
            standalone=False,
            encoding='utf-8',
            doctype=set_dtd(opftree))
        )


def split_extra_cover_images(allimgs, opftree):
    """In an HTML cover with several <img> keep only the meta cover image and
    move every other image (with its wrapper, e.g. <div class="img">) to its
    own copy of the cover document. Returns the list of new documents (in
    order) and leaves allimgs with the kept image only, or returns None
    (nothing changed) unless exactly one image is the meta cover."""
    meta = opftree.xpath('//opf:meta[@name="cover"]', namespaces=OPFNS)
    if not meta:
        return None
    items = opftree.xpath('//opf:item[@id=$id]', namespaces=OPFNS,
                          id=meta[0].get('content'))
    if not items:
        return None
    meta_file = items[0].get('href').split('/')[-1]
    keep = [i for i in allimgs
            if (i.get('src') or '').split('/')[-1] == meta_file]
    if len(keep) != 1:
        return None
    root = keep[0].getroottree().getroot()
    new_docs = []
    for img in allimgs:
        if img is keep[0]:
            continue
        # move the wrapper which contains only this image
        node = img
        parent = node.getparent()
        while (len(parent) == 1 and not (parent.text or '').strip() and
               etree.QName(parent).localname not in ('body', 'html')):
            node = parent
            parent = node.getparent()
        remove_node(node)
        node.tail = None
        doc = copy.deepcopy(root)
        body = doc.find('{http://www.w3.org/1999/xhtml}body')
        for child in list(body):
            body.remove(child)
        body.text = None
        body.append(node)
        new_docs.append(doc)
    allimgs[:] = keep
    return new_docs


def add_cover_image_pages(new_docs, cover_href, opftree, tempdir):
    """Save documents split from the HTML cover next to it and add them to
    the manifest and to the spine right after the cover."""
    cover_href = cover_href.split('#')[0]
    cover_dir, cover_name = posixpath.split(cover_href)
    stem, ext = os.path.splitext(cover_name)
    manifest = opftree.xpath('//opf:manifest', namespaces=OPFNS)[0]
    spine = opftree.xpath('//opf:spine', namespaces=OPFNS)[0]
    ids = set(opftree.xpath('//opf:item/@id', namespaces=OPFNS))
    cover_ids = opftree.xpath('//opf:item[@href=$href]/@id',
                              namespaces=OPFNS, href=cover_href)
    position = 0
    for index, itemref in enumerate(spine):
        if cover_ids and itemref.get('idref') == cover_ids[0]:
            position = index + 1
    number = 2
    for doc in new_docs:
        while True:
            href = posixpath.join(cover_dir,
                                  '%s-image%d%s' % (stem, number, ext))
            item_id = 'epubQTools-cover-image%d' % number
            number += 1
            if (item_id not in ids and
                    not os.path.exists(os.path.join(tempdir, href))):
                break
        write_cover_xhtml(doc, os.path.join(tempdir, href), opftree)
        etree.SubElement(manifest, '{http://www.idpf.org/2007/opf}item',
                         id=item_id, href=href,
                         attrib={'media-type': 'application/xhtml+xml'})
        itemref = etree.Element('{http://www.idpf.org/2007/opf}itemref',
                                idref=item_id)
        spine.insert(position, itemref)
        position += 1
        print('* Moved extra image from HTML cover to: ' + href)


def set_cover_guide_ref(_xhtml_files, _itemcoverhref, _xhtml_file_paths,
                        _soup):
    def is_cover_src(src):
        # compare whole file names, so e.g. "backcover.jpg" is not taken
        # for "cover.jpg"
        if src is None:
            return False
        return (os.path.basename(src) == os.path.basename(_itemcoverhref) or
                src.lower().find('okladka_fmt') != -1)

    cover_file = None
    for xhtml_file in _xhtml_files:
        xhtmltree = etree.parse(xhtml_file,
                                parser=etree.XMLParser(
                                    recover=True))

        allimgs = etree.XPath('//xhtml:img', namespaces=XHTMLNS)(xhtmltree)
        allsvgimgs = etree.XPath('//svg:image', namespaces=SVGNS)(xhtmltree)
        srcs = [img.get('src') for img in allimgs] + [
            svgimg.get('{http://www.w3.org/1999/xlink}href')
            for svgimg in allsvgimgs
        ]
        if any(is_cover_src(src) for src in srcs):
            cover_file = xhtml_file
            break
    if cover_file is not None:
        for xhtml_file_path in _xhtml_file_paths:
            if xhtml_file_path.find(os.path.basename(cover_file)) != -1:
                cover_file = xhtml_file_path
                break
        _newcoverreference = etree.Element(
            '{http://www.idpf.org/2007/opf}reference', title='Cover',
            type="cover", href=cover_file
        )
        _refcovers = etree.XPath('//opf:reference[@type="cover"]',
                                 namespaces=OPFNS)(_soup)
        try:
            if len(_refcovers) == 1:
                _refcovers[0].set('href', cover_file)
            else:
                _soup.xpath('//opf:guide',
                            namespaces=OPFNS)[0].append(_newcoverreference)
        except IndexError:
            newguide = etree.Element('{http://www.idpf.org/2007/opf}guide')
            newguide.append(_newcoverreference)
            _soup.xpath('//opf:package',
                        namespaces=OPFNS)[0].append(newguide)
    return _soup


def create_html_cover(opftree, tempdir, image_href):
    """Create an HTML cover page showing image_href (relative to the OPF)
    from the cover.xhtml template, next to most of the XHTML files. Add it
    to the manifest, first in the spine and as the guide cover reference.
    Returns the href of the new page."""
    xhtml_hrefs = opftree.xpath(
        '//opf:item[@media-type="application/xhtml+xml"]/@href',
        namespaces=OPFNS)
    textdir = (most_common([posixpath.dirname(h) for h in xhtml_hrefs])
               if xhtml_hrefs else '')
    ids = set(opftree.xpath('//opf:item/@id', namespaces=OPFNS))
    hrefs = set(opftree.xpath('//opf:item/@href', namespaces=OPFNS))
    number = 1
    while True:
        suffix = '' if number == 1 else str(number)
        href = posixpath.join(textdir, 'cover%s.xhtml' % suffix)
        item_id = 'epubQTools-cover' + suffix
        if (item_id not in ids and href not in hrefs and
                not os.path.exists(os.path.join(tempdir, *href.split('/')))):
            break
        number += 1
    doc = etree.fromstring(read_resource('cover.xhtml'))
    doc.find('.//{http://www.w3.org/1999/xhtml}img').set(
        'src', relative_href(image_href, textdir, tempdir))
    write_cover_xhtml(doc.getroottree(),
                      os.path.join(tempdir, *href.split('/')), opftree)
    etree.SubElement(opftree.xpath('//opf:manifest', namespaces=OPFNS)[0],
                     '{http://www.idpf.org/2007/opf}item', id=item_id,
                     href=href, attrib={'media-type': 'application/xhtml+xml'})
    opftree.xpath('//opf:spine', namespaces=OPFNS)[0].insert(
        0, etree.Element('{http://www.idpf.org/2007/opf}itemref',
                         idref=item_id))
    reference = etree.Element('{http://www.idpf.org/2007/opf}reference',
                              type='cover', title='Cover', href=href)
    guides = opftree.xpath('//opf:guide', namespaces=OPFNS)
    if guides:
        guides[0].append(reference)
    else:
        etree.SubElement(opftree.xpath('//opf:package', namespaces=OPFNS)[0],
                         '{http://www.idpf.org/2007/opf}guide').append(
                             reference)
    print('* No HTML cover found. Creating HTML cover: ' + href)
    return href


def set_cover_meta_elem(_soup, _content):
    _metadatas = _soup.xpath('//opf:metadata', namespaces=OPFNS)
    _metacovers = _soup.xpath('//opf:meta[@name="cover"]', namespaces=OPFNS)
    if len(_metadatas) == 1 and len(_metacovers) == 0:
        _newmeta = etree.Element(
            '{http://www.idpf.org/2007/opf}meta',
            name='cover',
            content=_content
        )
        _metadatas[0].append(_newmeta)
    elif len(_metadatas) == 1 and len(_metacovers) == 1:
        _metacovers[0].set('content', _content)
    return _soup


def force_cover_find(_soup):
    print('* Trying to find cover image:', end=' ')
    images = etree.XPath('//opf:item[@media-type="image/jpeg"]',
                         namespaces=OPFNS)(_soup)
    imag = best_cover_image_item(images)
    if imag is not None:
        print('"%s" file found.' % os.path.basename(imag.get('href')).lower())
        return imag.get('href'), imag.get('id')
    print('NOT found!')
    return None, None


def _split_css_value_list(value_text):
    """Split a comma-separated CSS value (e.g. a font-family list) into
    its individual entries, respecting quoted strings so a comma inside
    a quoted family name is never mistaken for a separator."""
    entries = []
    current = []
    in_quote = None
    for ch in value_text:
        if in_quote:
            current.append(ch)
            if ch == in_quote:
                in_quote = None
        elif ch in ('"', "'"):
            in_quote = ch
            current.append(ch)
        elif ch == ',':
            entries.append(''.join(current).strip())
            current = []
        else:
            current.append(ch)
    if current:
        entries.append(''.join(current).strip())
    return [e for e in entries if e]


# CSS generic font-family keywords, plus the CSS-wide keywords that can
# legally stand alone as a font-family value. Everything else is a named
# font a Kindle/e-reader may simply not have installed, so it gets
# stripped rather than kept as a "fallback".
GENERIC_FONT_FAMILIES = {
    'serif', 'sans-serif', 'monospace', 'cursive', 'fantasy', 'system-ui',
    'inherit', 'initial', 'unset', 'revert', 'revert-layer',
}


def strip_named_fonts(cssrules):
    """Recursively drop every @font-face rule, and in font-family
    declarations elsewhere keep only generic CSS family keywords (e.g.
    'serif', 'sans-serif') - every named font is removed, not just the
    ones that were embedded, since a reader may not have any of them."""
    for rule in list(cssrules):
        if rule.type == rule.FONT_FACE_RULE:
            cssrules.remove(rule)
        elif rule.type == rule.STYLE_RULE:
            prop = rule.style.getProperty('font-family')
            if prop is not None:
                kept = [e for e in _split_css_value_list(prop.value)
                        if e.strip().lower() in GENERIC_FONT_FAMILIES]
                if kept:
                    rule.style.setProperty('font-family', ', '.join(kept),
                                           prop.priority)
                else:
                    rule.style.removeProperty('font-family')
        elif hasattr(rule, 'cssRules'):
            strip_named_fonts(rule.cssRules)


def remove_fonts(opftree, rootepubdir):
    print('* Removing all fonts...')
    for i in opftree.xpath('//opf:item[@href]', namespaces=OPFNS):
        if (i.get('href').lower().endswith('.otf') or
                i.get('href').lower().endswith('.ttf')):
            remove_node(i)
            os.remove(os.path.join(rootepubdir, i.get('href')))
    print('* Removing all named fonts from CSS files (keeping only '
          'generic families: serif, sans-serif, monospace, cursive, '
          'fantasy, system-ui)...')
    cssitems = opftree.xpath('//opf:item[@media-type="text/css"]',
                             namespaces=OPFNS)
    for c in cssitems:
        css_path = os.path.join(rootepubdir, c.get('href'))
        try:
            with open(css_path, 'r', encoding='utf-8') as cf:
                css_text = cf.read()
        except IOError as e:
            print('! WARNING! Unable to read CSS file "%s": %s' %
                  (c.get('href'), e))
            continue
        sheet = css_parser.parseString(css_text, validate=False)
        strip_named_fonts(sheet.cssRules)
        try:
            with open(css_path, 'wb') as cf:
                cf.write(sheet.cssText)
        except IOError as e:
            print('! WARNING! Unable to write CSS file "%s": %s' %
                  (c.get('href'), e))
    return opftree


def html_cover_image_hrefs(opftree, tempdir):
    """Return OPF-relative hrefs of the images in the HTML cover."""
    refcvs = opftree.xpath('//opf:reference[@type="cover"]', namespaces=OPFNS)
    if len(refcvs) != 1 or not refcvs[0].get('href'):
        return []
    cover_href = refcvs[0].get('href').split('#')[0]
    try:
        xhtmltree = etree.parse(os.path.join(tempdir, cover_href),
                                parser=etree.XMLParser(recover=True))
    except Exception:
        return []
    srcs = etree.XPath('//xhtml:img/@src', namespaces=XHTMLNS)(xhtmltree)
    srcs += [
        i.get('{http://www.w3.org/1999/xlink}href')
        for i in etree.XPath('//svg:image', namespaces=SVGNS)(xhtmltree)
    ]
    cover_dir = posixpath.dirname(cover_href)
    return [posixpath.normpath(posixpath.join(cover_dir, s))
            for s in srcs if s]


def correct_mime_types(_soup):
    _items = etree.XPath('//opf:item[@href]', namespaces=OPFNS)(_soup)
    for _item in _items:
        if (
                (_item.get('href').lower().endswith('.otf') or
                    _item.get('href').lower().endswith('.ttf')) and
                _item.get('media-type') != 'application/font-sfnt'
        ):
            print('* Setting correct mime type "application/font-sfnt" '
                  'for font "%s"' % _item.get('href'))
            _item.set('media-type', 'application/font-sfnt')
        elif _item.get('media-type').lower() == 'text/html':
            _item.set('media-type', 'application/xhtml+xml')
    return _soup


def move_metadata_namespaces(soup):
    """Move dc and opf namespace declarations up to <metadata>.

    Old Sigil versions declare xmlns:dc (and xmlns:opf) on every metadata
    element, e.g. <dc:language xmlns:dc="...">pl</dc:language>. Send to
    Kindle makes a fixed layout book from such an OPF. Other namespace
    declarations are left alone, since they may be used only in attribute
    values like xsi:type="dcterms:W3CDTF".
    """
    ns = {'dc': DCNS['dc'], 'opf': OPFNS['opf']}
    for metadata in soup.xpath('//opf:metadata', namespaces=OPFNS):
        # lxml nsmap includes inherited declarations, so look for the
        # declarations of descendants in the serialized subtree
        xml = etree.tostring(metadata)
        if not re.search(rb'\sxmlns:(?:dc|opf)=',
                         xml[xml.index(b'>') + 1:]):
            continue
        print('* Moving namespace declarations of metadata elements '
              'to <metadata>...')
        top = {p: u for p, u in ns.items() if metadata.nsmap.get(p) != u}
        keep = {p for el in metadata.iter(tag=etree.Element)
                for p in el.nsmap if p is not None and p not in ns}
        etree.cleanup_namespaces(metadata, top_nsmap=top,
                                 keep_ns_prefixes=keep)
    return soup


def parsed_pages(xhtml_files):
    """The parsed xhtml files, without those that cannot be read."""
    for xhfile in xhtml_files:
        try:
            tree = etree.parse(xhfile, parser=etree.XMLParser(recover=True))
        except (OSError, etree.Error):
            continue
        if tree.getroot() is not None:
            yield tree


def book_texts(xhtml_files):
    """The texts of the bodies of the xhtml files."""
    for tree in parsed_pages(xhtml_files):
        for body in tree.xpath('//xhtml:body', namespaces=XHTMLNS):
            yield from body.itertext()


def remove_package_xml_lang(opftree):
    """Remove xml:lang from <package> of an EPUB 2 OPF: only EPUB 3 allows
    it there (EpubCheck: 'attribute "xml:lang" not allowed here'). The
    language of the book stays in dc:language."""
    package = opftree.xpath('//opf:package', namespaces=OPFNS)[0]
    xml_lang = '{http://www.w3.org/XML/1998/namespace}lang'
    if xml_lang in package.attrib:
        del package.attrib[xml_lang]
        print('* Removed xml:lang from <package> (not allowed in EPUB 2)...')


def fix_various_opf_problems(soup, tempdir, xhtml_files,
                             xhtml_file_paths):

    soup = correct_mime_types(soup)
    soup = move_metadata_namespaces(soup)

    # remove multiple dc:language
    lang_counter = 0
    for lang in soup.xpath("//dc:language", namespaces=DCNS):
        lang_counter = lang_counter + 1
        if lang_counter > 1:
            print('* Removing multiple language definitions...')
            lang.getparent().remove(lang)

    # remove all attributes from dc:language, but only when the book's
    # language is NOT on the exempt list (LANGS_EXEMPT_FROM_ATTR_STRIP)
    for lang in soup.xpath("//dc:language", namespaces=DCNS):
        if lang.attrib and not is_lang_exempt_from_attr_strip(lang.text):
            print('* Removing all attributes from dc:language...')
            for attr in list(lang.attrib):
                del lang.attrib[attr]

    # Polish (also written as pl-PL, pol etc.) becomes "pl"; no language
    # becomes "pl" only when the text is Polish, otherwise "und" (empty)
    # or stays (und, zxx, mul); another language is kept unless the text
    # is Polish
    for lang in soup.xpath("//dc:language", namespaces=DCNS):
        if is_polish(lang.text):
            if lang.text != MY_LANGUAGE:
                print('* Correcting book language to: ' + MY_LANGUAGE)
                lang.text = MY_LANGUAGE
        elif is_no_language(lang.text):
            if looks_polish(book_texts(xhtml_files)):
                print('* The text of the book is Polish. Correcting book '
                      'language to: ' + MY_LANGUAGE)
                lang.text = MY_LANGUAGE
            elif not (lang.text or '').strip():
                print('* Book language is empty and the text is not '
                      'Polish. Setting book language to: '
                      + UNKNOWN_LANGUAGE)
                lang.text = UNKNOWN_LANGUAGE
        elif looks_polish(book_texts(xhtml_files)):
            print('* The text of the book is Polish, not "%s". Correcting '
                  'book language to: %s' % (lang.text.strip(), MY_LANGUAGE))
            lang.text = MY_LANGUAGE

    # add missing dc:language: "pl" for a Polish text, otherwise "und"
    if len(soup.xpath("//dc:language", namespaces=DCNS)) == 0:
        new_lang = (MY_LANGUAGE if looks_polish(book_texts(xhtml_files))
                    else UNKNOWN_LANGUAGE)
        print('* Setting missing book language to: ' + new_lang)
        for metadata in soup.xpath("//opf:metadata", namespaces=OPFNS):
            newlang = etree.Element(
                '{http://purl.org/dc/elements/1.1/}language'
            )
            newlang.text = new_lang
            metadata.insert(0, newlang)

    # remove multiple meta covers, prefer the one pointing to the image
    # shown in the HTML cover, then the first one pointing to an image item
    metacovers = soup.xpath('//opf:meta[@name="cover"]', namespaces=OPFNS)
    if len(metacovers) > 1:
        html_imgs = html_cover_image_hrefs(soup, tempdir)
        img_hrefs = []
        for mc in metacovers:
            items = soup.xpath('//opf:item[@id=$id and '
                               'starts-with(@media-type, "image/")]',
                               namespaces=OPFNS, id=mc.get('content', ''))
            img_hrefs.append(
                posixpath.normpath(items[0].get('href')) if items else None
            )
        keep = metacovers[0]
        for mc, href in zip(metacovers, img_hrefs):
            if href is not None and href in html_imgs:
                keep = mc
                break
        else:
            for mc, href in zip(metacovers, img_hrefs):
                if href is not None:
                    keep = mc
                    break
        print('* Removing multiple meta cover definitions, keeping '
              '"%s"...' % keep.get('content'))
        for mc in metacovers:
            if mc is not keep:
                mc.getparent().remove(mc)

    # a meta cover pointing to no manifest item (e.g. content="") hides
    # the cover image from the search below: without a cover reference
    # remove it, so the cover is found as in a book without both
    metacovers = etree.XPath('//opf:meta[@name="cover"]',
                             namespaces=OPFNS)(soup)
    refcovers = etree.XPath('//opf:reference[@type="cover"]',
                            namespaces=OPFNS)(soup)
    if (len(metacovers) == 1 and len(refcovers) == 0 and
            not soup.xpath('//opf:item[@id=$id]', namespaces=OPFNS,
                           id=metacovers[0].get('content', ''))):
        print('* Removing meta cover pointing to no item ("%s")...'
              % metacovers[0].get('content', ''))
        metacovers[0].getparent().remove(metacovers[0])

    # add missing meta cover and cover reference guide element
    metacovers = etree.XPath('//opf:meta[@name="cover"]',
                             namespaces=OPFNS)(soup)
    refcovers = etree.XPath('//opf:reference[@type="cover"]',
                            namespaces=OPFNS)(soup)
    if len(metacovers) == 1 and len(refcovers) == 0:
        # set missing cover reference guide element
        itemcovers = etree.XPath(
            '//opf:item[@id="' + metacovers[0].get('content') + '"]',
            namespaces=OPFNS
        )(soup)
        print('* Defining cover guide element...')
        try:
            itemcoverhref = os.path.basename(itemcovers[0].get('href'))
            soup = set_cover_guide_ref(
                xhtml_files, itemcoverhref, xhtml_file_paths, soup
            )
        except IndexError:
            print('* No cover images found...')
        else:
            if (not etree.XPath('//opf:reference[@type="cover"]',
                                namespaces=OPFNS)(soup) and
                    itemcovers[0].get('media-type', '').startswith('image/')):
                create_html_cover(soup, tempdir, itemcovers[0].get('href'))
    elif len(metacovers) == 0 and len(refcovers) == 1:
        # set missing cover meta element
        cover_image = None
        try:
            coversoup = etree.parse(
                os.path.join(tempdir, refcovers[0].get('href')),
                parser=etree.XMLParser(recover=True)
            )
        except Exception:
            coversoup = None
        if etree.tostring(coversoup) is not None:
            imgs = etree.XPath('//xhtml:img',
                               namespaces=XHTMLNS)(coversoup)
            if len(imgs) == 1:
                cover_image = imgs[0].get('src')
            images = etree.XPath('//svg:image',
                                 namespaces=SVGNS)(coversoup)
            if len(imgs) == 0 and len(images) == 1:
                cover_image = images[0].get(
                    '{http://www.w3.org/1999/xlink}href'
                )
        else:
            imag_href, imag_id = force_cover_find(soup)
            if imag_href is not None and imag_id is not None:
                soup = set_cover_guide_ref(
                    xhtml_files, imag_href, xhtml_file_paths, soup
                )
                soup = set_cover_meta_elem(soup, imag_id)
            else:
                print('* No cover images found...')
        if cover_image is not None:
            cib = os.path.basename(cover_image)
            cov_img_id = None
            for item in soup.xpath('//opf:item', namespaces=OPFNS):
                if cib in item.get('href'):
                    cov_img_id = item.get('href')
                    break
            if cov_img_id is not None:
                soup = set_cover_meta_elem(soup, cov_img_id)

    elif len(metacovers) == 0 and len(refcovers) == 0:
        imag_href, imag_id = force_cover_find(soup)
        if imag_href is not None and imag_id is not None:
            soup = set_cover_guide_ref(
                xhtml_files, imag_href, xhtml_file_paths, soup
            )
            soup = set_cover_meta_elem(soup, imag_id)
        else:
            print('* No cover images found...')

    # remove calibre staff
    for meta in soup.xpath("//opf:meta[starts-with(@name, 'calibre')]",
                           namespaces=OPFNS):
        meta.getparent().remove(meta)

    # remove sigil version
    for meta in soup.xpath("//opf:meta[@name='Sigil version']",
                           namespaces=OPFNS):
        meta.getparent().remove(meta)

    for dcid in soup.xpath(
            "//dc:identifier[@opf:scheme='calibre']",
            namespaces={'dc': 'http://purl.org/dc/elements/1.1/',
                        'opf': 'http://www.idpf.org/2007/opf'}
    ):
        dcid.getparent().remove(dcid)

    # remove empty tours element
    for i in soup.xpath('//opf:tours', namespaces=OPFNS):
        if len(list(i)) == 0:
            remove_node(i)

    # remove OPF remainings in EPUB 3.0 files
    try:
        book_ver = soup.xpath(
            '//opf:package', namespaces=OPFNS
        )[0].get('version')
    except Exception:
        print("! No EPUB version found...")
        return soup
    if not book_ver == '3.0':
        remove_package_xml_lang(soup)
        return soup
    opfmetadata = soup.xpath('//opf:metadata', namespaces=OPFNS)[0]
    creators = soup.xpath('//dc:creator', namespaces=DCNS)
    counter = 0
    for c in creators:
        counter += 1
        if c.get('{http://www.idpf.org/2007/opf}role'):
            opf_role = c.get('{http://www.idpf.org/2007/opf}role')
            new_role = etree.Element(
                'meta',
                attrib={'refines': '#' + opf_role + str(counter),
                        'property': 'role',
                        'scheme': 'marc:relators'}
            )
            new_role.text = opf_role
            c.set('id', opf_role + str(counter))
            c.attrib.pop('{http://www.idpf.org/2007/opf}role')
            opfmetadata.append(new_role)
        if c.get('{http://www.idpf.org/2007/opf}file-as'):
            opf_file_as = c.get('{http://www.idpf.org/2007/opf}file-as')
            if c.get('id'):
                new_file_as = etree.Element(
                    'meta',
                    attrib={'refines': '#' + c.get('id'),
                            'property': 'file-as'}
                )
                new_file_as.text = opf_file_as
                c.attrib.pop('{http://www.idpf.org/2007/opf}file-as')
                opfmetadata.append(new_file_as)
            else:
                c.attrib.pop('{http://www.idpf.org/2007/opf}file-as')
    for i in soup.xpath('//dc:identifier', namespaces=DCNS):
        if i.text is None:
            continue
        scheme = i.get('{http://www.idpf.org/2007/opf}scheme')
        if scheme:
            if i.text.startswith('urn:'):
                i.attrib.pop('{http://www.idpf.org/2007/opf}scheme')
            else:
                i.text = 'urn:' + scheme.lower() + ':' + i.text
                i.attrib.pop('{http://www.idpf.org/2007/opf}scheme')
    return remove_orphan_refining_metas(soup)


# EPUB 3 meta properties valid only as refinements of the given elements
REFINING_PROPERTIES = {
    'identifier-type': ('identifier', 'source'),
    'role': ('creator', 'contributor', 'publisher'),
    'title-type': ('title',),
    'source-of': ('source',),
    'collection-type': ('meta',),
    'group-position': ('meta',),
}


def is_orphan_file_as(node):
    return (node is not None and etree.QName(node).localname == 'meta' and
            node.get('property') == 'file-as' and
            node.get('refines') is None and (node.text or '').strip())


def restore_orphan_contributor(soup, role):
    """Rebuild a dc:contributor deleted together with its id, from an orphan
    'role' meta and an orphan 'file-as' meta next to it ('Surname, First'),
    e.g. 'Kowalski, Jan' + 'bkd'. Return True on success."""
    file_as = role.getprevious()
    if not is_orphan_file_as(file_as):
        file_as = role.getnext()
        if not is_orphan_file_as(file_as):
            return False
    sort_name = file_as.text.strip()
    surname, _, first = sort_name.partition(',')
    name = ' '.join(p for p in (first.strip(), surname.strip()) if p)
    counter = 1
    while soup.xpath('//*[@id=$id]', id='contrib%d' % counter):
        counter += 1
    cid = 'contrib%d' % counter
    contributor = etree.Element('{http://purl.org/dc/elements/1.1/}'
                                'contributor', attrib={'id': cid})
    contributor.text = name
    first_meta = file_as if file_as.getnext() is role else role
    previous = first_meta.getprevious()
    contributor.tail = (previous.tail if previous is not None else
                        first_meta.tail)
    first_meta.addprevious(contributor)
    for meta in (file_as, role):
        meta.set('refines', '#' + cid)
    if role.get('scheme') is None:
        role.set('scheme', 'marc:relators')
    print('* Restoring orphan contributor: %s (%s)' %
          (name, (role.text or '').strip()))
    return True


def remove_orphan_refining_metas(soup):
    """Remove EPUB 3 metas like 'role' or 'identifier-type' that refine
    nothing or an element of a wrong kind (epubcheck RSC-005), e.g. leftovers
    of a deleted dc:contributor. A contributor is restored instead when its
    orphan 'role' and 'file-as' metas are both left."""
    for meta in soup.xpath('//opf:metadata/opf:meta[@property]',
                           namespaces=OPFNS):
        allowed = REFINING_PROPERTIES.get(meta.get('property'))
        if allowed is None:
            continue
        if (meta.get('property') == 'role' and meta.get('refines') is None
                and restore_orphan_contributor(soup, meta)):
            continue
        refines = meta.get('refines', '')
        target = None
        if refines.startswith('#'):
            found = soup.xpath('//opf:metadata/*[@id=$id]',
                               namespaces=OPFNS, id=refines[1:])
            target = found[0] if found else None
        if (target is not None and
                etree.QName(target).localname in allowed):
            continue
        print('* Removing orphan meta property="%s": %s' %
              (meta.get('property'), (meta.text or '').strip()))
        remove_node(meta)
    return soup


def fix_meta_cover_order(soup):
    # name='cover' should be before content attribute
    for cover in soup.xpath('//opf:meta[@name="cover" and @content]',
                            namespaces=OPFNS):
        cover.set('content', cover.attrib.pop('content'))
    return soup


def fix_ncx_dtd_uid(opftree, tempdir):
    try:
        ncxfile = etree.XPath(
            '//opf:item[@media-type="application/x-dtbncx+xml"]',
            namespaces=OPFNS
        )(opftree)[0].get('href')
    except IndexError:
        return opftree
    try:
        ncxtree = etree.parse(os.path.join(tempdir, ncxfile))
    except Exception:
        return opftree
    # remove empty dc:identifiers
    for i in opftree.xpath('//dc:identifier', namespaces=DCNS):
        if i.text is None:
            i.getparent().remove(i)
    uniqid = opftree.xpath('//opf:package',
                           namespaces=OPFNS)[0].get('unique-identifier')
    try:
        dc_identifier = opftree.xpath(
            '//dc:identifier[@id="' + str(uniqid) + '"]/text()',
            namespaces=DCNS
        )[0]
    except IndexError:
        uniqid = None
        id_found = False
    if uniqid is None:
        dcidentifiers = opftree.xpath('//dc:identifier', namespaces=DCNS)
        for dcid in dcidentifiers:
            if dcid.get('id') is not None:
                opftree.xpath('//opf:package', namespaces=OPFNS)[0].set(
                    'unique-identifier', dcid.get('id')
                )
                uniqid = dcid.get('id')
                id_found = True
                break
        if not id_found:
            # find first UUID URN-based unique identifier
            for dcid in opftree.xpath("//dc:identifier", namespaces=DCNS):
                if 'urn:uuid:' in str(dcid.text):
                    dcid.set('id', 'BookId')
                    opftree.xpath('//opf:package', namespaces=OPFNS)[0].set(
                        'unique-identifier', 'BookId'
                    )
                    uniqid = 'BookId'
                    break
            # find other dc:identifier if UUID not found
            for dcid in opftree.xpath("//dc:identifier", namespaces=DCNS):
                dcid.set('id', 'BookId')
                opftree.xpath('//opf:package', namespaces=OPFNS)[0].set(
                    'unique-identifier', 'BookId'
                )
                uniqid = 'BookId'
                break
    try:
        dc_identifier = opftree.xpath(
            '//dc:identifier[@id="' + str(uniqid) + '"]/text()',
            namespaces=DCNS
        )[0]
    except IndexError:
        return opftree
    try:
        metadtd = etree.XPath('//ncx:meta[@name="dtb:uid"]',
                              namespaces=NCXNS)(ncxtree)[0]
    except IndexError:
        newmetadtd = etree.Element(
            '{http://www.daisy.org/z3986/2005/ncx/}meta',
            attrib={'name': 'dtb:uid', 'content': ''}
        )
        heads = ncxtree.xpath('//ncx:head', namespaces=NCXNS)
        if heads:
            head = heads[0]
        else:
            # old Instapaper books have an NCX file without <head>
            head = etree.Element('{http://www.daisy.org/z3986/2005/ncx/}head')
            ncxtree.getroot().insert(0, head)
        head.append(newmetadtd)
        metadtd = etree.XPath('//ncx:meta[@name="dtb:uid"]',
                              namespaces=NCXNS)(ncxtree)[0]
    if metadtd.get('content') != dc_identifier:
        metadtd.set('content', dc_identifier)
    with open(os.path.join(tempdir, ncxfile), 'wb') as f:
        f.write(etree.tostring(ncxtree.getroot(), pretty_print=True,
                xml_declaration=True, encoding='utf-8', standalone=False))
    return opftree


def append_reset_css(source_file, xhtml_file, opf_path, opftree):
    try:
        heads = etree.XPath(
            '//xhtml:head',
            namespaces=XHTMLNS
        )(source_file)
    except Exception:
        print('* No head found...')
    for ci in opftree.xpath('//opf:item[@media-type="text/css"]',
                            namespaces=OPFNS):
        if 'epubQTools-reset.css' in ci.get('href'):
            rqcss = ci.get('href')
            break
    heads[0].append(etree.fromstring(
        '<link href="%s" rel="stylesheet" type="text/css" />'
        % os.path.join(os.path.relpath(opf_path, os.path.dirname(xhtml_file)),
                       rqcss).replace('\\', '/')
    ))
    return source_file


def append_hyphen_css_file(opftree, tempdir):
    """Reset CSS with 'hyphens: manual' only (used with --skip-reset-css when
    the book was hyphenated) - book CSS files are not modified."""
    cssitems = opftree.xpath('//opf:item[@media-type="text/css"]',
                             namespaces=OPFNS)
    for c in cssitems:
        if 'epubQTools-reset.css' in c.get('href'):
            return opftree, True
    if len(cssitems) > 0 and all(
        os.path.dirname(x.get('href')) == os.path.dirname(
            cssitems[0].get('href')
        ) for x in cssitems
    ):
        cssdir = os.path.dirname(cssitems[0].get('href'))
    else:
        cssdir = ''
    with open(os.path.join(tempdir, cssdir, 'epubQTools-reset.css'), 'w') as f:
        f.write('* { adobe-hyphenate: explicit !important;\r\n'
                'hyphens: manual !important;\r\n'
                '-epub-hyphens: manual !important;\r\n'
                '-webkit-hyphens: manual !important;\r\n'
                '-moz-hyphens: manual !important; }')
    newcssmanifest = etree.Element(
        '{http://www.idpf.org/2007/opf}item',
        attrib={'media-type': 'text/css',
                'href': os.path.join(
                    cssdir,
                    'epubQTools-reset.css'
                ).replace('\\', '/'),
                'id': 'epubQTools-reset'}
    )
    opftree.xpath('//opf:manifest',
                  namespaces=OPFNS)[0].append(newcssmanifest)
    return opftree, False


RESET_HYPHENS_RE = re.compile(
    r'(?<![\w-])(adobe-hyphenate|-epub-hyphens|-webkit-hyphens|'
    r'-moz-hyphens|hyphens)(\s*:\s*)(auto|manual|explicit)\b')


def set_reset_css_hyphens(opftree, tempdir, auto):
    """Make the hyphenation of an epubQTools-reset.css that the book already
    has (from an earlier qfix) match this run: 'auto' when the book is not
    hyphenated (its soft hyphens are removed), otherwise 'manual' (the reader
    breaks words at the soft hyphens only). The rest of the file is kept.
    Returns True when the file was changed."""
    for c in opftree.xpath('//opf:item[@media-type="text/css"]',
                           namespaces=OPFNS):
        if 'epubQTools-reset.css' in c.get('href'):
            path = os.path.join(tempdir, c.get('href'))
            break
    else:
        return False
    if not os.path.isfile(path):
        return False
    with open(path, encoding='utf-8', newline='') as f:
        text = f.read()

    def value(m):
        if auto:
            new = 'auto'
        else:
            new = 'explicit' if m.group(1) == 'adobe-hyphenate' else 'manual'
        return m.group(1) + m.group(2) + new

    new_text = RESET_HYPHENS_RE.sub(value, text)
    if new_text == text:
        return False
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(new_text)
    print('* Changed hyphenation in "epubQTools-reset.css" to %s'
          % ('auto' if auto else 'manual'))
    return True


def most_common(lst):
    """Most frequent element; on a tie the one that occurs first, so the
    result does not depend on the string hash seed."""
    return Counter(lst).most_common(1)[0][0]


def append_reset_css_file(opftree, tempdir, del_fonts,
                          html_margin, skip_hyph):

    def splitkeepsep(s, sep):
        return reduce(lambda acc, elem: acc[:-1] + [acc[-1] + elem]
                      if elem == sep else acc + [elem],
                      re.split("(%s)" % re.escape(sep), s), [])

    is_reset_css = is_body_family = is_calibre_class = False
    ff = ''
    cssitems = opftree.xpath('//opf:item[@media-type="text/css"]',
                             namespaces=OPFNS)
    for c in cssitems:
        if 'epubQTools-reset.css' in c.get('href'):
            is_reset_css = True
            return opftree, is_reset_css
    try:
        for c in cssitems:
            if not is_body_family:
                with open(os.path.join(tempdir, c.get('href')), mode='r', 
                          encoding='utf-8') as f:
                    # print(repr(f.read()))
                    fs = f.read()
                    lis = splitkeepsep(fs, '}')
                    for e in lis:
                        if re.search(r'(^|,|\s+)\.calibre(\s+|,|{)', e):
                            is_calibre_class = True
                        if re.search(r'(^|,|\s+)body(\s+|,|{)', e):
                            try:
                                ff = re.search(
                                    r'font-family\s*:\s*(.*?)(;|})', e
                                ).group(1)
                                is_body_family = True
                            except Exception:
                                pass
                        # if ff != '':
                        #     break
        if not is_body_family:
            print('* Font-family for body or .calibre not found. Trying '
                  'to find the best font...')
            fflist = []
            for c in cssitems:
                with open(os.path.join(tempdir, c.get('href')), mode='r', 
                          encoding='utf-8') as f:
                    fs = f.read()
                    lis = splitkeepsep(fs, '}')
                    for e in lis:
                        if 'font-family' in e:
                            try:
                                fflist.append(re.search(
                                    r'font-family\s*:\s*(.+?)(;|})', e
                                ).group(1))
                            except Exception:
                                continue
            try:
                ff = most_common(fflist)
            except Exception:
                ff = ''
    except IndexError:
        is_reset_css = True
        return opftree, is_reset_css
    if ff != '':
        for c in cssitems:
            with open(os.path.join(tempdir, c.get('href')), mode='r+', 
                      encoding='utf-8') as f:
                fs = f.read()
                if del_fonts:
                    print('* Removing all @font-face rules...')
                    fs = re.sub(re.compile(
                        r'@font-face.*?\{.*?\}', re.DOTALL
                    ), '', fs)
                if is_calibre_class:
                    rule = 'body, .calibre {font-family: ' + ff + ' }\r\n'
                else:
                    rule = 'body {font-family: ' + ff + ' }\r\n'
                # @charset must stay the first rule of the style sheet
                charset = re.match(r'\ufeff?\s*@charset\s+["\'][^"\']*["\']\s*;',
                                   fs, re.IGNORECASE)
                if charset:
                    fs = (fs[:charset.end()] + '\r\n' + rule +
                          fs[charset.end():].lstrip('\r\n'))
                else:
                    fs = rule + fs
                f.seek(0)
                f.truncate()
                f.write(fs)

    if len(cssitems) > 0 and all(
        os.path.dirname(x.get('href')) == os.path.dirname(
            cssitems[0].get('href')
        ) for x in cssitems
    ):
        cssdir = os.path.dirname(cssitems[0].get('href'))
    else:
        cssdir = ''
    if ff != '':
        print('* Setting font-family for body to: %s' % ff)
        if is_calibre_class:
            bs = 'body, .calibre {font-family: %s }\r\n' % ff
        else:
            bs = 'body {font-family: %s }\r\n' % ff
    else:
        bs = ''
    if skip_hyph:
        hyphen_properties = '* { adobe-hyphenate: auto !important;\r\n' +\
                            'hyphens: auto !important;\r\n' +\
                            '-epub-hyphens: auto !important;\r\n' +\
                            '-webkit-hyphens: auto !important;\r\n' +\
                            '-moz-hyphens: auto !important; }'
    else:
        hyphen_properties = '* { adobe-hyphenate: explicit !important;\r\n' +\
                            'hyphens: manual !important;\r\n' +\
                            '-epub-hyphens: manual !important;\r\n' +\
                            '-webkit-hyphens: manual !important;\r\n' +\
                            '-moz-hyphens: manual !important; }'
    if html_margin is not None:
        bs = bs + 'html {margin-left: ' + html_margin + \
            'px !important; margin-right: ' + html_margin + \
            'px !important;} \r\n'
    with open(os.path.join(tempdir, cssdir, 'epubQTools-reset.css'), 'w') as f:
        f.write(bs +
                '@page { margin: 5pt; } \r\n'
                'body, body.calibre  { margin: 5pt; padding: 0; }\r\n'
                'p { margin-left: 0; margin-right: 0; '
                'font-size: 1em !important; }\r\n' +
                hyphen_properties)
    newcssmanifest = etree.Element(
        '{http://www.idpf.org/2007/opf}item',
        attrib={'media-type': 'text/css',
                'href': os.path.join(
                    cssdir,
                    'epubQTools-reset.css'
                ).replace('\\', '/'),
                'id': 'epubQTools-reset'}
    )
    opftree.xpath('//opf:manifest',
                  namespaces=OPFNS)[0].append(newcssmanifest)
    return opftree, is_reset_css


def modify_problematic_styles(source_file):
    img_styles = etree.XPath('//xhtml:img[@style]',
                             namespaces=XHTMLNS)(source_file)
    for s in img_styles:
        s_words = re.split(r'[:; ]+', s.get('style'))
        maxw = w = False
        for sw in s_words:
            if sw == 'max-width':
                maxw = True
            if sw == 'width':
                w = True
        if (maxw and w):
            print('* Fixing problematic combo max-width and width: "' +
                  s.get('style') + '"')
            stylestr = s.get('style')
            stylestr = re.sub(r'[^-]width:(\s*)100%;*', '',
                              stylestr)
            s.set('style', stylestr)
    return source_file


def remove_text_from_html_cover(opftree, rootepubdir):
    try:
        html_cover_path = os.path.join(rootepubdir, opftree.xpath(
            '//opf:reference[@type="cover"]',
            namespaces=OPFNS
        )[0].get('href'))
    except Exception:
        return 0
    try:
        html_cover_tree = etree.parse(
            html_cover_path, parser=etree.XMLParser(
                recover=True))
    except Exception:
        print('! WARNING! Unable to parse HTML cover file. Giving up...')
        return 0
    try:
        cover_texts = html_cover_tree.xpath('//xhtml:body//text()',
                                            namespaces=XHTMLNS)
    except Exception:
        return None
    if len(cover_texts) > 0:
        print('* Removing needless texts from HTML cover...')
    for t in cover_texts:
        parent = t.getparent()
        if t.startswith('==='):
            continue
        if t.is_text:
            parent.text = ''
        elif t.is_tail:
            parent.tail = ''
    with open(html_cover_path, 'wb') as f:
        f.write(etree.tostring(
            html_cover_tree,
            pretty_print=True,
            xml_declaration=True,
            standalone=False,
            encoding='utf-8',
            doctype=set_dtd(opftree))
        )


def convert_dl_to_ul(opftree, rootepubdir):
    try:
        html_toc_path = os.path.join(rootepubdir, opftree.xpath(
            '//opf:reference[@type="toc"]',
            namespaces=OPFNS
        )[0].get('href').split('#')[0])
    except IndexError:
        return None
    with open(html_toc_path, 'r', encoding='utf-8') as f:
        raw = f.read()
    if '<dl' in raw:
        print('* Converting HTML TOC from definition list to unordered list...')
        # nested lists (unchanged behaviour, but tolerate attributes)
        raw = re.sub(r'<dd>\s*<dl\b[^>]*>', '<li><ul>', raw)
        raw = re.sub(r'</dl>\s*</dd>', '</ul></li>', raw)
        # remove empty <dd/> or <dd></dd> (not allowed inside <ul>)
        raw = re.sub(r'<dd\s*/>', '', raw)
        raw = re.sub(r'<dd\b[^>]*>\s*</dd>', '', raw)
        # main conversion, keeping any attributes (class, id, ...)
        raw = re.sub(r'<dl\b([^>]*)>', r'<ul\1>', raw)
        raw = raw.replace('</dl>', '</ul>')
        raw = re.sub(r'<dt\b([^>]*)>', r'<li\1>', raw)
        raw = raw.replace('</dt>', '</li>')
        with open(html_toc_path, 'w', encoding='utf-8') as f:
            f.write(raw)


def is_hiding_style(style):
    """True if the inline style makes the text invisible: font size of at
    most 1px, display: none or visibility: hidden."""
    for declaration in style.split(';'):
        prop, _, value = declaration.partition(':')
        prop = prop.strip().lower()
        value = re.sub(r'\s*!\s*important\s*$', '', value.strip().lower(),
                       flags=re.IGNORECASE)
        if ((prop == 'font-size' and TINY_FONT_SIZE_RE.fullmatch(value)) or
                (prop == 'display' and value == 'none') or
                (prop == 'visibility' and value == 'hidden')):
            return True
    return False


class ClassStyles(object):
    """Style of an element from the class rules of the CSS files
    (csscheck.class_rules) and its inline style."""

    def __init__(self, css_texts=()):
        self.rules = []
        self.uncertain = set()
        for css_text in css_texts:
            rules, uncertain = class_rules(css_text)
            self.rules.extend(rules)
            self.uncertain |= uncertain

    def is_hiding(self, tag, classes, style):
        """True if the style hides the text (is_hiding_style). With a class
        whose style can't be computed only the inline style counts."""
        classes = set(classes)
        if classes & self.uncertain:
            return is_hiding_style(style)
        values = {}                 # property -> (rank, value)

        def apply(declarations, specificity, order):
            for prop, value, important in declarations:
                rank = (important, specificity, order)
                if prop not in values or rank >= values[prop][0]:
                    values[prop] = (rank, value)

        for order, (rule_tag, rule_classes, declarations) in enumerate(
                self.rules):
            if rule_classes <= classes and rule_tag in (None, tag):
                apply(declarations,
                      (len(rule_classes), rule_tag is not None), order)
        inline = []
        for declaration in style.split(';'):
            prop, _, value = declaration.partition(':')
            value, important = re.subn(r'\s*!\s*important\s*$', '',
                                       value.strip(), flags=re.IGNORECASE)
            inline.append((prop.strip().lower(), value, bool(important)))
        # inline style wins over the rules (unless they are !important)
        apply(inline, (float('inf'),), 0)
        return is_hiding_style('; '.join(
            '%s: %s' % (prop, value) for prop, (rank, value) in
            values.items()))


def remove_trailing_hidden_div(xhtree, hidden_divs, hidden_classes,
                               class_styles=ClassStyles()):
    """Remove a hidden div from the end of <body>. Its text is a class name
    in CSS files - hidden_divs counts the files with the div for each text
    ('' if it is not a class name), to remove the class rules and to print
    a summary later. The class attributes of the div are added to
    hidden_classes.

    The div has style "font-size: 1px !important" (the text does not
    matter), or another hiding style (inline and from the class rules in
    class_styles) and a text that looks like a class name (a <p> or a <span>
    is fine too)."""
    for body in xhtree.xpath('//xhtml:body', namespaces=XHTMLNS):
        children = list(body)
        if not children:
            continue
        last = children[-1]
        if not isinstance(last.tag, str):
            continue
        tag = etree.QName(last).localname
        style = (last.get('style') or '').strip()
        classes = (last.get('class') or '').split()
        style_stripped = re.sub(r'\s+', '', style).rstrip(';')
        style_is_minimal = (tag == 'div' and style_stripped.lower() ==
                            'font-size:1px!important')
        tail_is_empty = not (last.tail and last.tail.strip())
        # the text may be hyphenated already
        text = ''.join(last.itertext()).replace(HYPHEN_MARK, '').strip()
        looks_like_name = (len(text) >= 8 and
                           bool(HIDDEN_DIV_TEXT_RE.fullmatch(text)))

        if not tail_is_empty or not (
                style_is_minimal or
                (tag in ('div', 'p', 'span') and not len(last) and
                 looks_like_name and
                 class_styles.is_hiding(tag, classes, style))):
            continue
        key = text if looks_like_name else ''
        hidden_divs[key] = hidden_divs.get(key, 0) + 1
        hidden_classes.update(classes)
        remove_node(last)


def remove_thin_spaces_after_spaces(xhtree):
    """Remove thin spaces (U+2009) right after a space in the texts of
    <body> - together they show as a too wide gap between words. Return the
    number of removed thin spaces."""
    removed = 0
    for body in xhtree.xpath('//xhtml:body', namespaces=XHTMLNS):
        for el in body.iter():
            if isinstance(el.tag, str) and el.text:
                el.text, n = re.subn('  +', ' ', el.text)
                removed += n
            if el is not body and el.tail:
                el.tail, n = re.subn('  +', ' ', el.tail)
                removed += n
    return removed


# zero width spaces and (non-)joiners, word joiner, invisible math
# operators, zero width no-break space
INVISIBLE_RUN = re.compile('[\u200b\u200c\u200d\u2060-\u2064\ufeff]{3,}')


def remove_invisible_runs(xhtree):
    """Remove runs of three or more invisible characters (zero width spaces
    and joiners, U+2060-U+2064, U+FEFF) from the texts of <body>. Texts use
    them one at a time; long runs carry hidden data, and older Kindles show
    some of them (e.g. U+2063) as boxes. Return the number of removed
    runs."""
    removed = 0
    for body in xhtree.xpath('//xhtml:body', namespaces=XHTMLNS):
        for el in body.iter():
            if isinstance(el.tag, str) and el.text:
                el.text, n = INVISIBLE_RUN.subn('', el.text)
                removed += n
            if el is not body and el.tail:
                el.tail, n = INVISIBLE_RUN.subn('', el.tail)
                removed += n
    return removed


def remove_amzn_attributes(xhtree):
    """Remove the amzn-* attributes (e.g. amzn-src-id) left by conversion
    from Kindle formats - they are not valid in XHTML. Return the number
    of removed attributes."""
    removed = 0
    for el in xhtree.iter():
        if not isinstance(el.tag, str):
            continue
        for name in [n for n in el.attrib if n.startswith('amzn-')]:
            del el.attrib[name]
            removed += 1
    return removed


def remove_empty_lang_attributes(xhtree):
    """Remove empty lang and xml:lang attributes (lang="", left by InDesign
    on spans): EPUB 2 allows only a language code there (EpubCheck: "must be
    an RFC 3066 language identifier"). Without them the text takes the
    language of the parent element. Return the number of removed
    attributes."""
    removed = 0
    for el in xhtree.iter():
        if not isinstance(el.tag, str):
            continue
        for name in ('lang', '{http://www.w3.org/XML/1998/namespace}lang'):
            value = el.get(name)
            if value is not None and not value.strip():
                del el.attrib[name]
                removed += 1
    return removed


KINDLE_PAGEBREAK = 'mbp_pagebreak'
# elements that may hold a block (an empty div in place of a removed
# element with an id)
BLOCK_PARENTS = {'body', 'div', 'blockquote', 'section', 'article', 'aside',
                 'main', 'header', 'footer', 'nav', 'li', 'td', 'th', 'dd'}


def local_name(el):
    """The tag of an element without its namespace."""
    return el.tag.rsplit('}', 1)[-1]


def remove_kindle_leftovers(xhtree, pagebreak_ids=None):
    """Remove what conversion from Kindle formats (MOBI) leaves, invalid in
    XHTML and doing nothing:
    - <data-AmznRemoved> elements with only empty <span>s (an element with
      an id, a link target, becomes an empty <div> or <span> with the id),
    - data-amzn* (e.g. data-AmznRnd) and data-guide-type attributes,
    - with pagebreak_ids (ids that links point to, to keep), empty
      <div class="mbp_pagebreak"> (calibre puts one where a Kindle page
      break was; the file is split there already) - call it only when the
      CSS rules of the class do nothing (csscheck.is_inert_class).
    Return the numbers of removed (elements, attributes, page breaks)."""
    elements = attributes = pagebreaks = 0
    for el in [e for e in xhtree.iter() if isinstance(e.tag, str) and
               local_name(e).lower() == 'data-amznremoved']:
        if ''.join(el.itertext()).strip() or any(
                not isinstance(d.tag, str) or local_name(d) != 'span'
                for d in el.iterdescendants()):
            continue
        parent = el.getparent()
        if parent is None:
            continue
        if el.get('id'):
            namespace = el.tag[1:].split('}')[0] if el.tag[0] == '{' else ''
            tag = ('div' if local_name(parent).lower() in BLOCK_PARENTS
                   else 'span')
            new = etree.Element('{%s}%s' % (namespace, tag) if namespace
                                else tag, id=el.get('id'))
            new.tail = el.tail
            parent.replace(el, new)
        else:
            remove_node(el)
        elements += 1
    for el in xhtree.iter():
        if not isinstance(el.tag, str):
            continue
        for name in [n for n in el.attrib
                     if n.lower().startswith('data-amzn') or
                     n.lower() == 'data-guide-type']:
            del el.attrib[name]
            attributes += 1
    if pagebreak_ids is not None and not any(
            KINDLE_PAGEBREAK in ''.join(s.itertext())
            for s in xhtree.iter('{http://www.w3.org/1999/xhtml}style',
                                 'style')):
        for el in [e for e in xhtree.iter() if isinstance(e.tag, str) and
                   local_name(e) == 'div' and
                   (e.get('class') or '').split() == [KINDLE_PAGEBREAK]]:
            if (len(el) or (el.text or '').strip() or
                    not set(el.attrib) <= {'class', 'id'} or
                    el.get('id') in pagebreak_ids or
                    el.getparent() is None):
                continue
            remove_node(el)
            pagebreaks += 1
    return elements, attributes, pagebreaks


LINK_FRAGMENT_RE = re.compile(
    r"""(?:href|src)\s*=\s*["'][^"'#]*#([^"']+)["']""")


def kindle_pagebreak_keep_ids(opftree, opfdir, xhtml_files):
    """None when the empty Kindle page break divs can't be removed (their
    CSS rules do something, or a CSS file can't be read) or there are none;
    otherwise the ids that links (in XHTML, NCX and OPF files) point to."""
    texts = []
    for xhfile in xhtml_files:
        try:
            with open(xhfile, 'r', encoding='utf-8', errors='replace') as f:
                texts.append(f.read())
        except IOError:
            return None
    if not any(KINDLE_PAGEBREAK in t for t in texts):
        return None
    for c in opftree.xpath('//opf:item[@media-type="text/css"]',
                           namespaces=OPFNS):
        try:
            with open(os.path.join(opfdir, c.get('href')), 'r',
                      encoding='utf-8') as cf:
                if not is_inert_class(cf.read(), KINDLE_PAGEBREAK):
                    return None
        except (IOError, UnicodeDecodeError):
            return None
    for c in opftree.xpath('//opf:item[@media-type='
                           '"application/x-dtbncx+xml"]', namespaces=OPFNS):
        try:
            with open(os.path.join(opfdir, c.get('href')), 'r',
                      encoding='utf-8', errors='replace') as f:
                texts.append(f.read())
        except IOError:
            pass
    texts.append(etree.tostring(opftree, encoding='unicode'))
    ids = set()
    for t in texts:
        for fragment in LINK_FRAGMENT_RE.findall(t):
            ids.add(fragment)
            ids.add(unquote(fragment))
    return ids


def fill_empty_titles(xhtree, book_title):
    """Fill empty <title> elements (invalid in XHTML) with the book title.
    Return True if any title was filled."""
    filled = False
    for t in xhtree.xpath('//xhtml:head/xhtml:title', namespaces=XHTMLNS):
        if not ''.join(t.itertext()).strip() and len(t) == 0:
            t.text = book_title
            filled = True
    return filled


def add_missing_titles(xhtree, book_title):
    """Add a <title> with the book title to a <head> without one (required
    in EPUB 2, a warning of EpubCheck in EPUB 3). Return True if a title was
    added."""
    added = False
    for head in xhtree.xpath('//xhtml:head', namespaces=XHTMLNS):
        if head.find('{%s}title' % XHTMLNS['xhtml']) is not None:
            continue
        title = etree.Element('{%s}title' % XHTMLNS['xhtml'])
        title.text = book_title
        title.tail = head.text
        head.insert(0, title)
        added = True
    return added


def remove_url_line_breaks(xhtree):
    """Remove tabs and line breaks from href and src attributes (invalid in
    URLs; URL parsers drop them anyway, so the targets don't change).
    If the text of a link is the same URL apart from hyphens (e.g. a hyphen
    doubled at the line break: "tips-\n-for"), use the text as the URL.
    Return the number of fixed attributes."""
    fixed = 0
    for el in xhtree.iter():
        if not isinstance(el.tag, str):
            continue
        for attr in ('href', 'src'):
            value = el.get(attr)
            if value is not None and re.search('[\t\n\r]', value):
                value = re.sub('[\t\n\r]', '', value)
                text = re.sub('[\u00ad\u200b\u2060]', '',
                              ''.join(el.itertext())).strip()
                if (attr == 'href' and text != value and
                        re.match(r'[a-z][a-z0-9+.-]*://\S+$', text, re.I) and
                        text.replace('-', '') == value.replace('-', '')):
                    value = text
                el.set(attr, value)
                fixed += 1
    return fixed


def quote_url(url):
    """Percent-encode the characters that are invalid in a URL (e.g. a
    space, EpubCheck RSC-020), keeping valid %XX escapes and the scheme and
    host. Leading and trailing spaces are dropped - URL parsers drop them
    too, while a space inside is encoded as %20 by browsers."""
    url = url.strip(' ')
    m = re.match(r'[a-z][a-z0-9+.-]*://[^/?#]*', url, re.I)
    prefix = m.group(0) if m else ''
    return prefix + re.sub(
        '%(?![0-9A-Fa-f]{2})|[^%]',
        lambda c: quote_path(c.group(0)), url[len(prefix):])


def quote_invalid_url_chars(xhtree):
    """Percent-encode the characters that are invalid in the href and src
    attributes. Return the number of fixed attributes."""
    fixed = 0
    for el in xhtree.iter():
        if not isinstance(el.tag, str):
            continue
        for attr in ('href', 'src'):
            value = el.get(attr)
            if value is None or value.lower().startswith('data:'):
                continue
            quoted = quote_url(value)
            if quoted != value:
                el.set(attr, quoted)
                fixed += 1
    return fixed


HEAD_ONLY_TAGS = ('title', 'link', 'meta', 'style', 'base')


def move_head_elements_from_body(xhtree):
    """Move <title>, <link>, <meta>, <style> and <base> elements misplaced
    in <body> (invalid in XHTML, EpubCheck RSC-005) to <head>. A <title>
    fills an empty title of <head>, otherwise it is removed, like a
    duplicate stylesheet link. Return the number of moved elements."""
    heads = xhtree.xpath('//xhtml:head', namespaces=XHTMLNS)
    if not heads:
        return 0
    head = heads[0]
    xpath = '|'.join('//xhtml:body//xhtml:' + t for t in HEAD_ONLY_TAGS)
    moved = 0
    for el in xhtree.xpath(xpath, namespaces=XHTMLNS):
        if el.tail and not el.tail.strip():
            el.tail = None
        remove_node(el)
        el.tail = None
        moved += 1
        tag = etree.QName(el).localname
        if tag == 'title':
            titles = head.xpath('xhtml:title', namespaces=XHTMLNS)
            if not titles:
                head.insert(0, el)
            elif not ''.join(titles[0].itertext()).strip():
                titles[0].text = ''.join(el.itertext()).strip()
        elif not (tag == 'link' and head.xpath(
                'xhtml:link[@href=$href]', namespaces=XHTMLNS,
                href=el.get('href', ''))):
            head.append(el)
    return moved


def find_class_styles(opftree, opfdir):
    """ClassStyles of the CSS files (in the order of the manifest)."""
    css_texts = []
    for c in opftree.xpath('//opf:item[@media-type="text/css"]',
                           namespaces=OPFNS):
        try:
            with open(os.path.join(opfdir, c.get('href')), 'r',
                      encoding='utf-8') as cf:
                css_text = cf.read()
        except (IOError, UnicodeDecodeError):
            continue
        css_texts.append(css_text)
    return ClassStyles(css_texts)


def print_hidden_divs(hidden_divs):
    """Print one line for each text of the removed hidden divs."""
    for text, count in sorted(hidden_divs.items()):
        print('* Removed hidden divs from %d %s%s' %
              (count, 'file' if count == 1 else 'files',
               ': ' + with_decoded(text) if text else ''))


def print_kindle_leftovers(counts):
    """Print one line with the numbers of the removed Kindle leftovers
    (remove_kindle_leftovers)."""
    elements, attributes, pagebreaks = counts
    parts = []
    if elements:
        parts.append('%d <data-AmznRemoved> %s' % (
            elements, 'element' if elements == 1 else 'elements'))
    if attributes:
        parts.append('%d data-amzn*/data-guide-type %s' % (
            attributes, 'attribute' if attributes == 1 else 'attributes'))
    if pagebreaks:
        parts.append('%d empty mbp_pagebreak %s' % (
            pagebreaks, 'div' if pagebreaks == 1 else 'divs'))
    if parts:
        print('* Removed Kindle leftovers: ' + ', '.join(parts))


def used_classes(xhtml_files):
    """Class names used in the XHTML files, or None if a file can't be
    read."""
    classes = set()
    for xhfile in xhtml_files:
        try:
            tree = etree.parse(xhfile)
        except (IOError, etree.XMLSyntaxError):
            return None
        for el in tree.iter():
            if isinstance(el.tag, str):
                classes.update((el.get('class') or '').split())
    return classes


def remove_info_pages(opftree, rootepubdir):
    """Remove needless info pages added by the shops."""
    info_files = ['watermark.', 'default-info.', 'generated.', 'platon_wm.',
                  'cover-special.', 'default-info-epub3.']
    items = opftree.xpath('//opf:item', namespaces=OPFNS)
    for info_file in info_files:
        for i in items:
            if info_file in i.get('href'):
                try:
                    info_tree = etree.parse(os.path.join(rootepubdir,
                                                      i.get('href')))
                except Exception:
                    continue
                alltexts = info_tree.xpath('//xhtml:body//text()',
                                        namespaces=XHTMLNS)
                alltext = ' '.join(alltexts)
                alltext = alltext.replace('\u00AD', '').strip()
                if (
                    alltext == 'Plik jest zabezpieczony znakiem wodnym' or
                    'Ten ebook jest chroniony znakiem wodnym' in alltext or
                    alltext == ''
                ):
                    remove_file_from_epub(i.get('href'), opftree, rootepubdir)
                    print('* Needless info page removed: ' + i.get('href'))
    return opftree


def remove_jacket(opftree, rootepubdir):
    items = opftree.xpath('//opf:item', namespaces=OPFNS)
    for i in items:
        if 'jacket.xhtml' in i.get('href'):
            print('* Removing calibre file: "%s"' % i.get('href'))
            remove_file_from_epub(i.get('href'), opftree, rootepubdir)
    return opftree


def is_wolnelektury_book(opftree):
    publishers = opftree.xpath('//dc:publisher/text()', namespaces=DCNS)
    identifiers = opftree.xpath('//dc:identifier/text()', namespaces=DCNS)
    return (any('Wolne Lektury' in p for p in publishers) or
            any('wolnelektury.pl' in i for i in identifiers))


def is_fundraising_page(xhtree):
    """All texts of the body are inside the "fundraising" divs."""
    fund_divs = xhtree.xpath(
        '//xhtml:body//xhtml:div[contains(concat(" ", normalize-space('
        '@class), " "), " fundraising ")]', namespaces=XHTMLNS)
    if not fund_divs:
        return False
    for text in xhtree.xpath('//xhtml:body//text()', namespaces=XHTMLNS):
        if text.strip() and not any(
            d is text.getparent() or d in text.getparent().iterancestors()
            for d in fund_divs
        ):
            return False
    return True


def is_support_page(xhtree):
    """The "Wesprzyj Wolne Lektury!" page at the end of the book, with the
    logo of the 1% tax donation."""
    return any(
        posixpath.basename(unquote(img.get('src'))) == 'jedenprocent.png'
        for img in xhtree.xpath('//xhtml:body//xhtml:img[@src]',
                                namespaces=XHTMLNS)
    )


def resolve_href(base_href, link, opf_dir=None):
    """Path relative to the OPF of the link from the file base_href.
    With the OPF directory opf_dir, a path going outside it and back
    (../OEBPS/a.xhtml from ../Misc/toc.ncx) becomes the manifest form
    (a.xhtml)."""
    href = posixpath.normpath(posixpath.join(
        posixpath.dirname(base_href), unquote(link.split('#')[0])))
    if opf_dir and href.startswith('../'):
        href = relative_href(href, '', opf_dir)
    return href


def relative_href(href, start, opf_dir):
    """Path of href relative to the directory start (both relative to the
    OPF directory opf_dir). posixpath.relpath on the hrefs alone resolves
    a start going outside the OPF directory (e.g. ../Misc) against the
    current directory, so the result would contain its name."""
    return os.path.relpath(
        os.path.join(opf_dir, *href.split('/')),
        os.path.join(opf_dir, *(start or '.').split('/'))).replace(os.sep,
                                                                  '/')


def remove_toc_entries(href, opftree, rootepubdir):
    """Remove the entries of the file from the NCX and the EPUB 3
    navigation document."""
    tocs = opftree.xpath('//opf:item[@media-type="application/x-dtbncx+xml"]',
                         namespaces=OPFNS)
    nav_item = find_epub3_nav_item(opftree)
    if nav_item is not None:
        tocs.append(nav_item)
    for toc in tocs:
        toc_path = os.path.join(rootepubdir, toc.get('href'))
        try:
            toctree = etree.parse(toc_path)
        except (IOError, etree.XMLSyntaxError):
            continue
        if toc is nav_item:
            entries = [
                a.getparent() for a in
                toctree.xpath('//xhtml:nav//xhtml:li/xhtml:a[@href]',
                              namespaces=XHTMLNS)
                if resolve_href(toc.get('href'), a.get('href'),
                                rootepubdir) == href
            ]
        else:
            entries = [
                c.getparent() for c in
                toctree.xpath('//ncx:navPoint/ncx:content[@src]',
                              namespaces=NCXNS)
                if resolve_href(toc.get('href'), c.get('src'),
                                rootepubdir) == href
            ]
        if not entries:
            continue
        for e in entries:
            e.getparent().remove(e)
        with open(toc_path, 'wb') as f:
            f.write(etree.tostring(toctree, pretty_print=True,
                                   xml_declaration=True, encoding='utf-8'))


def remove_empty_toc_entries(opftree, rootepubdir):
    """Remove the entries without a label (and without subentries) from
    the NCX and the EPUB 3 navigation document (empty anchors are invalid
    in nav). Return the number of removed entries."""
    tocs = opftree.xpath('//opf:item[@media-type="application/x-dtbncx+xml"]',
                         namespaces=OPFNS)
    nav_item = find_epub3_nav_item(opftree)
    if nav_item is not None:
        tocs.append(nav_item)
    removed = 0
    for toc in tocs:
        toc_path = os.path.join(rootepubdir, unquote(toc.get('href')))
        try:
            toctree = etree.parse(toc_path)
        except (IOError, etree.XMLSyntaxError):
            continue
        if toc is nav_item:
            entries = [
                a.getparent() for a in
                toctree.xpath('//xhtml:nav//xhtml:li/xhtml:a',
                              namespaces=XHTMLNS)
                if len(a) == 0 and not (a.text or '').strip() and
                len(a.getparent()) == 1
            ]
        else:
            entries = [
                np for np in toctree.xpath('//ncx:navPoint',
                                           namespaces=NCXNS)
                if not ''.join(np.xpath('ncx:navLabel//text()',
                                        namespaces=NCXNS)).strip() and
                not np.xpath('ncx:navPoint', namespaces=NCXNS)
            ]
        # a list must keep at least one entry
        entries = [e for e in entries if len(e.getparent()) > 1 or
                   toc is not nav_item]
        if not entries:
            continue
        for e in entries:
            remove_node(e)
        removed += len(entries)
        with open(toc_path, 'wb') as f:
            f.write(etree.tostring(toctree, pretty_print=True,
                                   xml_declaration=True, encoding='utf-8'))
    return removed


# names of TOC files: toc.xhtml, Contents.html, spis_tresci.xhtml...
TOC_FILE_NAME = re.compile(r'(?:^|[\W_])(?:toc|contents|spis)(?:[\W_\d]|$)',
                           re.I)


def fix_links_in_tree(xhtree, file_href, hrefs, ids_of, toc_href=None,
                      opf_dir=None):
    """Fix links of the file file_href (path relative to the OPF):
    - add http:// to links starting with "www." (not files of the book),
    - remove a date in parentheses after a URL ("http://... (18.03.2012)"),
    - unwrap links to missing files which are just their texts,
    - point links to a missing TOC file (e.g. chapter titles linked to
      a toc.xhtml lost in a conversion) to the HTML TOC toc_href,
    - remove fragments missing in the target files.
    hrefs are the paths of the book files, ids_of(href) returns the ids of
    an XHTML file of the book (None for other files). opf_dir is the OPF
    directory: links from a file outside it (e.g. ../nav.xhtml) going back
    into it (OEBPS/toc.xhtml) are then found among hrefs.
    Return the number of fixed links."""
    deltag = 'epubqtoolsdelme'  # bogus temporary tag
    fixed = 0
    for a in xhtree.xpath('//xhtml:a[@href]', namespaces=XHTMLNS):
        href = a.get('href')
        if re.match(r'[a-z][a-z0-9+.-]*:', href, re.I):
            m = re.match(r'(\S+)\s+\([^()]*\)$', href)
            if m:
                a.set('href', m.group(1))
                fixed += 1
            continue
        path, _, frag = href.partition('#')
        target = (resolve_href(file_href, path, opf_dir) if path
                  else file_href)
        if path and target not in hrefs:
            text = re.sub('[\u00ad\u200b\u2060]', '',
                          ''.join(a.itertext())).strip()
            if href.startswith('www.'):
                a.set('href', 'http://' + href)
                fixed += 1
            elif toc_href and TOC_FILE_NAME.search(posixpath.basename(
                    posixpath.splitext(target)[0])):
                # not posixpath.relpath: from a file outside the OPF
                # directory it would put the name of the current
                # directory into the link
                a.set('href', relative_href(
                    toc_href, posixpath.dirname(file_href),
                    opf_dir or os.sep + 'opf'))
                fixed += 1
            elif href == text:
                # keep an anchor with an id, only without the link
                if a.get('id') is None:
                    a.tag = deltag
                else:
                    del a.attrib['href']
                fixed += 1
            continue
        ids = ids_of(target) if frag else None
        if ids is not None and unquote(frag) not in ids:
            if path:
                a.set('href', path)
            else:
                del a.attrib['href']
            fixed += 1
    etree.strip_tags(xhtree, deltag)
    return fixed


def fix_links(opftree, rootepubdir):
    """Fix links in all XHTML files of the book (see fix_links_in_tree)."""
    items = opftree.xpath('//opf:manifest/opf:item', namespaces=OPFNS)
    hrefs = {posixpath.normpath(unquote(i.get('href', ''))) for i in items}
    xhtml_hrefs = [posixpath.normpath(unquote(i.get('href', '')))
                   for i in items
                   if i.get('media-type') == 'application/xhtml+xml']
    trees = {}
    for href in xhtml_hrefs:
        try:
            trees[href] = etree.parse(os.path.join(rootepubdir, href))
        except (IOError, etree.XMLSyntaxError):
            continue
    ids = {href: set(tree.xpath('//@id')) for href, tree in trees.items()}
    # the HTML TOC of the book (fix_html_toc has found or made it)
    toc_href = None
    for r in opftree.xpath('//opf:reference[@type="toc"]', namespaces=OPFNS):
        path = posixpath.normpath(unquote(r.get('href', '').split('#')[0]))
        if path in trees:
            toc_href = path
            break
    for href, tree in trees.items():
        fixed = fix_links_in_tree(tree, href, hrefs, ids.get, toc_href,
                                  rootepubdir)
        if not fixed:
            continue
        print('* Fixed %d broken links in "%s"' % (fixed, href))
        with open(os.path.join(rootepubdir, href), 'wb') as f:
            f.write(etree.tostring(tree, xml_declaration=True,
                                   standalone=False, encoding='utf-8'))


NOTE_TYPES = {'footnote', 'endnote', 'rearnote', 'note'}
EPUB_TYPE = '{http://www.idpf.org/2007/ops}type'
NOTE_LIST_CSS = ('\nol.eqt_notes { list-style-type: none; margin-left: 0; '
                 'padding-left: 0; }\n'
                 'ol.eqt_notes > li { margin: 1.2em 0; text-indent: 0; }\n')
# @charset, @import and @namespace rules at the start of a CSS file: they
# must stay before the other rules
CSS_PRELUDE = re.compile(r'\ufeff?(?:(?:\s+|/\*.*?\*/)*'
                         r'@(?:charset|import|namespace)\b[^;{}]*;)*', re.S)


def noteref_targets(xhtree, file_href):
    """Return (file, id) pairs (file relative to the OPF) of the notes
    linked from the file file_href by noteref links. Back links from notes
    to the text are skipped, also if marked as noteref links."""
    targets = set()
    for a in xhtree.xpath('//xhtml:a[@href]', namespaces=XHTMLNS):
        types = set((a.get(EPUB_TYPE) or '').split())
        if ('noteref' not in types and a.get('role') != 'doc-noteref' or
                a.get('role') == 'doc-backlink' or
                types & {'backlink', 'referrer'}):
            continue
        path, _, frag = a.get('href').partition('#')
        if frag:
            target = resolve_href(file_href, path) if path else file_href
            targets.add((target, unquote(frag)))
    return targets


NOTE_NUMBER = re.compile(r'\s*[\[(]?\d+[\])]?\.?\s*$')
A_TAG = '{%s}a' % XHTMLNS['xhtml']


def is_internal_link(el):
    """True for a link to a place in the book (e.g. a back link of a
    note)."""
    return (el.tag == A_TAG and '#' in el.get('href', '') and
            not el.get('href').startswith(('http:', 'https:')))


def note_blocks(note):
    """The first and the last paragraph (or div) of a note, or the note
    itself twice if it has no paragraphs."""
    blocks = [c for c in note if c.tag in (
        '{%s}p' % XHTMLNS['xhtml'], '{%s}div' % XHTMLNS['xhtml'])]
    return (blocks[0], blocks[-1]) if blocks else (note, note)


def end_backlink(note):
    """The back link at the end of a note (e.g. "↩"), or None."""
    last = note_blocks(note)[1]
    if len(last) == 0:
        return None
    link = last[-1]
    if (not is_internal_link(link) or len(link) or
            (link.tail or '').strip()):
        return None
    return link


def has_start_backlink(note):
    """True if a note starts with a back link (e.g. on its number)."""
    el = note
    while not is_internal_link(el):
        if (el.text or '').strip() or len(el) == 0:
            return False
        el = el[0]
    return True


def move_backlink_to_number(note):
    """Make the number at the start of a note its back link, instead of the
    back link at its end (e.g. "↩"): Kindle Paperwhite 1 shows the next note
    in the same pop-up if the back link is at the end of a note."""
    first, last = note_blocks(note)
    link = end_backlink(note)
    if (link is None or len(first) == 0 or (first.text or '').strip() or
            first[0].tag == A_TAG or first[0] is link or
            not NOTE_NUMBER.match(''.join(first[0].itertext()))):
        return
    number = first[0]
    prev = link.getprevious()
    if prev is not None:
        prev.tail = (prev.tail or '').rstrip() + (link.tail or '')
    else:
        last.text = (last.text or '').rstrip() + (link.tail or '')
    last.remove(link)
    link.text, link.tail = None, number.tail
    number.tail = None
    number.addprevious(link)
    link.append(number)


NOTE_CLASS = 'eqt_note'


def keep_note_aside(aside):
    """Mark a note aside which stays an aside with the eqt_note class (see
    note_aside_css) and remove borders and page breaks from its style
    attribute."""
    classes = (aside.get('class') or '').split()
    if NOTE_CLASS not in classes:
        aside.set('class', ' '.join(classes + [NOTE_CLASS]))
    style = aside.get('style')
    if style is not None:
        declarations = note_declarations(style, False)
        if declarations:
            aside.set('style', '; '.join(declarations))
        else:
            del aside.attrib['style']


def convert_note_asides_in_tree(xhtree, note_ids):
    """Fix the note <aside> elements (with an id from note_ids or with a
    note epub:type) for pop-ups of Send to Kindle. A back link at the end
    of a note is moved to its number (see move_backlink_to_number). A note
    which then starts with its back link and has no back link at the end
    stays an aside: Send to Kindle shows such asides in pop-ups (if they
    have no border and page breaks, see keep_note_aside). Other notes are
    replaced with <li> elements of an <ol> list: Send to Kindle shows list
    items with a back link at the end in pop-ups (iOS), but only jumps to
    such asides. An aside with a single <p> becomes a <li> with the
    contents of the <p>. Consecutive asides go to the same list. Return the
    numbers of the converted and of the kept notes."""
    converted = kept = 0
    for aside in xhtree.xpath('//xhtml:aside', namespaces=XHTMLNS):
        if (aside.get('id') not in note_ids and
                not NOTE_TYPES & set((aside.get(EPUB_TYPE) or '').split())):
            continue
        move_backlink_to_number(aside)
        if has_start_backlink(aside) and end_backlink(aside) is None:
            keep_note_aside(aside)
            kept += 1
            continue
        children = list(aside)
        if (len(children) == 1 and
                children[0].tag == '{%s}p' % XHTMLNS['xhtml'] and
                not (aside.text or '').strip() and
                (aside.get('id') is None or children[0].get('id') is None)):
            p = children[0]
            # links may point to the id of the <p>, not of the aside
            if p.get('id') is not None:
                aside.set('id', p.get('id'))
            aside.text = p.text
            aside[:] = list(p)
        aside.tag = '{%s}li' % XHTMLNS['xhtml']
        # roles of asides (e.g. doc-footnote) are not allowed on <li>
        if aside.get('role') not in (None, 'none', 'presentation'):
            del aside.attrib['role']
        prev = aside.getprevious()
        if (prev is not None and prev.get('class') == 'eqt_notes' and
                not (prev.tail or '').strip()):
            ol = prev
            ol.append(aside)
        else:
            ol = etree.Element('{%s}ol' % XHTMLNS['xhtml'],
                               {'class': 'eqt_notes'})
            aside.addprevious(ol)
            ol.tail = None
            ol.text = '\n'
            ol.append(aside)
        ol.tail, aside.tail = aside.tail, '\n'
        converted += 1
    return converted, kept


LI_TAG = '{%s}li' % XHTMLNS['xhtml']
OL_TAG = '{%s}ol' % XHTMLNS['xhtml']
# inline elements with the id of a note reference around its link
NOTEREF_WRAPPERS = {'{%s}%s' % (XHTMLNS['xhtml'], t) for t in ('sup', 'span')}
NOTEREF_NUMBER = re.compile(r'[\[(]?(\d+)[\])]?$')


def list_note_number(li, ids):
    """The number of a note in a list item without note markup (see
    fix_list_notes_in_tree), or None if the item is not such a note. ids
    maps the ids of the file to their elements (None for repeated ids)."""
    if not li.get('id') or has_start_backlink(li):
        return None
    link = end_backlink(li)
    if link is None or not link.get('href').startswith('#'):
        return None
    text = ''.join(link.itertext()).strip()
    if not text or NOTE_NUMBER.match(text):
        return None
    ref = ids.get(unquote(link.get('href')[1:]))
    if ref is None:
        return None
    if ref.tag != A_TAG:
        links = list(ref.iter(A_TAG))
        if ref.tag not in NOTEREF_WRAPPERS or len(links) != 1:
            return None
        ref = links[0]
    if unquote(ref.get('href', '')) != '#' + li.get('id'):
        return None
    number = NOTEREF_NUMBER.match(''.join(ref.itertext()).strip())
    if number is None or any(a.tag == LI_TAG and a.getparent() is
                             li.getparent() for a in ref.iterancestors()):
        return None
    # the number is already in the text of the note
    if re.match(r'\s*[\[(]?%s[\])]?(?!\w)' % number.group(1),
                ''.join(li.itertext())):
        return None
    return number.group(1)


def fix_list_notes_in_tree(xhtree):
    """Move the back links of notes without note markup (e.g. EPUB 2) in
    list items from the end of the note to its start: Send to Kindle only
    jumps to a note without markup if the back link is at its end, but shows
    the note in a pop-up if the note starts with the back link. Only <ol>
    lists are changed in which every item is a note: the target of a link in
    the same file with only a number, ending with a back link (not a number,
    e.g. "[back]") to that link or to a <sup> or <span> around it. The
    number of the link becomes the back link at the start of the note and
    the numbering of the list is turned off. Return the ids of the changed
    notes."""
    ids = {}
    for el in xhtree.iter():
        if isinstance(el.tag, str) and el.get('id'):
            ids[el.get('id')] = None if el.get('id') in ids else el
    changed = set()
    for ol in list(xhtree.iter(OL_TAG)):
        items = list(ol)
        if (not items or any(i.tag != LI_TAG for i in items) or
                'eqt_notes' in (ol.get('class') or '').split()):
            continue
        numbers = [list_note_number(li, ids) for li in items]
        if None in numbers:
            continue
        for li, number in zip(items, numbers):
            first, last = note_blocks(li)
            link = end_backlink(li)
            prev = link.getprevious()
            if prev is not None:
                prev.tail = (prev.tail or '').rstrip()
            else:
                last.text = (last.text or '').rstrip()
            last.remove(link)
            link.text = number + '.'
            link.tail = ' ' + (first.text or '').lstrip()
            first.text = None
            first.insert(0, link)
            changed.add(li.get('id'))
        style = (ol.get('style') or '').strip().rstrip(';')
        if 'list-style' not in style:
            ol.set('style', (style + '; ' if style else '') +
                   'list-style-type: none')
    return changed


# elements shown in a pop-up if a noteref link points to them or to an
# inline element inside them
NOTE_BLOCKS = {'{%s}%s' % (XHTMLNS['xhtml'], t) for t in (
    'li', 'p', 'div', 'aside', 'dd', 'dt', 'blockquote', 'td')}


def find_note(xhtree, note_id):
    """The note (a block: list item, paragraph...) with the id note_id or
    around the element with this id, or None."""
    found = xhtree.xpath('//xhtml:*[@id=$i]', i=note_id, namespaces=XHTMLNS)
    note = found[0] if found else None
    while note is not None and note.tag not in NOTE_BLOCKS:
        note = note.getparent()
    return note


def remove_soft_hyphens_from_notes(xhtree, note_ids):
    """Remove soft hyphens from the notes with an id from note_ids: Kindle
    Paperwhite 1 does not show the hyphen at the end of a line broken at a
    soft hyphen in pop-ups. Return the number of changed notes."""
    changed = 0
    for note_id in note_ids:
        note = find_note(xhtree, note_id)
        if note is None:
            continue
        found = False
        for el in note.iter():
            if el.text and HYPHEN_MARK in el.text:
                el.text = el.text.replace(HYPHEN_MARK, '')
                found = True
            if el is not note and el.tail and HYPHEN_MARK in el.tail:
                el.tail = el.tail.replace(HYPHEN_MARK, '')
                found = True
        changed += found
    return changed


NOTE_LI = 'ol.eqt_notes > li'
ASIDE_SELECTOR = re.compile(r'(^|[\s>+~])aside(?![\w-])([^\s>+~,]*)')
PLAIN_P_SELECTOR = re.compile(r'(\s*>\s*|\s+)p(?=$|[\s>+~])')
CSS_RULE = re.compile(r'((?:\s*/\*.*?\*/)*\s*)([^{};@/]+?)(\s*)\{([^{}]*)\}',
                      re.S)
BOX_PROPERTIES = {'width', 'height', 'display', 'float', 'clear', 'position',
                  'top', 'right', 'bottom', 'left', 'overflow'}
BOX_PROPERTY_PREFIXES = ('margin', 'padding', 'border', 'background',
                         'outline', 'box-', 'min-', 'max-', 'page-break',
                         'break-')


def note_selectors(selector):
    """Return the selectors of the converted notes (list items) for a
    selector of asides, as (selector, text_only) pairs. text_only marks the
    selector of the list item which replaced the <p> of a note: only text
    properties of the <p> rule go to it."""
    m = ASIDE_SELECTOR.search(selector)
    if not m:
        return []
    head = selector[:m.end(1)] + NOTE_LI + m.group(2)
    tail = selector[m.end():]
    result = [(head + tail, False)]
    p = PLAIN_P_SELECTOR.match(tail)
    if p:
        rest = tail[p.end():]
        result.append((head + rest, not rest.strip()))
    return result


def note_declarations(body, text_only):
    """The declarations of a CSS rule body for the converted notes: without
    borders and page breaks (Send to Kindle does not show notes with them in
    pop-ups) and, with text_only, without any box properties."""
    kept = []
    for declaration in body.split(';'):
        prop = declaration.partition(':')[0].strip().lower()
        if not prop or prop.startswith(('border', 'page-break', 'break-')):
            continue
        if text_only and (prop in BOX_PROPERTIES or
                          prop.startswith(BOX_PROPERTY_PREFIXES)):
            continue
        kept.append(declaration.strip())
    return kept


def convert_note_aside_css(css_text):
    """Add rules of the converted notes (see convert_note_asides_in_tree)
    after the CSS rules of asides, so the notes keep their styles (without
    borders). The text properties of a rule of the <p> elements of asides
    go to a rule of the list items. Return the new CSS text and the number
    of rules of asides."""
    changed = 0

    def convert(m):
        nonlocal changed
        selectors, body = m.group(2), m.group(4)
        added = {False: [], True: []}
        for selector in selectors.split(','):
            for new, text_only in note_selectors(selector.strip()):
                added[text_only].append(new)
        if not added[False]:
            return m.group(0)
        changed += 1
        rule = m.group(0)
        for text_only in (False, True):
            declarations = note_declarations(body, text_only)
            if added[text_only] and declarations:
                rule += '\n\n%s {\n    %s;}' % (', '.join(added[text_only]),
                                                ';\n    '.join(declarations))
        return rule
    return CSS_RULE.sub(convert, css_text), changed


def note_list_stylesheets(xhtree, file_href):
    """Paths (relative to the OPF) of the CSS files linked from the file."""
    return [resolve_href(file_href, link.get('href'))
            for link in xhtree.xpath('//xhtml:link[@href]',
                                     namespaces=XHTMLNS)
            if 'stylesheet' in (link.get('rel') or '').lower().split()]


def add_note_list_style(xhtree):
    """Add the styles of the converted notes in a <style> element (for a
    file without CSS files)."""
    head = xhtree.find('{%s}head' % XHTMLNS['xhtml'])
    if head is None:
        return
    style = etree.Element('{%s}style' % XHTMLNS['xhtml'],
                          {'type': 'text/css'})
    style.text = NOTE_LIST_CSS
    # before the styles of the book, so they take precedence
    first = head.xpath('xhtml:style | xhtml:link', namespaces=XHTMLNS)
    if first:
        first[0].addprevious(style)
        style.tail = '\n'
    else:
        head.append(style)


def prepend_note_list_css(css_text):
    """Add the styles of the converted notes before the rules of the CSS
    text (after @charset and @import rules), so the styles of the book take
    precedence over them."""
    end = CSS_PRELUDE.match(css_text).end()
    prelude, rules = css_text[:end], css_text[end:]
    if prelude.lstrip('\ufeff'):
        prelude += '\n'
    return prelude + NOTE_LIST_CSS.lstrip('\n') + '\n' + rules


NOTE_ASIDE_RULE = 'aside.%s {' % NOTE_CLASS
CSS_COMBINATOR = re.compile(r'\s*[>+~]\s*|\s+')
ASIDE_SUBJECT = re.compile(r'aside(?![\w-])')


def note_aside_resets(css_text, classes):
    """The border and page break properties of the CSS rules of asides (or
    of elements with a class from classes): Send to Kindle does not show
    notes with them in pop-ups. 'border' stands for all border
    properties."""
    found = set()
    class_selectors = [re.compile(r'\.%s(?![\w-])' % re.escape(c))
                       for c in classes]
    for m in CSS_RULE.finditer(css_text):
        # the elements the rule applies to: the last compound selectors
        subjects = [CSS_COMBINATOR.split(s.strip())[-1]
                    for s in m.group(2).split(',')]
        if not any(ASIDE_SUBJECT.match(s) or
                   any(c.search(s) for c in class_selectors)
                   for s in subjects):
            continue
        for declaration in m.group(4).split(';'):
            prop = declaration.partition(':')[0].strip().lower()
            if prop.startswith('border'):
                found.add('border')
            elif prop.startswith(('page-break-', 'break-')):
                found.add(prop)
    return found


def note_aside_css(resets):
    """The CSS rule which turns off the border and page break properties
    from resets (see note_aside_resets) for the kept note asides (with the
    eqt_note class). !important: the rules of the book may be more
    specific."""
    declarations = ['border: none !important'] if 'border' in resets else []
    declarations += ['%s: auto !important' % p
                     for p in sorted(resets - {'border'})]
    return '\n%s\n    %s;}\n' % (NOTE_ASIDE_RULE, ';\n    '.join(declarations))


def add_note_aside_style(xhtree, resets):
    """Add the rule of the kept note asides (see note_aside_css) in a
    <style> element at the end of the <head> (for a file without CSS
    files)."""
    head = xhtree.find('{%s}head' % XHTMLNS['xhtml'])
    if head is None or any(
            NOTE_ASIDE_RULE in (s.text or '')
            for s in head.iterfind('{%s}style' % XHTMLNS['xhtml'])):
        return
    style = etree.SubElement(head, '{%s}style' % XHTMLNS['xhtml'],
                             {'type': 'text/css'})
    style.text = note_aside_css(resets)


NOTE_NUMBER_CLASS = 'eqt_note_number'
NOTE_NUMBER_RULE = '.%s {' % NOTE_NUMBER_CLASS
NOTE_NUMBER_CSS = '\n%s\n    display: inline !important;}\n' % NOTE_NUMBER_RULE
SIMPLE_COMPOUND = re.compile(r'([a-zA-Z][\w-]*|\*)?((?:\.[\w-]+)*)')


def is_inline_block(declaration):
    """True for a CSS declaration display: inline-block."""
    prop, _, value = declaration.partition(':')
    return (prop.strip().lower() == 'display' and
            value.strip().lower().split('!')[0].strip() == 'inline-block')


def inline_block_subjects(css_text):
    """The subjects (the last compound selectors) of the CSS rules which
    set display: inline-block."""
    subjects = set()
    for m in CSS_RULE.finditer(css_text):
        if any(is_inline_block(d) for d in m.group(4).split(';')):
            subjects |= {CSS_COMBINATOR.split(s.strip())[-1]
                         for s in m.group(2).split(',')}
    return subjects


def matches_subject(el, subject):
    """True if an element matches a compound selector of only a tag name
    and classes (e.g. span.fn-nr); other selectors never match."""
    m = SIMPLE_COMPOUND.fullmatch(subject)
    if not m or not (m.group(1) or m.group(2)):
        return False
    tag = m.group(1)
    if tag and tag != '*' and tag.lower() != etree.QName(el).localname:
        return False
    classes = (el.get('class') or '').split()
    return all(c in classes for c in m.group(2).split('.') if c)


def start_backlink_path(note):
    """The elements from the first child of a note down to the back link
    at its start (see has_start_backlink), or an empty list."""
    path = []
    el = note
    while not is_internal_link(el):
        if (el.text or '').strip() or len(el) == 0:
            return []
        el = el[0]
        path.append(el)
    return path


def mark_inline_block_numbers(xhtree, note_ids, subjects):
    """Add the eqt_note_number class (see NOTE_NUMBER_CSS) to the elements
    with display: inline-block (in a CSS rule with a subject from subjects
    or in the style attribute) around the back link at the start of the
    notes with an id from note_ids, or on it (e.g. <span class="fn-nr"> of
    the number): Send to Kindle (KFX) does not show such notes in pop-ups.
    The declarations are removed from the style attributes. Return the
    number of changed notes."""
    changed = 0
    for note_id in note_ids:
        note = find_note(xhtree, note_id)
        if note is None:
            continue
        found = False
        for el in start_backlink_path(note):
            style = el.get('style') or ''
            declarations = style.split(';')
            in_style = any(is_inline_block(d) for d in declarations)
            classes = (el.get('class') or '').split()
            if not in_style and (NOTE_NUMBER_CLASS in classes or not any(
                    matches_subject(el, s) for s in subjects)):
                continue
            if in_style:
                kept = [d.strip() for d in declarations
                        if d.strip() and not is_inline_block(d)]
                if kept:
                    el.set('style', '; '.join(kept))
                else:
                    del el.attrib['style']
            if NOTE_NUMBER_CLASS not in classes:
                el.set('class', ' '.join(classes + [NOTE_NUMBER_CLASS]))
            found = True
        changed += found
    return changed


def add_note_number_style(xhtree):
    """Add the rule of the note numbers (see NOTE_NUMBER_CSS) in a <style>
    element at the end of the <head> (for a file without CSS files)."""
    head = xhtree.find('{%s}head' % XHTMLNS['xhtml'])
    if head is None or any(
            NOTE_NUMBER_RULE in (s.text or '')
            for s in head.iterfind('{%s}style' % XHTMLNS['xhtml'])):
        return
    style = etree.SubElement(head, '{%s}style' % XHTMLNS['xhtml'],
                             {'type': 'text/css'})
    style.text = NOTE_NUMBER_CSS


def convert_note_asides(opftree, rootepubdir):
    """Fix note asides in all XHTML files of the book (see
    convert_note_asides_in_tree), with their CSS styles, move the back links
    of notes in list items without note markup (see fix_list_notes_in_tree)
    and remove soft hyphens from all notes (see
    remove_soft_hyphens_from_notes)."""
    xhtml_hrefs = [posixpath.normpath(unquote(i.get('href', '')))
                   for i in opftree.xpath('//opf:manifest/opf:item',
                                          namespaces=OPFNS)
                   if i.get('media-type') == 'application/xhtml+xml']
    trees = {}
    for href in xhtml_hrefs:
        try:
            trees[href] = etree.parse(os.path.join(rootepubdir, href))
        except (IOError, etree.XMLSyntaxError):
            continue
    targets = set()
    for href, tree in trees.items():
        targets |= noteref_targets(tree, href)
    converted = kept = unhyphenated = moved = numbers = 0
    # the CSS files for the styles of the list items of the converted notes
    css_hrefs = set()
    # the CSS files for the rule of the note numbers (NOTE_NUMBER_CSS)
    number_css_hrefs = set()
    # the texts of the CSS files, for the rules with display: inline-block
    css_cache = {}

    def css_text(css_href):
        if css_href not in css_cache:
            try:
                with open(os.path.join(rootepubdir, css_href),
                          encoding='utf-8') as cf:
                    css_cache[css_href] = cf.read()
            except (IOError, UnicodeDecodeError):
                css_cache[css_href] = ''
        return css_cache[css_href]
    changed_trees = []
    # (tree, CSS files) of the files with kept note asides
    kept_files = []
    for href, tree in trees.items():
        note_ids = {i for f, i in targets if f == href}
        n, k = convert_note_asides_in_tree(tree, note_ids)
        list_notes = fix_list_notes_in_tree(tree)
        moved += len(list_notes)
        m = remove_soft_hyphens_from_notes(tree, note_ids | list_notes)
        unhyphenated += m
        stylesheets = note_list_stylesheets(tree, href)
        b = 0
        if note_ids | list_notes:
            subjects = set()
            for css_href in stylesheets:
                subjects |= inline_block_subjects(css_text(css_href))
            for style in tree.iter('{%s}style' % XHTMLNS['xhtml']):
                subjects |= inline_block_subjects(style.text or '')
            b = mark_inline_block_numbers(tree, note_ids | list_notes,
                                          subjects)
        if b and stylesheets:
            number_css_hrefs.add(stylesheets[0])
        elif b:
            add_note_number_style(tree)
        numbers += b
        if not n and not k and not m and not list_notes and not b:
            continue
        converted += n
        kept += k
        if n and stylesheets:
            # the first one: the book CSS file, not the reset CSS file
            css_hrefs.add(stylesheets[0])
        elif n:
            add_note_list_style(tree)
        if k:
            kept_files.append((tree, stylesheets))
        changed_trees.append((href, tree))
    css_texts = {}
    if converted or kept or number_css_hrefs:
        for c in opftree.xpath('//opf:item[@media-type="text/css"]',
                               namespaces=OPFNS):
            css_href = posixpath.normpath(unquote(c.get('href')))
            try:
                with open(os.path.join(rootepubdir, css_href), 'r',
                          encoding='utf-8', newline='') as cf:
                    css_texts[css_href] = cf.read()
            except (IOError, UnicodeDecodeError) as e:
                print('! WARNING! Unable to add styles of the notes to CSS '
                      'file "%s": %s' % (css_href, e))
    # the border and page break properties of the kept note asides
    resets = set()
    classes = set()
    for tree, _ in kept_files:
        for aside in tree.iter('{%s}aside' % XHTMLNS['xhtml']):
            if NOTE_CLASS in (aside.get('class') or '').split():
                classes |= set(aside.get('class').split())
    for tree, stylesheets in kept_files:
        for style in tree.iter('{%s}style' % XHTMLNS['xhtml']):
            resets |= note_aside_resets(style.text or '', classes)
        for css_href in stylesheets:
            resets |= note_aside_resets(css_texts.get(css_href, ''), classes)
    aside_css_hrefs = set()
    for tree, stylesheets in kept_files:
        if not resets:
            break
        if stylesheets:
            aside_css_hrefs.add(stylesheets[0])
        else:
            add_note_aside_style(tree, resets)
    for href, tree in changed_trees:
        with open(os.path.join(rootepubdir, href), 'wb') as f:
            f.write(etree.tostring(tree, xml_declaration=True,
                                   standalone=False, encoding='utf-8'))
    if unhyphenated:
        print('* Removed soft hyphens from %d notes (pop-up notes on '
              'Kindle)' % unhyphenated)
    if moved:
        print('* Moved back links of %d notes in list items to their '
              'numbers (pop-up notes on Kindle)' % moved)
    if kept:
        print('* Kept %d notes in <aside> elements, with the eqt_note class '
              '(pop-up notes on Kindle)' % kept)
    if converted:
        print('* Converted %d notes from <aside> to list items (pop-up '
              'notes on Kindle)' % converted)
    if numbers:
        print('* Changed inline-block to inline around back links at the '
              'start of %d notes (pop-up notes on Kindle)' % numbers)
    for css_href, css_text in css_texts.items():
        new_text = css_text
        if converted:
            new_text = convert_note_aside_css(new_text)[0]
            if (css_href in css_hrefs and
                    'ol.eqt_notes {' not in new_text):
                new_text = prepend_note_list_css(new_text)
        if css_href in aside_css_hrefs and NOTE_ASIDE_RULE not in new_text:
            new_text = new_text.rstrip('\n') + '\n' + note_aside_css(resets)
        if (css_href in number_css_hrefs and
                NOTE_NUMBER_RULE not in new_text):
            new_text = new_text.rstrip('\n') + '\n' + NOTE_NUMBER_CSS
        if new_text == css_text:
            continue
        try:
            with open(os.path.join(rootepubdir, css_href), 'w',
                      encoding='utf-8', newline='') as cf:
                cf.write(new_text)
        except IOError as e:
            print('! WARNING! Unable to add styles of the notes to CSS '
                  'file "%s": %s' % (css_href, e))
            continue
        print('* Added styles of the notes to "%s"' % css_href)


LINK_ATTR_RE = re.compile(
    r'''\s(?:src|href|xlink:href|poster|data)\s*=\s*(["'])(.*?)\1''', re.S)


def page_image_hrefs(href, xhtree):
    """Paths relative to the OPF of the images shown on the page."""
    return {resolve_href(href, el.get(attr)) for el in xhtree.iter()
            if isinstance(el.tag, str) and
            etree.QName(el).localname in ('img', 'image')
            for attr in ('src', 'href', '{http://www.w3.org/1999/xlink}href')
            if el.get(attr)}


def unused_images(imgs, opftree, rootepubdir):
    """Images from imgs which no file of the book refers to. If a file can't
    be read, none of them is considered unused."""
    imgs = set(imgs) - set(
        opftree.xpath('//opf:item[@id=//opf:meta[@name="cover"]/@content or '
                      'contains(concat(" ", @properties, " "), '
                      '" cover-image ")]/@href', namespaces=OPFNS))
    for item in opftree.xpath(
            '//opf:item[@media-type="application/xhtml+xml" or '
            '@media-type="image/svg+xml" or @media-type="text/css"]',
            namespaces=OPFNS):
        if not imgs:
            break
        path = os.path.join(rootepubdir, item.get('href'))
        try:
            if item.get('media-type') == 'text/css':
                with open(path, 'r', encoding='utf-8') as f:
                    text = f.read()
                imgs = {i for i in imgs
                        if posixpath.basename(i) not in text}
            else:
                # not parsed: the files may still have HTML entities here
                with open(path, 'rb') as f:
                    raw = f.read().decode('utf-8', 'replace')
                imgs -= {resolve_href(item.get('href'),
                                      html.unescape(m.group(2)))
                         for m in LINK_ATTR_RE.finditer(raw)}
        except IOError:
            return set()
    return imgs


def remove_page(href, xhtree, opftree, rootepubdir):
    """Remove the page with its TOC entries and the images used only by it.
    Return the removed images."""
    imgs = page_image_hrefs(href, xhtree)
    remove_toc_entries(href, opftree, rootepubdir)
    remove_file_from_epub(href, opftree, rootepubdir)
    removed_imgs = []
    for img in sorted(unused_images(imgs, opftree, rootepubdir)):
        if opftree.xpath('//opf:item[@href=$h]', h=img, namespaces=OPFNS):
            remove_file_from_epub(img, opftree, rootepubdir)
            removed_imgs.append(img)
    return removed_imgs


def with_images(removed_imgs):
    return (' (with %s)' % ', '.join(removed_imgs)) if removed_imgs else ''


def remove_support_page(href, xhtree, opftree, rootepubdir):
    removed_imgs = remove_page(href, xhtree, opftree, rootepubdir)
    print('* Removed Wolne Lektury support page: %s%s' %
          (href, with_images(removed_imgs)))


PURCHASE_INFO_LABELS = ('zakupiono w sklepie:', 'identyfikator transakcji:',
                        'znak wodny:')


def is_purchase_info_page(xhtree):
    """A page with only the table of the purchase details added by the
    shop."""
    cells = xhtree.xpath('//xhtml:body//xhtml:td', namespaces=XHTMLNS)
    labels = {' '.join(''.join(td.itertext()).replace('­', '').split())
              .lower() for td in cells}
    if not labels.issuperset(PURCHASE_INFO_LABELS):
        return False
    tables = xhtree.xpath('//xhtml:body//xhtml:table', namespaces=XHTMLNS)
    for text in xhtree.xpath('//xhtml:body//text()', namespaces=XHTMLNS):
        owner = text.getparent()
        if text.is_tail:
            owner = owner.getparent()
        if text.strip() and not any(
                t is owner or t in owner.iterancestors() for t in tables):
            return False
    return True


def remove_purchase_info_pages(opftree, rootepubdir):
    """Remove the needless pages with the purchase details."""
    for i in opftree.xpath('//opf:item[@media-type="application/xhtml+xml"]',
                           namespaces=OPFNS):
        try:
            xhtree = etree.parse(os.path.join(rootepubdir, i.get('href')))
        except (IOError, etree.XMLSyntaxError):
            continue
        if is_purchase_info_page(xhtree):
            removed_imgs = remove_page(i.get('href'), xhtree, opftree,
                                       rootepubdir)
            print('* Needless info page removed: %s%s' %
                  (i.get('href'), with_images(removed_imgs)))
    return opftree


def remove_fundraising_pages(opftree, rootepubdir):
    """Remove the fundraising pages inserted between the chapters of the
    Wolne Lektury books and the support page at the end."""
    if not is_wolnelektury_book(opftree):
        return opftree, False
    removed = []
    items = opftree.xpath('//opf:item[@media-type="application/xhtml+xml"]',
                          namespaces=OPFNS)
    for i in items:
        try:
            xhtree = etree.parse(os.path.join(rootepubdir, i.get('href')))
        except (IOError, etree.XMLSyntaxError):
            continue
        if is_fundraising_page(xhtree):
            remove_file_from_epub(i.get('href'), opftree, rootepubdir)
            removed.append(i.get('href'))
        elif is_support_page(xhtree):
            remove_support_page(i.get('href'), xhtree, opftree, rootepubdir)
    if removed:
        print('* Removed %d Wolne Lektury fundraising %s: %s' %
              (len(removed), 'page' if len(removed) == 1 else 'pages',
               ', '.join(removed)))
    else:
        print('! WARNING! Wolne Lektury book without fundraising pages '
              '(div.fundraising), check if their markup has changed.')
    return opftree, bool(removed)


def remove_file_from_epub(file_rel_to_opf, opftree, rootepubdir):
    item = opftree.xpath('//opf:item[@href="' + file_rel_to_opf + '"]',
                         namespaces=OPFNS)[0]
    # the file does not have to be in the spine
    for item_ncx in opftree.xpath('//opf:itemref[@idref="' + item.get('id') +
                                  '"]', namespaces=OPFNS):
        item_ncx.getparent().remove(item_ncx)
    for ref in opftree.xpath('//opf:guide/opf:reference[@href]',
                             namespaces=OPFNS):
        if unquote(ref.get('href').split('#')[0]) == file_rel_to_opf:
            ref.getparent().remove(ref)
    item.getparent().remove(item)
    os.remove(os.path.join(rootepubdir, file_rel_to_opf))


def skip_not_well_formed(xhfile, e):
    """Report an XHTML file that cannot be parsed; it is left as it is."""
    global qfixerr
    print('! ERROR! File skipped: ' + os.path.basename(xhfile) +
          '. NOT well formed: "' + str(e) + '"')
    qfixerr = True
    return 1


def process_xhtml_file(xhfile, opftree, _resetmargins, skip_hyph, opf_path,
                       is_reset_css, opf_dir_abs, is_xml_ext_fixed, book_lang,
                       hidden_divs, hidden_classes,
                       class_styles, thin_space_files, invisible_runs,
                       kindle_leftovers=None, pagebreak_ids=None,
                       style_sheets=None, hyphen_min=None,
                       wrong_langs=frozenset()):
    global qfixerr
    try:
        with open(xhfile, 'r', encoding='utf-8') as content_file:
            c = content_file.read()
    except IOError as e:
        print('! ERROR! File skipped: %s. Problem with processing: '
              '%s' % (os.path.basename(xhfile), e))
        qfixerr = True
        return 1
    # placeholder
    for key in entities.keys():
        c = c.replace(key, entities[key])
    try:
        xhtree = etree.fromstring(c.encode('utf-8'), parser=etree.XMLParser(
            recover=False))
    except etree.XMLSyntaxError as e:
        if ('XML declaration allowed only at the '
                'start of the document' in str(e)):
            try:
                xhtree = etree.fromstring(
                    c[c.find('<?xml'):].encode('utf-8'),
                    parser=etree.XMLParser(recover=False))
            except etree.XMLSyntaxError as e2:
                return skip_not_well_formed(xhfile, e2)
        elif ('Namespace prefix mbp on pagebreak is not defined' in str(e)):
            c = c.replace('<html>', 
                          '<html xmlns="http://www.w3.org/1999/xhtml">')
            c = c.replace('<html ', '<html xmlns:mbp="https://kindlegen''.s3.'
                          'amazonaws.com/AmazonKindlePublishingGuidelines'
                          '.pdf" ')
            try:
                xhtree = etree.fromstring(
                    c.encode('utf-8'), parser=etree.XMLParser(recover=False))
            except etree.XMLSyntaxError as e2:
                return skip_not_well_formed(xhfile, e2)
            for pbrk in xhtree.xpath('//mbp:pagebreak', namespaces=MBPNS):
                pbrk.addnext(etree.XML(
                    "<div style='page-break-before: always'/>"))
        elif re.search(
                r'Opening and ending tag mismatch: body line \d+ and html', 
                str(e)):
            try:
                xhtree = etree.fromstring(
                    c.replace('</html>', '</body></html>'),
                    parser=etree.XMLParser(recover=False)
                )
            except Exception:
                return skip_not_well_formed(xhfile, e)
        else:
            return skip_not_well_formed(xhfile, e)

    # remove a hidden <div><span/></div> at the end of <body>
    for i in etree.XPath("//xhtml:body", namespaces=XHTMLNS)(xhtree):
        try:
            if (
                len(i) > 0 and
                i[-1].text is None and
                i[-1].tail is None and
                i[-1].tag == "{http://www.w3.org/1999/xhtml}div" and
                i[-1][0].tag == "{http://www.w3.org/1999/xhtml}span" and
                len(i[-1]) == 1 and
                i[-1][0].get('style').replace(' ', '').replace(
                    ';', ''
                ) == 'color:whitefont-size:1px' and
                len(i[-1][0]) == 0 and
                i[-1][0].text is None and
                i[-1][0].tail is None
            ):
                print('* Removing hidden <div><span/></div>...')
                remove_node(i[-1])
        except Exception:
            continue

    removed = remove_invisible_runs(xhtree)
    if removed:
        invisible_runs[xhfile] = removed

    removed = remove_amzn_attributes(xhtree)
    if removed:
        print('* Removed %d amzn-* attributes from "%s"' %
              (removed, os.path.basename(xhfile)))

    # EPUB 3 allows an empty language (unknown language), EPUB 2 doesn't
    if opftree.xpath('//opf:package',
                     namespaces=OPFNS)[0].get('version') != '3.0':
        removed = remove_empty_lang_attributes(xhtree)
        if removed:
            print('* Removed %d empty lang attributes from "%s"' %
                  (removed, os.path.basename(xhfile)))

    removed = remove_kindle_leftovers(xhtree, pagebreak_ids)
    if kindle_leftovers is not None:
        for i, n in enumerate(removed):
            kindle_leftovers[i] += n

    moved = move_head_elements_from_body(xhtree)
    if moved:
        print('* Moved %d head elements from <body> to <head> in "%s"' %
              (moved, os.path.basename(xhfile)))

    # remove reset spans of marked texts
    deltag = "epubqtoolsdelme"  # bogus temporary tag
    for i in MARKED_CLASSES:
        marked_spans = etree.XPath("//xhtml:span[contains(@class, 'reset') "
                               "and contains(@class, '" + i + "')]",
                               namespaces=XHTMLNS)(xhtree)
        for w in marked_spans:
            w.tag = deltag
    etree.strip_tags(xhtree, deltag)  # strip bogus tags with attributes
    # before fixing conjunctions which would turn some of them into nbsp
    if remove_thin_spaces_after_spaces(xhtree):
        thin_space_files.append(xhfile)
    # workaround strange strip tag bug during hyphenation:
    xhtree = etree.fromstring(etree.tostring(xhtree, encoding='utf-8'))
    # print(etree.tostring(xhtree))
    if not is_no_language(book_lang):
        centered = (centered_elements(xhtree, xhfile, style_sheets)
                    if style_sheets is not None and not skip_hyph
                    else frozenset())
        xhtree = hyphenate_and_fix_conjunctions(
            xhtree, HYPHEN_MARK,
            None if skip_hyph else hyphenator_for(book_lang, hyphen_min)[0],
            skip_hyph, book_lang, centered, hyphen_min, wrong_langs)
    xhtree = fix_styles(xhtree)
    if is_xml_ext_fixed:
        xhtree = xml2html_fix_references(xhtree, os.path.dirname(xhfile),
                                         False)
    if _resetmargins and not is_reset_css:
        xhtree = append_reset_css(xhtree, xhfile, opf_path, opftree)
    xhtree = modify_problematic_styles(xhtree)
    markers = xhtree.xpath('//xhtml:span[starts-with(text(), "===")]',
                           namespaces=XHTMLNS)
    hidden_divs2 = xhtree.xpath(
        '//xhtml:div[@style="padding:0;border:0;text-indent:0;'
        'line-height:normal;margin:0 1cm 0.5cm 1cm;font-size:0pt;'
        'color:#FFFFFF;text-decoration:none;text-align:left;'
        'background:none;display:none;"]',
        namespaces=XHTMLNS
    )
    for hd in hidden_divs2:
        remove_node(hd)
    for m in markers:
        parent = m.getparent()
        remove_node(m)
        if ''.join(parent.itertext()) == '' and len(parent) == 0:
            remove_node(parent)

    # hidden div at the end of <body>
    remove_trailing_hidden_div(xhtree, hidden_divs, hidden_classes,
                               class_styles)
    
    book_title = ''.join(opftree.xpath('//dc:title[1]//text()',
                                       namespaces=DCNS)).strip()
    if book_title and fill_empty_titles(xhtree, book_title):
        print('* Filled empty <title> with the book title in "%s"'
              % os.path.basename(xhfile))
    if book_title and add_missing_titles(xhtree, book_title):
        print('* Added missing <title> with the book title in "%s"'
              % os.path.basename(xhfile))

    fixed_urls = remove_url_line_breaks(xhtree)
    if fixed_urls:
        print('* Removed line breaks from %d URLs in "%s"'
              % (fixed_urls, os.path.basename(xhfile)))
    fixed_urls = quote_invalid_url_chars(xhtree)
    if fixed_urls:
        print('* Percent-encoded invalid characters in %d URLs in "%s"'
              % (fixed_urls, os.path.basename(xhfile)))

    # remove meta charsets
    _metacharsets = xhtree.xpath('//xhtml:meta[@charset="utf-8"]',
                                 namespaces=XHTMLNS)
    for mch in _metacharsets:
        mch.getparent().remove(mch)

    # remove useless <?fragment ?> processing-instructions
    p_is = etree.XPath('//processing-instruction("fragment")')(xhtree)
    for p in p_is:
        remove_node(p)

    with open(xhfile, 'wb') as f:
        f.write(etree.tostring(xhtree, pretty_print=True, xml_declaration=True,
                standalone=False, encoding='utf-8', doctype=set_dtd(opftree)))


def xml_error(text):
    """Return the parser error of the XML text, or None when it is well
    formed. HTML entities are read as process_xhtml_file reads them."""
    for key in entities.keys():
        text = text.replace(key, entities[key])
    try:
        etree.fromstring(text.encode('utf-8'),
                         parser=etree.XMLParser(recover=False))
    except etree.XMLSyntaxError as e:
        return str(e)
    return None


def undeclared_prefix_error(text, prefix):
    """True when the XML text cannot be parsed only because the namespace
    prefix is used without its declaration."""
    error = xml_error(text)
    return error is not None and 'Namespace prefix %s ' % prefix in error


def declare_epub_prefix(text):
    """Return the XHTML text with the epub prefix declared on <html>, or
    None when the file needs no change. Instapaper writes
    <nav epub:type="toc"> without xmlns:epub: the file is not well formed
    (EPUB 3.3 D.1.4: all prefixes except the reserved ones MUST be
    declared; epub is not reserved), so the program skipped it and some
    readers show no table of contents."""
    if 'xmlns:epub' in text or not undeclared_prefix_error(text, 'epub'):
        return None
    new = re.sub(r'<html(?=[\s/>])',
                 '<html xmlns:epub="%s"' % EPUBNS['epub'], text, count=1)
    return None if new == text else new


BODY_START_RE = re.compile(r'<body[\s/>]')
HEAD_END_RE = re.compile(r'</head\s*>')
END_TAGS_RE = re.compile(r'(\s*</body\s*>)?(\s*</html\s*>)?\s*\Z')
COMMENTED_XML_DECL_RE = re.compile(r'\A(\ufeff?)<!--(\?xml\b[^>]*?\?)-->')


def add_missing_body_tags(text):
    """Return the XHTML text with the missing <body>, </body> and </html>
    tags added and the list of the added tags, or (None, []) when the file
    needs no change or the change would not make it well formed.
    Instapaper (2026-12, articles from weekend.gazeta.pl) writes some
    articles through an HTML serializer that omits these optional tags
    and turns the XML declaration into the comment <!--?xml ...?-->: in
    HTML the file is valid, in XHTML it is not well formed and the program
    skipped it (no hyphenation, no fixes)."""
    if BODY_START_RE.search(text):
        return None, []
    head_end = HEAD_END_RE.search(text)
    if head_end is None or xml_error(text) is None:
        return None, []
    nl = '\r\n' if '\r\n' in text else '\n'
    rest = text[head_end.end():]
    end = END_TAGS_RE.search(rest)
    added = ['<body>']
    if end.group(1) is None:
        added.append('</body>')
    if end.group(2) is None:
        added.append('</html>')
    new = (text[:head_end.end()] + nl + '<body>' + rest[:end.start()] +
           nl + '</body>' + nl + '</html>' + nl)
    new = COMMENTED_XML_DECL_RE.sub(r'\1<\2>', new)
    if xml_error(new) is not None:
        return None, []
    return new, added


MBP_META_RE = re.compile(
    r'[ \t]*<mbp:meta\b[^>]*?(?:/>|>.*?</mbp:meta\s*>)[ \t]*(?:\r?\n)?',
    re.S)


def remove_undeclared_mbp_meta(text):
    """Return the NCX text without the <mbp:meta> elements and the number
    of them, or (None, 0) when the file needs no change. Instapaper writes
    <mbp:meta name="author"> notes (old Kindle markup) into the navPoints
    without xmlns:mbp: the NCX is not well formed and the book could not
    be fixed. Declaring the prefix would not help: NCX does not allow
    mbp:meta (EpubCheck) and readers do not show it."""
    if 'xmlns:mbp' in text or not undeclared_prefix_error(text, 'mbp'):
        return None, 0
    new, count = MBP_META_RE.subn('', text)
    return (new, count) if count else (None, 0)


def fix_not_well_formed_files(opftree, rootepubdir):
    """Make the files that are not well formed only because of an
    undeclared namespace prefix or the missing <body> tags readable,
    before anything parses them."""
    for item in opftree.xpath('//opf:item[@href]', namespaces=OPFNS):
        media_type = item.get('media-type')
        if media_type not in ('application/xhtml+xml', 'text/html',
                              'application/x-dtbncx+xml'):
            continue
        path = os.path.join(rootepubdir, unquote(item.get('href')))
        try:
            with open(path, encoding='utf-8', newline='') as f:
                text = f.read()
        except (IOError, UnicodeDecodeError):
            continue
        if media_type == 'application/x-dtbncx+xml':
            if '<mbp:meta' not in text:
                continue
            new, count = remove_undeclared_mbp_meta(text)
            if new is None:
                continue
            print('* Removing %d <mbp:meta> %s with the undeclared "mbp" '
                  'namespace prefix from "%s"...' % (
                      count, 'element' if count == 1 else 'elements',
                      os.path.basename(path)))
        else:
            new = None
            if not BODY_START_RE.search(text):
                new, added = add_missing_body_tags(text)
                if new is not None:
                    print('* Adding the missing %s tags to "%s"...' % (
                        ', '.join(added[:-1]) + ' and ' + added[-1]
                        if len(added) > 1 else added[0],
                        os.path.basename(path)))
                    text = new
            if 'epub:' in text:
                declared = declare_epub_prefix(text)
                if declared is not None:
                    print('* Declaring the undeclared "epub" namespace '
                          'prefix in "%s"...' % os.path.basename(path))
                    new = declared
            if new is None:
                continue
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(new)


def process_epub(_tempdir, _resetmargins, skip_hyph, arg_justify, arg_left,
                 del_colors, del_fonts, html_margin, skip_pages, pages=None,
                 hyphen_min=None):
    global qfixerr
    qfixerr = False
    opf_dir, opf_file_path, is_fixed = find_roots(_tempdir)
    if opf_dir is None:
        # no container.xml and no OPF file - skip this book, not the batch
        print('! Unable to proceed...')
        return True
    opf_dir_abs = os.path.join(_tempdir, opf_dir)
    opf_file_path_abs = os.path.join(_tempdir, opf_file_path)

    # remove obsolete files
    for roott, dirst, filest in os.walk(_tempdir):
        for f in filest:
            if '.DS_Store' in f:
                os.remove(os.path.join(roott, f))
    try:
        os.remove(os.path.join(_tempdir, 'META-INF', 'calibre_bookmarks.txt'))
    except OSError:
        pass
    try:
        os.remove(os.path.join(_tempdir, 'iTunesMetadata.plist'))
    except OSError:
        pass
    try:
        os.remove(os.path.join(_tempdir, 'msg.txt'))
    except OSError:
        pass

    # append com.apple.ibooks.display-options.xml file
    ibooks_file = os.path.join(_tempdir, 'META-INF',
                               'com.apple.ibooks.display-options.xml')
    if not os.path.exists(ibooks_file) and not del_fonts:
        print('* Adding com.apple.ibooks.display-options.xml '
              'file...')
        with open(ibooks_file, 'wb') as f:
            data = read_resource('com.apple.ibooks.display-options.xml')
            f.write(data)
    elif os.path.exists(ibooks_file) and del_fonts:
        print('* Removing needless com.apple.ibooks.display-options.xml '
              'file...')
        try:
            os.remove(os.path.join(_tempdir, 'META-INF',
                                   'com.apple.ibooks.display-options.xml'))
        except OSError:
            pass

    parser = etree.XMLParser(remove_blank_text=True)
    try:
        opftree = etree.parse(opf_file_path_abs, parser)
    except (etree.XMLSyntaxError, IOError) as e:
        print('! CRITICAL! XML file "%s" is not well '
              'formed: "%s"' % (os.path.basename(opf_file_path_abs),
                                str(e)))
        print('! Unable to proceed...')
        return True
    titles = opftree.xpath('//dc:title', namespaces=DCNS)
    if len(titles) == 0:
        print('! CRITICAL! dc:title (book title) element is NOT '
              'defined in OPF file. Unable to proceed...')
        return True
    fix_not_well_formed_files(opftree, opf_dir_abs)
    try:
        etree.XPath('//opf:item[@media-type="application/x-dtbncx+xml"]',
                    namespaces=OPFNS)(opftree)[0].get('href')
    except IndexError:
        print('* NCX file element is NOT defined in OPF file (this is a '
              'valid EPUB 3 book without a NCX). Trying to generate a '
              'NCX file from the EPUB 3 navigation document...')
        opftree = generate_ncx_from_nav(opftree, opf_dir_abs)
        try:
            etree.XPath(
                '//opf:item[@media-type="application/x-dtbncx+xml"]',
                namespaces=OPFNS
            )(opftree)[0].get('href')
        except IndexError:
            print('! CRITICAL! NCX file element is NOT defined in OPF '
                  'file and it was NOT possible to generate one. '
                  'Unable to proceed...')
            return True
    opftree = unquote_urls(opftree)

    opftree, is_xml_ext_fixed = xml2html_extension(opftree, opf_dir_abs)
    opftree = remove_spaces_from_names(opftree, opf_dir_abs)

    fix_ncx(opftree, opf_dir_abs)

    _xhtml_files, _xhtml_file_paths = find_xhtml_files(opf_dir_abs, opftree)
    missing = [p for f, p in zip(_xhtml_files, _xhtml_file_paths)
               if not os.path.isfile(f)]
    if missing:
        print('! CRITICAL! %d of %d text (XHTML) files listed in the book '
              'are missing (e.g. "%s"). Unable to proceed...'
              % (len(missing), len(_xhtml_files), missing[0]))
        return True

    opftree = fix_various_opf_problems(opftree, opf_dir_abs, _xhtml_files,
                                       _xhtml_file_paths)
    opftree = fix_ncx_dtd_uid(opftree, opf_dir_abs)
    opftree = fix_meta_cover_order(opftree)

    opftree = fix_mismatched_covers(opftree, opf_dir_abs)

    fix_css_values(opftree, opf_dir_abs)

    # parse encryption.xml file
    enc_file = os.path.join(_tempdir, 'META-INF', 'encryption.xml')
    if os.path.exists(enc_file):
        if not process_encryption(enc_file, opftree):
            # not a font obfuscation (e.g. DRM) - removing encryption.xml
            # would produce a broken book that looks like a plain EPUB
            print('! CRITICAL! encryption.xml describes encryption other '
                  'than font obfuscation (DRM?).')
            print('! Unable to proceed...')
            return True
        os.remove(enc_file)
    decrypt_unlisted_fonts(opftree, opf_dir_abs)
    convert_ttc_fonts(opftree, opf_dir_abs)
    try:
        book_lang = opftree.xpath("//dc:language", namespaces=DCNS)[0].text
    except IndexError:
        book_lang = ''
    book_lang = (book_lang or '').strip()
    # a dictionary for the book language: Polish one of epubQTools or
    # one of calibre (none without calibre)
    if not skip_hyph:
        book_hyph, dic_name = hyphenator_for(book_lang, hyphen_min)
        if book_hyph is None and is_no_language(book_lang):
            print('* The language of the book is unknown ("%s"). '
                  'Hyphenating is turned OFF...' % book_lang)
            skip_hyph = True
        elif book_hyph is None:
            print('* No hyphenation dictionary for the book language "%s" '
                  '(%s). Hyphenating is turned OFF...' %
                  (book_lang, dic_name))
            skip_hyph = True
        elif not is_polish(book_lang):
            print('* Hyphenation dictionary for the book language "%s": %s'
                  % (book_lang, dic_name))
        if book_hyph is not None and hyphen_min and \
                tuple(hyphen_min) != HYPHEN_MIN_DEFAULT:
            # the numbers used: the dictionary may have longer parts
            print('* Hyphenation minimum: %d/%d' % (book_hyph.left,
                                                    book_hyph.right))
    is_hyphenated = not skip_hyph
    if _resetmargins:
        print('* Setting custom CSS styles...')
        opftree, is_reset_css = append_reset_css_file(
            opftree, opf_dir_abs, del_fonts, html_margin, skip_hyph
        )
        link_reset_css = True
    elif is_hyphenated:
        # --skip-reset-css: only "hyphens: manual", so the reader breaks
        # words at the inserted soft hyphens only
        print('* Setting hyphenation-only CSS style...')
        opftree, is_reset_css = append_hyphen_css_file(opftree, opf_dir_abs)
        link_reset_css = True
    else:
        is_reset_css = False
        link_reset_css = False
    # a reset file from an earlier qfix keeps its old hyphenation otherwise
    set_reset_css_hyphens(opftree, opf_dir_abs, auto=skip_hyph)
    opftree = remove_jacket(opftree, opf_dir_abs)
    opftree, is_fund_removed = remove_fundraising_pages(opftree, opf_dir_abs)
    opftree = remove_purchase_info_pages(opftree, opf_dir_abs)
    _xhtml_files, _xhtml_file_paths = find_xhtml_files(opf_dir_abs, opftree)
    opftree = fix_html_toc(opftree, opf_dir_abs, _xhtml_files,
                           _xhtml_file_paths, book_lang)
    fix_toc_landmark(opftree, opf_dir_abs, book_lang)
    convert_dl_to_ul(opftree, opf_dir_abs)
    if is_hyphenated:
        print('* Hyphenating texts...')
    hidden_divs = {}
    hidden_classes = set()
    class_styles = find_class_styles(opftree, opf_dir_abs)
    style_sheets = StyleSheets()
    thin_space_files = []
    invisible_runs = {}
    kindle_leftovers = [0, 0, 0]
    pagebreak_ids = kindle_pagebreak_keep_ids(opftree, opf_dir_abs,
                                              _xhtml_files)
    wrong_langs = wrongly_marked_languages(parsed_pages(_xhtml_files),
                                           book_lang)
    for s in _xhtml_files:
        process_xhtml_file(s, opftree, link_reset_css, skip_hyph, opf_dir_abs,
                           is_reset_css, opf_dir_abs, is_xml_ext_fixed,
                           book_lang, hidden_divs,
                           hidden_classes, class_styles, thin_space_files,
                           invisible_runs, kindle_leftovers, pagebreak_ids,
                           style_sheets, hyphen_min, wrong_langs)
    print_hidden_divs(hidden_divs)
    print_kindle_leftovers(kindle_leftovers)
    if thin_space_files:
        print('* Removed thin spaces after spaces in %d %s' %
              (len(thin_space_files),
               'file' if len(thin_space_files) == 1 else 'files'))
    if invisible_runs:
        runs = sum(invisible_runs.values())
        print('* Removed %d %s of invisible characters in %d %s' %
              (runs, 'run' if runs == 1 else 'runs', len(invisible_runs),
               'file' if len(invisible_runs) == 1 else 'files'))
    hidden_names = {text for text in hidden_divs if text}
    opftree = remove_info_pages(opftree, opf_dir_abs)
    opftree = html_cover_first(opftree)
    opftree = fix_nav_in_cover_file(opftree, opf_dir_abs)
    remove_nav_aria_labels(opftree, opf_dir_abs)
    removed = remove_empty_toc_entries(opftree, opf_dir_abs)
    if removed:
        print('* Removed %d empty entries from the TOC' % removed)
    fix_links(opftree, opf_dir_abs)
    convert_note_asides(opftree, opf_dir_abs)
    remove_text_from_html_cover(opftree, opf_dir_abs)
    if del_fonts:
        opftree = remove_fonts(opftree, opf_dir_abs)
    if arg_justify:
        print('* Replacing "text-align: left" with "text-align: justify" in '
              'all CSS files...')
        modify_css_align(opftree, opf_dir_abs, 'justify', del_colors)
    if arg_left:
        print('* Replacing "text-align: justify" with "text-align: left" in '
              'all CSS files...')
        modify_css_align(opftree, opf_dir_abs, 'left', del_colors)
    image_names = remove_hidden_div_texts_from_images(opftree, opf_dir_abs,
                                                      hidden_names)
    # classes of the hidden divs, named with the texts appended to images
    # and of the removed reset spans, not used by other elements
    extra_classes = (hidden_classes | (image_names - hidden_names) |
                     set(MARKED_CLASSES))
    if is_fund_removed:
        extra_classes.add('fundraising')
    if kindle_leftovers[2]:
        extra_classes.add(KINDLE_PAGEBREAK)
    if extra_classes:
        used = used_classes(_xhtml_files)
        if used is not None:
            extra_classes -= used
        else:
            extra_classes = set()
    remove_hidden_div_classes(opftree, opf_dir_abs,
                              hidden_names | extra_classes)
    if not skip_pages:
        add_page_list(opftree, opf_dir_abs, pages)
    # write all OPF changes back to file
    opftree = quote_urls(opftree)
    with open(opf_file_path_abs, 'wb') as f:
        f.write(etree.tostring(opftree.getroot(), pretty_print=True,
                standalone=False, xml_declaration=True, encoding='utf-8'))
    return False


def process_corrupted_zip(e, root, f, zipbinf):
    if sys.platform == 'win32':
        print('! ERROR! Corrupted EPUB file. Unable to fix it...')
        finish_with_problems(f)
        return 1
    print('* EPUB file "%s" is corrupted! Trying to fix it...'
          % f, end=' ')
    zipbinpath = 'zip'
    if 'differ' in str(e):
        zipp = subprocess.Popen([
            zipbinpath, '-FF', '%s' % str(os.path.join(root, f)), '--out',
            '%s' % str(os.path.join(root, 'fixed_' + f))
        ], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        zippout, zipperr = zipp.communicate()
        print('FIXED')
        return os.path.join(root, 'fixed_' + f)
    elif 'Bad CRC-32 for file' in str(e):
        zipp = subprocess.Popen([
            zipbinpath, '-d', '%s' % str(os.path.join(root, f)),
            str(e).split("'")[1],
            '--out', '%s' % str(os.path.join(root, 'fixed_' + f))
        ], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        zippout, zipperr = zipp.communicate()
        print('FIXED (with WARNING!)')
        print('! WARNING! Corrupted file "%s" was removed from EPUB file' %
              str(e).split("'")[1])
        return os.path.join(root, 'fixed_' + f)
    else:
        print('NOT FIXED')
        print('! ERROR! ' + str(e))
        finish_with_problems(f)
        return 1


CSS_COLOR_DECL = re.compile(
    r'(?<![\w-])(?:background-)?color\s*:[^;]*(?:;\s*|$)', re.IGNORECASE)


def remove_css_colors(css):
    """Remove the whole color and background-color declarations. Only the
    insides of {...} blocks are touched, so selectors (e.g. ".color:hover")
    stay, and other properties ending with "color" (border-color) are kept."""
    return re.sub(r'\{([^{}]*)\}',
                  lambda m: '{' + CSS_COLOR_DECL.sub('', m.group(1)) + '}',
                  css)


def modify_css_align(opftree, opfdir, mode, del_colors):
    global qfixerr
    if mode == 'justify':
        searchmode = 'left'
    elif mode == 'left':
        searchmode = 'justify'
    cssitems = opftree.xpath('//opf:item[@media-type="text/css"]',
                             namespaces=OPFNS)
    for c in cssitems:
        try:
            with open(os.path.join(opfdir, c.get('href')), mode='r+', 
                      encoding='utf-8') as cf:
                cc = cf.read()
                cc = re.sub(r'text-align\s*:\s*' + searchmode,
                            'text-align: ' + mode, cc)
                if del_colors:
                    print('* Removing all color definitions from all '
                          'CSS files...')
                    cc = remove_css_colors(cc)
                cf.seek(0)
                cf.truncate()
                cf.write(cc)
        except IOError:
            pass


def decode_b64_name(name):
    """Return the decoded text if the name is base64, else None."""
    try:
        text = base64.b64decode(name + '=' * (-len(name) % 4),
                                validate=True).decode('utf-8')
    except (binascii.Error, UnicodeDecodeError):
        return None
    return text if text.isprintable() else None


def with_decoded(name):
    """The name and its decoded text, if the name is base64."""
    decoded = decode_b64_name(name)
    return name + (' -> ' + decoded if decoded is not None else '')


def fix_css_values(opftree, opfdir):
    """Replace unusual spaces (e.g. U+00A0) in CSS values with normal spaces
    and insert missing semicolons, so the declarations are not dropped by
    readers. Remove @page descriptors (e.g. "size") outside @page. Correct
    typos in property names (e.g. "magrin-top")."""
    cssitems = opftree.xpath('//opf:item[@media-type="text/css"]',
                             namespaces=OPFNS)
    css_texts = []
    for c in cssitems:
        css_path = os.path.join(opfdir, c.get('href'))
        try:
            # newline='' keeps the original line endings
            with open(css_path, 'r', encoding='utf-8', newline='') as cf:
                css_texts.append((c, css_path, cf.read()))
        except (IOError, UnicodeDecodeError) as e:
            print('! WARNING! Unable to read CSS file "%s": %s' %
                  (c.get('href'), e))
    # font names of all files decide about zero width spaces
    families = set()
    for c, css_path, css_text in css_texts:
        families |= font_face_families(css_text)
    for c, css_path, css_text in css_texts:
        new_css_text, count = fix_unusual_spaces(css_text, families)
        if count:
            print('* Replaced %d non-breaking or other unusual spaces with '
                  'normal spaces in CSS values in "%s"'
                  % (count, c.get('href')))
        new_css_text, semicolons = fix_missing_semicolons(new_css_text)
        if semicolons:
            print('* Inserted %d missing semicolons in CSS values in "%s"'
                  % (semicolons, c.get('href')))
        new_css_text, descriptors = remove_page_descriptors(new_css_text)
        if descriptors:
            print('* Removed %d @page descriptors (e.g. "size") used outside '
                  '@page in "%s"' % (descriptors, c.get('href')))
        new_css_text, sources = remove_src_descriptors(new_css_text)
        if sources:
            print('* Removed %d "src" descriptors used outside @font-face '
                  'in "%s"' % (sources, c.get('href')))
        new_css_text, typos = fix_property_typos(new_css_text)
        for typo, fix in typos:
            print('* Corrected a typo in CSS property name "%s" -> "%s" in '
                  '"%s"' % (typo, fix, c.get('href')))
        if (not count and not semicolons and not descriptors and
                not sources and not typos):
            continue
        try:
            with open(css_path, 'w', encoding='utf-8', newline='') as cf:
                cf.write(new_css_text)
        except IOError as e:
            print('! WARNING! Unable to write CSS file "%s": %s' %
                  (c.get('href'), e))


def remove_hidden_div_classes(opftree, opfdir, hidden_names):
    """Remove rules of classes named with the texts of the hidden divs in
    XHTML files from all CSS files."""
    if not hidden_names:
        return
    removed_from = {}
    cssitems = opftree.xpath('//opf:item[@media-type="text/css"]',
                             namespaces=OPFNS)
    for c in cssitems:
        css_path = os.path.join(opfdir, c.get('href'))
        try:
            # newline='' keeps the original line endings
            with open(css_path, 'r', encoding='utf-8', newline='') as cf:
                css_text = cf.read()
        except (IOError, UnicodeDecodeError) as e:
            print('! WARNING! Unable to read CSS file "%s": %s' %
                  (c.get('href'), e))
            continue
        new_css_text, removed = remove_class_rules(css_text, hidden_names)
        if not removed:
            continue
        try:
            with open(css_path, 'w', encoding='utf-8', newline='') as cf:
                cf.write(new_css_text)
        except IOError as e:
            print('! WARNING! Unable to write CSS file "%s": %s' %
                  (c.get('href'), e))
            continue
        for name in removed:
            removed_from.setdefault(name, []).append(c.get('href'))
    for name, hrefs in sorted(removed_from.items()):
        print('* Removed class .%s from CSS: %s' %
              (with_decoded(name), ', '.join(hrefs)))


def image_data_end(data):
    """Offset of the end of the image data in a JPEG, PNG, GIF or WebP file
    (anything after it is not a part of the image), or None."""
    if data.startswith(b'\xff\xd8'):
        eoi = data.rfind(b'\xff\xd9')
        return None if eoi == -1 else eoi + 2
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        iend = data.rfind(b'IEND')
        # the IEND chunk type is followed by its CRC
        return None if iend == -1 else iend + 8
    if data.startswith((b'GIF87a', b'GIF89a')):
        trailer = data.rfind(b';')
        return None if trailer == -1 else trailer + 1
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return 8 + int.from_bytes(data[4:8], 'little')
    return None


def remove_hidden_div_texts_from_images(opftree, opfdir, hidden_names):
    """Remove the texts of the hidden divs in XHTML files (or base64 names,
    if a book has no hidden divs) appended to image files (JPEG, PNG, GIF,
    WebP) after the end of the image data. Return the removed texts."""
    removed_from = {}
    for i in opftree.xpath('//opf:item[starts-with(@media-type, "image/")]',
                           namespaces=OPFNS):
        img_path = os.path.join(opfdir, i.get('href'))
        try:
            with open(img_path, 'rb') as f:
                data = f.read()
        except IOError:
            continue
        end = image_data_end(data)
        if end is None:
            continue
        name = data[end:].strip().decode('ascii', errors='replace')
        if name not in hidden_names and not (
                len(name) >= 8 and HIDDEN_DIV_TEXT_RE.fullmatch(name) and
                decode_b64_name(name) is not None):
            continue
        with open(img_path, 'wb') as f:
            f.write(data[:end])
        removed_from.setdefault(name, []).append(i.get('href'))
    for name, hrefs in sorted(removed_from.items()):
        print('* Removed appended text %s from images: %s' %
              (with_decoded(name), ', '.join(hrefs)))
    return set(removed_from)


def insert_page_markers(raw, nr, page_lines=PAGE_LINES):
    """Insert empty <span id="eqt_page_N"></span> markers of approximate
    pages into the body of the XHTML text, numbered from nr + 1.
    Model calibrated on Polish books with print page numbers: a block
    (paragraph, heading, list item...) takes ceil(chars / 68) lines and a
    page has 29 lines (page_lines, may be a fraction). A marker is placed
    before the first word of the page; in a <nav> (empty spans are invalid there) it waits until after
    the nav. Soft hyphens are not counted.
    Returns the new text and the list of the inserted page numbers."""
    body = re.search(r'<body\b[^>]*>', raw)
    if body is None:
        return raw, []
    out = [raw[:body.end()]]
    pages = []
    lines = 0               # lines of the finished blocks
    chars = 0               # visible characters of the current block
    next_page = page_lines  # first line of the next page
    pending = False         # a page started, its marker waits for a word
    after_space = True
    skip = None             # <script>, <style> or <svg> being skipped
    depth = 0               # its nesting depth
    nav = 0                 # <nav> nesting depth
    for part in PAGE_TAG_RE.split(raw[body.end():]):
        if part.startswith('<'):
            m = PAGE_NAV_RE.match(part)
            if m and not part.endswith('/>'):
                nav = max(nav + (-1 if m.group(1) else 1), 0)
            m = PAGE_SKIP_RE.match(part)
            if m and not part.endswith('/>'):
                name = m.group(2).lower()
                if skip is None and not m.group(1):
                    skip, depth = name, 1
                elif name == skip:
                    depth += -1 if m.group(1) else 1
                    if not depth:
                        skip = None
            elif skip is None and PAGE_BLOCK_RE.match(part):
                after_space = True
                if chars:
                    lines += -(-chars // PAGE_LINE_CHARS)
                    chars = 0
                    if lines >= next_page:
                        pending = True
                        next_page += page_lines
            out.append(part)
            continue
        if skip is not None:
            out.append(part)
            continue
        text = []
        for c in PAGE_CHAR_RE.findall(part):
            if c[0] in ' \t\r\n':
                if chars:
                    chars += 1
                after_space = True
            elif c not in SOFT_HYPHENS:
                if lines + chars // PAGE_LINE_CHARS >= next_page:
                    pending = True
                    next_page += page_lines
                if pending and after_space and not nav:
                    pages.append(nr + len(pages) + 1)
                    text.append('<span id="%s"></span>' %
                                (PAGE_ID % pages[-1]))
                    pending = False
                chars += 1
                after_space = False
            text.append(c)
        out.append(''.join(text))
    return ''.join(out), pages


def has_page_list(opftree, rootepubdir, spine):
    tocs = opftree.xpath('//opf:item[@media-type="application/x-dtbncx+xml"]',
                         namespaces=OPFNS)
    nav_item = find_epub3_nav_item(opftree)
    if nav_item is not None:
        tocs.append(nav_item)
    for href in [unquote(t.get('href')) for t in tocs] + spine:
        try:
            with open(os.path.join(rootepubdir, href),
                      encoding='utf-8') as f:
                raw = f.read()
        except (IOError, UnicodeDecodeError):
            continue
        if PAGE_LIST_RE.search(raw) or PAGEBREAK_RE.search(raw):
            return True
    return False


def count_pages(raws, page_lines):
    """Number of the approximate pages of the texts (every file starts
    a page)."""
    return sum(1 + len(insert_page_markers(raw, 0, page_lines)[1])
               for raw in raws)


def page_lines_for(raws, target):
    """Lines of a page (a fraction) giving the book target pages, or the
    closest number of pages. None when target doesn't fit the text: it
    would need a page shorter than PAGE_LINES_MIN or longer than
    PAGE_LINES_MAX lines."""
    lo, hi = PAGE_LINES_MIN, PAGE_LINES_MAX
    lo_pages, hi_pages = count_pages(raws, lo), count_pages(raws, hi)
    if not hi_pages <= target <= lo_pages:
        return None
    if hi_pages == target:
        return hi
    if lo_pages == target:
        return lo
    # longer pages - fewer pages: lo gives more pages than target, hi fewer
    for _ in range(40):
        mid = (lo + hi) / 2
        pages = count_pages(raws, mid)
        if pages == target:
            return mid
        if pages > target:
            lo, lo_pages = mid, pages
        else:
            hi, hi_pages = mid, pages
    return lo if lo_pages - target <= target - hi_pages else hi


def add_page_list(opftree, rootepubdir, target=None):
    """Add a list of approximate pages (NCX pageList and, in EPUB 3,
    a hidden nav page-list) to a book without one. Send to Kindle keeps
    the list, so the "Pages" option works also for books for which Amazon
    doesn't generate the pages itself (e.g. books with tables).
    target - number of pages of the printed book (from its description
    in calibre): the page gets as many lines as needed for that many
    pages; None or a number not fitting the text - pages of 29 lines."""
    items = {i.get('id'): unquote(i.get('href', '')) for i in
             opftree.xpath('//opf:manifest/opf:item', namespaces=OPFNS)}
    spine = [items[i] for i in
             opftree.xpath('//opf:spine/opf:itemref/@idref', namespaces=OPFNS)
             if i in items]
    try:
        ncx_href = unquote(opftree.xpath(
            '//opf:item[@media-type="application/x-dtbncx+xml"]',
            namespaces=OPFNS)[0].get('href'))
    except IndexError:
        return
    if has_page_list(opftree, rootepubdir, spine):
        print('* The book already has a page list...')
        return
    ncx_path = os.path.join(rootepubdir, ncx_href)
    try:
        ncxtree = etree.parse(ncx_path,
                              etree.XMLParser(remove_blank_text=True))
    except (IOError, etree.XMLSyntaxError):
        return
    ncx = '{%s}' % NCXNS['ncx']
    nav_map = ncxtree.find(ncx + 'navMap')
    if nav_map is None:
        return
    raws = {}
    for href in spine:
        try:
            with open(os.path.join(rootepubdir, href), encoding='utf-8',
                      newline='') as f:
                raws[href] = f.read()
        except (IOError, UnicodeDecodeError):
            continue
    page_lines = PAGE_LINES
    if target and raws:
        found = page_lines_for(list(raws.values()), target)
        if found is None:
            print('! WARNING! The number of pages from the description of '
                  'the book (%d) does not fit its text, pages of %d lines '
                  'are used...' % (target, PAGE_LINES))
        else:
            page_lines = found
            print('* Number of pages from the description of the book: %d '
                  '(a page of %.1f lines)...' % (target, page_lines))
    pages = []      # (number, href, marker id or '')
    for href in spine:
        if href not in raws:
            continue
        # every file starts a new page
        pages.append((len(pages) + 1, href, ''))
        raw, numbers = insert_page_markers(raws[href], len(pages),
                                           page_lines)
        pages += [(n, href, PAGE_ID % n) for n in numbers]
        if numbers:
            raws[href] = raw
            with open(os.path.join(rootepubdir, href), 'w',
                      encoding='utf-8', newline='') as f:
                f.write(raw)
    if not pages:
        return

    def position(href, frag):
        if href not in raws:
            return (len(spine), 0)
        m = frag and re.search(r'(?<=\s)id\s*=\s*["\']%s["\']'
                               % re.escape(frag), raws[href])
        return (spine.index(href), m.start() if m else 0)

    def link(toc_href, href, frag):
        rel = quote(relative_href(href, posixpath.dirname(toc_href),
                                  rootepubdir))
        return rel + '#' + frag if frag else rel

    # NCX: navPoint and pageTarget share one playOrder sequence; a
    # navPoint with several <content> (Instapaper) goes where the first
    # one points, like in the readers
    contents = ncxtree.xpath('//ncx:navPoint/ncx:content[1][@src]',
                             namespaces=NCXNS)
    nav_keys = [(resolve_href(ncx_href, c.get('src'), rootepubdir),
                 c.get('src').partition('#')[2]) for c in contents]
    targets = sorted([(position(*k), 0, k) for k in nav_keys] +
                     [(position(h, f), 1, (h, f)) for n, h, f in pages])
    play_order = {}
    for _, _, key in targets:
        play_order.setdefault(key, len(play_order) + 1)
    for c, key in zip(contents, nav_keys):
        c.getparent().set('playOrder', str(play_order[key]))
    page_list = etree.Element(ncx + 'pageList')
    etree.SubElement(etree.SubElement(page_list, ncx + 'navLabel'),
                     ncx + 'text').text = 'Pages'
    for n, href, frag in pages:
        pt = etree.SubElement(page_list, ncx + 'pageTarget',
                              id='pageTarget-%d' % n, type='normal',
                              value=str(n),
                              playOrder=str(play_order[(href, frag)]))
        etree.SubElement(etree.SubElement(pt, ncx + 'navLabel'),
                         ncx + 'text').text = str(n)
        etree.SubElement(pt, ncx + 'content', src=link(ncx_href, href, frag))
    nav_map.addnext(page_list)
    head = ncxtree.find(ncx + 'head')
    if head is not None:
        for name in ('dtb:totalPageCount', 'dtb:maxPageNumber'):
            meta = head.find(ncx + 'meta[@name="%s"]' % name)
            if meta is None:
                meta = etree.SubElement(head, ncx + 'meta', name=name)
            meta.set('content', str(len(pages)))
    with open(ncx_path, 'wb') as f:
        f.write(etree.tostring(ncxtree, pretty_print=True,
                               xml_declaration=True, encoding='utf-8'))

    # EPUB 3 navigation document: a hidden nav page-list
    nav_item = find_epub3_nav_item(opftree)
    if nav_item is not None:
        nav_href = unquote(nav_item.get('href'))
        nav_path = os.path.join(rootepubdir, nav_href)
        try:
            navtree = etree.parse(nav_path,
                                  etree.XMLParser(remove_blank_text=True))
            navs = navtree.xpath('//xhtml:nav', namespaces=XHTMLNS)
        except (IOError, etree.XMLSyntaxError):
            navs = []
        if navs:
            x = '{%s}' % XHTMLNS['xhtml']
            # Kindle ignores the hidden attribute: when the navigation
            # document is also in the spine, the numbers would show
            # under the table of contents, so hide them also with CSS
            nav = etree.Element(x + 'nav', hidden='hidden',
                                style='display:none')
            nav.set('{%s}type' % EPUBNS['epub'], 'page-list')
            ol = etree.SubElement(nav, x + 'ol')
            for n, href, frag in pages:
                etree.SubElement(etree.SubElement(ol, x + 'li'), x + 'a',
                                 href=link(nav_href, href, frag)).text = str(n)
            navs[-1].addnext(nav)
            with open(nav_path, 'wb') as f:
                f.write(etree.tostring(navtree, pretty_print=True,
                                       xml_declaration=True,
                                       encoding='utf-8'))
    print('* Added a page list with %d approximate pages...' % len(pages))


def html_cover_first(opftree):
    refcvs = opftree.xpath('//opf:reference[@type="cover"]', namespaces=OPFNS)
    if len(refcvs) != 1:
        return opftree
    try:
        if not refcvs[0].get('href').endswith('html'):
            return opftree
        id = opftree.xpath('//opf:item[@href="' + refcvs[0].get('href') + '"]',
                           namespaces=OPFNS)[0].get('id')
        coverir = opftree.xpath('//opf:itemref[@idref="' + id + '"]',
                                namespaces=OPFNS)[0]
        if coverir.attrib['linear']:
            del coverir.attrib['linear']
        spine = coverir.getparent()
        spine.remove(coverir)
    except Exception:
        return opftree
    spine.insert(0, coverir)
    return opftree


def fix_structure_in_original(root, f, zbf):
    """--fix-missing-container: fix the mimetype file and a missing or
    broken META-INF/container.xml in the original file, keeping the rest
    of the archive as it is."""
    print('')
    print('* Checking for missing META-INF/container.xml and '
          'incorrect mimetype in original file: ' + f)
    original = os.path.join(root, f)
    source = original
    try:
        zipfile.ZipFile(original).close()
    except zipfile.BadZipfile as e:
        source = process_corrupted_zip(e, root, f, zbf)
        if str(source) == '1':
            return 0
    try:
        problems = repair_epub_structure(source, original)
    finally:
        if source != original and os.path.exists(source):
            os.unlink(source)
    if problems is None:
        print('! CRITICAL! Parsing container.xml failed. Not an EPUB file?')
        finish_with_problems(f)
    elif problems:
        for problem in problems:
            print('* Repaired: ' + problem)
        print('* Changes written back to original file...')
    else:
        print('* Repairing not needed...')
    return 0


def qfix(root, f, moh_dir, *args, **kwargs):
    """Process one book. An unexpected error stops only this book, not the
    whole batch: it is reported, temporary files are removed and a partly
    written _moh file is deleted. Ctrl+C also removes the temporary files.
    The _moh file is written to moh_dir.
    The options are the arguments of _qfix, given in order or by name."""
    newfile = os.path.join(moh_dir, os.path.splitext(f)[0] + '_moh.epub')
    mtime_before = (os.path.getmtime(newfile) if os.path.exists(newfile)
                    else None)
    tempdirs_before = list(open_tempdirs)
    try:
        return _qfix(root, f, moh_dir, *args, **kwargs)
    except KeyboardInterrupt:
        # Ctrl+C: remove the unpacked book (the _moh file is written
        # atomically, so no part of it is left) and stop the batch
        for d in [d for d in open_tempdirs if d not in tempdirs_before]:
            clean_temp(d)
        raise
    except Exception:
        print('')
        print('! CRITICAL! Unexpected error while processing "%s":' % f)
        print(traceback.format_exc().rstrip())
        for d in [d for d in open_tempdirs if d not in tempdirs_before]:
            clean_temp(d)
        if (os.path.exists(newfile) and
                os.path.getmtime(newfile) != mtime_before):
            os.remove(newfile)
            print('* Removed incomplete file: ' + os.path.basename(newfile))
        finish_with_problems(f)
        return 1


def _qfix(root, f, moh_dir, _forced, _resetmargins, zbf,
          skip_hyph, arg_justify, arg_left, del_colors, del_fonts,
          fix_container_only, html_margin, skip_pages, pages=None,
          hyphen_min=None):
    global qfixerr
    qfixerr = False
    if fix_container_only:
        return fix_structure_in_original(root, f, zbf)
    newfile = os.path.splitext(f)[0] + '_moh.epub'
    if not _forced:
        if os.path.isfile(os.path.join(moh_dir, newfile)):
            print('* Skipping previously generated _moh file: ' +
                  newfile)
            return 0
    try:
        _tempdir = unpack_epub(os.path.join(root, f))
    except zipfile.BadZipfile as e:
        fixed_pth = process_corrupted_zip(e, root, f, zbf)
        if str(fixed_pth) == '1':
            return 0
        else:
            _tempdir = unpack_epub(fixed_pth)
            os.unlink(fixed_pth)
    print('')
    print('START qfix for: ' + f)
    if skip_hyph:
        print('* Hyphenating is turned OFF...')
    is_failed = process_epub(
        _tempdir, _resetmargins, skip_hyph, arg_justify, arg_left,
        del_colors, del_fonts, html_margin, skip_pages, pages, hyphen_min)
    if not is_failed:
        os.makedirs(moh_dir, exist_ok=True)
        pack_epub(os.path.join(moh_dir, newfile), _tempdir)
    else:
        qfixerr = True
    if qfixerr:
        finish_with_problems(f)
    else:
        print('FINISH qfix for: ' + f)
    clean_temp(_tempdir)
    if not is_failed:
        beautify_book(moh_dir, f)
