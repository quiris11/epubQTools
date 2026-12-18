#!/usr/bin/env python
# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#
"""
Centered text of an XHTML file: the text a reader shows centered, found
from the style sheets of the file as a browser does it (the cascade of the
rules with any selectors: importance, specificity and order, the style
attribute, inheritance, the old <center> element and align attribute).

What counts is the block the text is in (a paragraph, a heading, a cell),
not an inline element: <span style="text-align: center"> in an ordinary
paragraph is not centered by a reader.

When in doubt the text is not centered (it is hyphenated as before): a rule
that applies only in some readers (@media other than screen/all, @supports)
or a selector that can't be read must not change the result.

Selectors are read with cssselect, style sheets with tinycss2.
"""

import os
import posixpath
import re
import sys
from urllib.parse import unquote

from lxml import etree

try:
    import tinycss2
    from tinycss2.ast import AtRule, Declaration, QualifiedRule
    import cssselect
    from cssselect import HTMLTranslator
except ImportError as e:
    sys.exit('! CRITICAL! ' + str(e) + ' (install with: '
             'python -m pip install tinycss2 cssselect)')

XHTML_NS = 'http://www.w3.org/1999/xhtml'

# the properties that decide whether a text is centered
PROPERTIES = {'text-align', 'display', 'all'}

TEXT_ALIGN_VALUES = {
    'start', 'end', 'left', 'right', 'center', 'justify', 'justify-all',
    'match-parent', '-webkit-left', '-webkit-right', '-webkit-center',
    '-moz-left', '-moz-right', '-moz-center', '-webkit-match-parent'
}
CENTER_VALUES = {'center', '-webkit-center', '-moz-center'}
GLOBAL_VALUES = {'inherit', 'initial', 'unset', 'revert', 'revert-layer'}
DISPLAY_KEYWORDS = {
    'inline', 'block', 'inline-block', 'list-item', 'flow-root', 'run-in',
    'table', 'inline-table', 'table-row-group', 'table-header-group',
    'table-footer-group', 'table-row', 'table-cell', 'table-column-group',
    'table-column', 'table-caption', 'flex', 'inline-flex', 'grid',
    'inline-grid', 'contents', 'none', 'ruby', 'ruby-base', 'ruby-text',
    'ruby-base-container', 'ruby-text-container', 'flow', '-webkit-box',
    '-webkit-inline-box', 'inline-list-item'
}
# display values of the elements whose text is in the block of an ancestor
INLINE_DISPLAYS = {'inline', 'contents', 'ruby', 'ruby-base', 'ruby-text',
                   'ruby-base-container', 'ruby-text-container', 'run-in'}

# elements shown as blocks by default (the style sheet of the browser)
BLOCK_ELEMENTS = {
    'html', 'body', 'address', 'article', 'aside', 'blockquote', 'center',
    'dd', 'details', 'dialog', 'dir', 'div', 'dl', 'dt', 'fieldset',
    'figcaption', 'figure', 'footer', 'form', 'h1', 'h2', 'h3', 'h4', 'h5',
    'h6', 'header', 'hgroup', 'hr', 'legend', 'li', 'listing', 'main',
    'menu', 'nav', 'ol', 'p', 'plaintext', 'pre', 'section', 'summary',
    'ul', 'xmp', 'table', 'caption', 'thead', 'tbody', 'tfoot', 'tr', 'td',
    'th', 'colgroup', 'col', 'head', 'title', 'style', 'script', 'link',
    'meta'
}
# centered by default (the style sheet of the browser)
CENTERED_ELEMENTS = {'center', 'th', 'caption'}
# the align attribute sets text-align on these elements only (on table and
# img it places the element itself)
ALIGN_ELEMENTS = {'div', 'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'caption',
                  'thead', 'tbody', 'tfoot', 'tr', 'td', 'th', 'legend'}
ALIGN_VALUES = {'center': 'center', 'middle': 'center', 'left': 'left',
                'right': 'right', 'justify': 'justify'}

# media types of the rules not used by readers
DROPPED_MEDIA = {'print', 'speech', 'aural', 'braille', 'embossed', 'tty',
                 'tv', 'projection', 'amzn-mobi'}
APPLIED_MEDIA = {'all', 'screen', 'only all', 'only screen'}

# levels of the cascade
UA, HINT, AUTHOR, INLINE = range(4)

# an unknown value (revert, var()): the text is not centered
UNKNOWN = '?'


def media_kind(query):
    """'applied', 'dropped' or 'conditional' for the text of a media query
    list (of @media, @import or the media attribute)."""
    queries = [re.sub(r'\s+', ' ', q.strip().lower())
               for q in query.split(',')]
    queries = [q for q in queries if q]
    if not queries or any(q in APPLIED_MEDIA for q in queries):
        return 'applied'
    if all(q in DROPPED_MEDIA for q in queries):
        return 'dropped'
    return 'conditional'


class _Translator(HTMLTranslator):
    """A type selector matches the element in any namespace (XHTML), as a
    browser does it for a style sheet without @namespace."""

    def xpath_element(self, selector):
        xpath = super().xpath_element(selector)
        if selector.element and not selector.namespace and \
                xpath.element != '*':
            name = xpath.element
            xpath.element = '*'
            xpath.add_condition('local-name() = %s' %
                                self.xpath_literal(name))
        return xpath


_TRANSLATOR = _Translator(xhtml=True)
UNKNOWN_SPECIFICITY = (999, 999, 999)
# pseudo-classes cssselect can't translate (:hover, :visited, ...)
_PSEUDO_CLASS = re.compile(r'(?<!:):(?!:)[\w-]+(\([^()]*\))?')


def _compile(path):
    try:
        return etree.XPath(path)
    except etree.XPathError:
        return None


class _Rule(object):
    __slots__ = ('xpath', 'specificity', 'declarations', 'conditional')

    def __init__(self, xpath, specificity, declarations, conditional):
        self.xpath = xpath
        self.specificity = specificity
        self.declarations = declarations
        self.conditional = conditional


def _declarations(tokens):
    """(property, value, important) of the declarations of PROPERTIES."""
    found = []
    for d in tinycss2.parse_blocks_contents(tokens, skip_whitespace=True,
                                            skip_comments=True):
        if isinstance(d, Declaration) and d.lower_name in PROPERTIES:
            value = tinycss2.serialize(d.value).strip().lower()
            found.append((d.lower_name, value, d.important))
    return found


def _selector_rules(selector_text, declarations, conditional):
    """_Rules for each selector of a selector list. A pseudo-class
    cssselect can't translate (:hover): the selector without it applies
    only in some cases (conditional). A selector list cssselect can't read:
    without its pseudo-classes (or for every element, if it still can't be
    read) it applies only in some cases and wins over the other rules, so
    its value can only stop a text from being centered."""
    try:
        selectors = cssselect.parse(selector_text)
    except cssselect.SelectorError:
        selectors = None
    rules = []
    if selectors is None:
        # its specificity is unknown: the highest, so it wins over the
        # rules it may win over in a reader
        stripped = _PSEUDO_CLASS.sub('', selector_text)
        try:
            selectors = cssselect.parse(stripped)
        except cssselect.SelectorError:
            selectors = []
        paths = []
        for selector in selectors:
            try:
                paths.append(_TRANSLATOR.selector_to_xpath(selector))
            except cssselect.SelectorError:
                paths = None
                break
        if not paths:
            paths = ['descendant-or-self::*']
        return [r for r in (_Rule(_compile(path), UNKNOWN_SPECIFICITY,
                                  declarations, True) for path in paths)
                if r.xpath is not None]
    for selector in selectors:
        if selector.pseudo_element is not None:
            # ::before, ::first-letter - not the alignment of a block
            continue
        try:
            path = _TRANSLATOR.selector_to_xpath(selector)
        except cssselect.SelectorError:
            try:
                stripped = cssselect.parse(_PSEUDO_CLASS.sub(
                    '', selector.canonical()))
                path = _TRANSLATOR.selector_to_xpath(stripped[0])
            except (cssselect.SelectorError, IndexError):
                path = 'descendant-or-self::*'
            rules.append(_Rule(_compile(path), selector.specificity(),
                               declarations, True))
            continue
        rules.append(_Rule(_compile(path), selector.specificity(),
                           declarations, conditional))
    return [r for r in rules if r.xpath is not None]


class StyleSheets(object):
    """The rules of the style sheets of a book, read once for all its
    files."""

    def __init__(self):
        self._files = {}

    def rules_of_file(self, path, conditional=False, seen=()):
        """_Rules of a CSS file, or None if it can't be read as UTF-8 (the
        rules a reader takes from it are unknown). A missing file has no
        rules (a reader has none either)."""
        key = (os.path.normcase(os.path.abspath(path)), conditional)
        if key in self._files:
            return self._files[key]
        try:
            with open(path, 'rb') as f:
                data = f.read()
        except OSError:
            self._files[key] = []
            return []
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            self._files[key] = None
            return None
        rules = self.rules_of_text(text, os.path.dirname(path),
                                   conditional, seen + (key[0],))
        self._files[key] = rules
        return rules

    def rules_of_text(self, text, base_dir, conditional=False, seen=()):
        """_Rules of the text of a style sheet (imports from base_dir), or
        None if an imported file can't be read."""
        rules = []

        def walk(nodes, conditional):
            for node in nodes:
                if isinstance(node, QualifiedRule):
                    declarations = _declarations(node.content)
                    if declarations:
                        rules.extend(_selector_rules(
                            tinycss2.serialize(node.prelude).strip(),
                            declarations, conditional))
                elif isinstance(node, AtRule):
                    if not walk_at_rule(node, conditional):
                        return False
            return True

        def walk_at_rule(node, conditional):
            name = node.lower_at_keyword
            prelude = tinycss2.serialize(node.prelude).strip()
            if name == 'import':
                if rules:
                    # @import after other rules is dropped
                    return True
                url, query = _import_url(node.prelude)
                if url is None or ':' in url:
                    return True
                kind = media_kind(query)
                if kind == 'dropped':
                    return True
                path = os.path.join(base_dir, *unquote(url).split('/'))
                if os.path.normcase(os.path.abspath(path)) in seen:
                    return True
                imported = self.rules_of_file(
                    path, conditional or kind == 'conditional', seen)
                if imported is None:
                    return False
                rules.extend(imported)
                return True
            if node.content is None:
                return True
            if name == 'media':
                kind = media_kind(prelude)
                if kind == 'dropped':
                    return True
                return walk(tinycss2.parse_rule_list(
                    node.content, skip_whitespace=True, skip_comments=True),
                    conditional or kind == 'conditional')
            if name in ('supports', 'layer', 'container', 'document',
                        '-moz-document'):
                return walk(tinycss2.parse_rule_list(
                    node.content, skip_whitespace=True, skip_comments=True),
                    True)
            return True

        nodes = tinycss2.parse_stylesheet(text, skip_whitespace=True,
                                          skip_comments=True)
        if not walk(nodes, conditional):
            return None
        return rules


def _import_url(prelude):
    """(url, media query text) of the prelude of @import."""
    tokens = [t for t in prelude if t.type not in ('whitespace', 'comment')]
    if not tokens:
        return None, ''
    first = tokens[0]
    if first.type in ('string', 'url'):
        url = first.value
    elif first.type == 'function' and first.lower_name == 'url' and \
            first.arguments and first.arguments[0].type == 'string':
        url = first.arguments[0].value
    else:
        return None, ''
    rest = prelude[prelude.index(first) + 1:]
    return url, tinycss2.serialize(rest).strip()


def _local_name(el):
    return etree.QName(el).localname if isinstance(el.tag, str) else None


def document_rules(root, xhtml_path, sheets):
    """The rules for an XHTML file from its <link> and <style> elements, in
    the order of the document; None if some style sheet can't be read."""
    rules = []
    base_dir = os.path.dirname(xhtml_path)
    for el in root.iter():
        name = _local_name(el)
        if name == 'link':
            rel = (el.get('rel') or '').lower().split()
            href = (el.get('href') or '').split('#')[0].strip()
            if 'stylesheet' not in rel or 'alternate' in rel or not href \
                    or ':' in href:
                continue
            kind = media_kind(el.get('media') or '')
            if kind == 'dropped':
                continue
            path = os.path.join(base_dir, *posixpath.normpath(
                unquote(href)).split('/'))
            found = sheets.rules_of_file(path, kind == 'conditional')
        elif name == 'style':
            if (el.get('type') or 'text/css').strip().lower() != 'text/css':
                continue
            kind = media_kind(el.get('media') or '')
            if kind == 'dropped':
                continue
            found = sheets.rules_of_text(''.join(el.itertext()), base_dir,
                                         kind == 'conditional')
        else:
            continue
        if found is None:
            return None
        rules.extend(found)
    return rules


def _inline_declarations(style):
    try:
        return _declarations(style)
    except Exception:
        return []


def _computed(root, matched):
    """{element: text-align of the block its text is in} (None for the
    root's parent) from the matched declarations: {element: [(rank,
    property, value)]}."""
    align_of = {}           # computed text-align of each element
    block_align = {}        # text-align of the block of the text
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        parent = el.getparent()
        parent_align = align_of.get(parent, 'start')
        name = _local_name(el)
        winners = {}
        for rank, prop, value in matched.get(el, ()):
            props = ('text-align', 'display') if prop == 'all' else (prop,)
            for p in props:
                if p not in winners or rank >= winners[p][0]:
                    winners[p] = (rank, value)
        align = winners.get('text-align', (None, 'inherit'))[1]
        if align in ('inherit', 'unset'):
            align = parent_align
        elif align == 'initial':
            align = 'start'
        elif align in ('revert', 'revert-layer') or align == UNKNOWN:
            align = UNKNOWN
        display = winners.get('display', (None, None))[1]
        if display in (None, 'revert', 'revert-layer', 'unset', 'inherit'):
            display = ('block' if name in BLOCK_ELEMENTS and
                       etree.QName(el).namespace in (XHTML_NS, None)
                       else 'inline')
        elif display == 'initial':
            display = 'inline'
        align_of[el] = align
        if display in INLINE_DISPLAYS and parent in block_align:
            block_align[el] = block_align[parent]
        else:
            block_align[el] = align
    return block_align


def _valid(prop, value):
    """The value as used by the cascade, or None if a reader drops the
    declaration (an invalid value)."""
    if value in GLOBAL_VALUES:
        return value
    if 'var(' in value:
        return UNKNOWN
    if prop == 'text-align':
        if value not in TEXT_ALIGN_VALUES:
            return None
        return 'center' if value in CENTER_VALUES else value
    if prop == 'display':
        words = value.split()
        if not words or words[0] not in DISPLAY_KEYWORDS:
            return None
        if words[0] == 'flow' and len(words) == 1:
            return 'block'
        return words[0]
    return None             # all: only the global values


def centered_elements(root, xhtml_path, sheets):
    """The elements of an XHTML tree whose own text (not the tail) a reader
    shows centered. Empty when a style sheet can't be read."""
    rules = document_rules(root, xhtml_path, sheets)
    if rules is None:
        return set()
    # (rank, property, value) for each scenario: without the conditional
    # rules and with all of them; centered only if centered in both
    matched = ({}, {})
    for order, rule in enumerate(rules):
        try:
            elements = rule.xpath(root)
        except etree.XPathError:
            continue
        for el in elements:
            if not isinstance(el, etree._Element):
                continue
            for prop, value, important in rule.declarations:
                value = _valid(prop, value)
                if value is None:
                    continue
                item = ((important, AUTHOR, rule.specificity, order),
                        prop, value)
                if not rule.conditional:
                    matched[0].setdefault(el, []).append(item)
                matched[1].setdefault(el, []).append(item)
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        items = []
        name = _local_name(el)
        if name in CENTERED_ELEMENTS:
            items.append(((False, UA, (0, 0, 0), 0), 'text-align', 'center'))
        if name in ALIGN_ELEMENTS:
            align = ALIGN_VALUES.get((el.get('align') or '').strip().lower())
            if align:
                items.append(((False, HINT, (0, 0, 0), 0), 'text-align',
                              align))
        style = el.get('style')
        if style:
            for prop, value, important in _inline_declarations(style):
                value = _valid(prop, value)
                if value is not None:
                    items.append(((important, INLINE, (0, 0, 0), 0), prop,
                                  value))
        for scenario in matched:
            scenario.setdefault(el, []).extend(items)
    without, with_all = (_computed(root, m) for m in matched)
    return {el for el, align in without.items()
            if align == 'center' and with_all.get(el) == 'center'}


def is_centered_text(text, centered):
    """Whether a text node (a smart string of lxml) is in centered text."""
    owner = text.getparent()
    if owner is None:
        return False
    if text.is_tail:
        owner = owner.getparent()
    return owner is not None and owner in centered
