#!/usr/bin/env python
# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#

"""Languages of the texts of a page (an XHTML file) of a book.

A book may have pages in other languages than its own (e.g. articles saved
from the web, some Polish and some English), and foreign quotes inside its
pages. They are found by xml:lang and lang, which are not always right:
some Polish books are marked as English."""

import re
from collections import Counter

from .hyphenation import (POLISH, POLISH_LETTERS, POLISH_MIN_LETTERS,
                          is_no_language, is_polish, looks_polish,
                          primary_language)

XHTMLNS = {'xhtml': 'http://www.w3.org/1999/xhtml'}
XML_LANG = '{http://www.w3.org/XML/1998/namespace}lang'
LANG_ATTRS = (XML_LANG, 'lang')
# words without digits: a page with nothing but a code of the shop
# ("NzkxNjY1ODQ1ODUzODY") has no language
_WORD_RE = re.compile(r'[^\W_]+')
# the share of Polish letters that makes a page Polish when its language is
# known to be marked wrongly in the book: less than in looks_polish, because
# e.g. a copyright page is full of foreign names (1.4% in a book by
# Kerouac); an English article has about 0%
_DOUBTED_SHARE = 0.005


def language_mark(el):
    """The language an element is marked with (xml:lang goes before lang),
    or None."""
    return el.get(XML_LANG, el.get('lang'))


def remove_language_mark(el):
    for attr in LANG_ATTRS:
        if attr in el.attrib:
            del el.attrib[attr]


def text_owner(text):
    """The element a text node (a smart string of lxml) is in: a tail is in
    the parent of its element."""
    owner = text.getparent()
    return owner.getparent() if text.is_tail else owner


def _letters(text):
    return sum(len(w) for w in _WORD_RE.findall(text.replace('\u00ad', ''))
               if w.isalpha())


def _is_doubted_page_polish(texts):
    """Whether a page marked with a language that is wrong on other pages
    of the book is Polish; a short one is, as it cannot be recognized."""
    letters = [c for t in texts for c in t if c.isalpha()]
    polish = sum(c in POLISH_LETTERS for c in letters)
    return (len(letters) < POLISH_MIN_LETTERS
            or polish >= _DOUBTED_SHARE * len(letters))


class PageLanguages:
    """book: the language code of the book; base: of the text not marked
    inside <body>; page: of most of the text; marks: {element inside
    <body>: code}; wrong: the elements whose mark was not believed;
    is_wrongly_marked: whether the page is a Polish one marked with the
    language marked_as.

    wrong_langs: languages the Polish pages of this book are wrongly marked
    with (see wrongly_marked_languages); a page marked with one of them is
    believed only when it is long and has almost no Polish letters."""

    def __init__(self, page, book_lang, wrong_langs=frozenset()):
        self.book = book_lang.strip()
        self.html = page.xpath('//xhtml:html', namespaces=XHTMLNS)[0]
        self.bodies = page.xpath('//xhtml:body', namespaces=XHTMLNS)
        self.wrong = set()
        self.is_wrongly_marked = False
        tops = [el for el in self.bodies[:1] + [self.html]
                if language_mark(el) is not None]
        self.base = self.book
        if tops and not is_no_language(language_mark(tops[0])):
            self.base = language_mark(tops[0]).strip()
        self.marks = {}
        for body in self.bodies:
            for el in body.iterdescendants('*'):
                code = language_mark(el)
                if code is not None:
                    self.marks[el] = code.strip()
        self._find_page_language(page, wrong_langs)

    def of(self, el):
        """The language code of the text of an element."""
        while el is not None:
            if el in self.marks:
                return self.marks[el]
            el = el.getparent()
        return self.base

    def _find_page_language(self, page, wrong_langs):
        book = primary_language(self.book)
        self.marked_as = self.page = self.book
        if book == POLISH and not self.marks and is_polish(self.base):
            return
        texts = {}
        letters = Counter()
        by_mark = {}
        for t in page.xpath('//xhtml:body//text()', namespaces=XHTMLNS):
            el = text_owner(t)
            while el is not None and el not in self.marks:
                el = el.getparent()
            code = self.base if el is None else self.marks[el]
            texts.setdefault(primary_language(code), []).append(t)
            letters[primary_language(code)] += _letters(t)
            if el is not None:
                by_mark.setdefault(el, []).append(t)
        main = max(letters, key=lambda x: (letters[x], x == book),
                   default=book)
        if not letters[main]:
            main = book
        base = primary_language(self.base)
        codes = [c for c in [self.base] + list(self.marks.values())
                 if primary_language(c) == main]
        self.marked_as = real = codes[0] if codes else self.book
        if main != POLISH and looks_polish(texts.get(main, ())):
            real = POLISH
            self.is_wrongly_marked = True
        elif is_no_language(main):
            real = self.book
        elif (book == POLISH and main in wrong_langs
              and _is_doubted_page_polish(texts[main])):
            real = POLISH
        self.page = real
        if primary_language(real) != main:
            if base == main:
                # a quote inside with the same mark keeps its language
                self._correct_base(real)
            else:
                for el, code in self.marks.items():
                    if primary_language(code) == main:
                        self.marks[el] = real
                        self.wrong.add(el)
        if base not in (main, book) and primary_language(real) == book:
            # <html lang="en"> and the text inside marked as Polish
            self._correct_base(self.book)
        # a long Polish text marked as a foreign quote
        for el, el_texts in by_mark.items():
            if not is_polish(self.marks[el]) and looks_polish(el_texts):
                self.marks[el] = POLISH
                self.wrong.add(el)

    def _correct_base(self, code):
        self.base = code
        self.wrong.update([self.html] + self.bodies)


def wrongly_marked_languages(pages, book_lang):
    """The languages (two-letter codes) that some Polish pages of a Polish
    book are marked with. pages: parsed XHTML files."""
    found = set()
    if is_polish(book_lang):
        for page in pages:
            if not page.xpath('//xhtml:html', namespaces=XHTMLNS):
                continue
            langs = PageLanguages(page, book_lang)
            if langs.is_wrongly_marked:
                found.add(primary_language(langs.marked_as))
    return frozenset(found)
