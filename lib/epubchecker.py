# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#

"""Checking one book with EpubCheck (option -p)."""

import os
import re
import subprocess

from .resource_data import read_resource

# with -j: several Javas at once start faster and use less processor time
# and memory (the same messages of EpubCheck)
JAVA_OPTIONS_AT_ONCE = ['-XX:TieredStopAtLevel=1', '-XX:+UseSerialGC']

# a message line of EpubCheck (not a summary line like "Check finished...")
MESSAGE_LINE = re.compile(r'(?:FATAL|ERROR|WARNING|USAGE)\(')
MESSAGE_CODE = re.compile(r'[A-Z]+\(([A-Z]+-\d+)\): ')
# end of ' (8, all known and harmless)' after PROBLEMS FOUND
ALL_KNOWN = 'all known and harmless)'
# file with the messages already analysed (its first lines describe it)
KNOWN_MESSAGES_FILE = 'epubcheck_known.txt'


def parse_known_messages(text):
    """[(code, part of the text, explanation)] of the file of known
    messages: a line "RSC-005 attribute ... not allowed here", then the
    explanation on indented lines; "#" lines and empty lines skipped."""
    entries = []
    for nr, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith('#'):
            continue
        if line[0].isspace():
            if not entries:
                raise ValueError('%s, line %d: an explanation without a '
                                 'message' % (KNOWN_MESSAGES_FILE, nr))
            code, part, explanation = entries[-1]
            entries[-1] = (code, part,
                           (explanation + ' ' + line.strip()).strip())
            continue
        code, _, part = line.strip().partition(' ')
        if not re.match(r'[A-Z]+-\d+$', code) or not part.strip():
            raise ValueError('%s, line %d: not "CODE part of the message"'
                             % (KNOWN_MESSAGES_FILE, nr))
        entries.append((code, part.strip(), ''))
    for code, part, explanation in entries:
        if not explanation:
            raise ValueError('%s: no explanation of "%s %s"'
                             % (KNOWN_MESSAGES_FILE, code, part))
    return entries


_known_messages = None


def known_messages():
    """The entries of the file of known messages (read once)."""
    global _known_messages
    if _known_messages is None:
        _known_messages = parse_known_messages(
            read_resource(KNOWN_MESSAGES_FILE).decode('utf-8'))
    return _known_messages


def known_explanation(line):
    """The explanation of a message of EpubCheck already analysed, or
    None."""
    m = MESSAGE_CODE.match(line)
    if not m:
        return None
    for code, part, explanation in known_messages():
        if m.group(1) == code and part in line:
            return explanation
    return None


def is_known_line(line):
    """True for a line of -p about problems already analysed only: a known
    message, or the line of a book whose messages are all known (yellow,
    not red, in a terminal)."""
    s = line.strip()
    return (s.endswith(ALL_KNOWN + '...') or
            known_explanation(s) is not None)


def problems_summary(messages):
    """' (8, all known and harmless)' or ' (9, 1 not known - check it)'
    for the messages of EpubCheck (text), '' if none of them is known."""
    lines = [line for line in messages.splitlines()
             if MESSAGE_LINE.match(line)]
    known = sum(1 for line in lines if known_explanation(line))
    if not known:
        return ''
    if known == len(lines):
        return ' (%d, %s' % (known, ALL_KNOWN)
    return ' (%d, %d not known - check it)' % (
        len(lines), len(lines) - known)


def with_known_explanations(messages):
    """The messages of EpubCheck (text) with "  = known: ..." under the
    ones already analysed."""
    out = []
    for line in messages.splitlines():
        out.append(line)
        explanation = known_explanation(line)
        if explanation:
            out.append('  = known: ' + explanation)
    return '\n'.join(out) + ('\n' if messages.endswith('\n') else '')


def epubchecker(echp_temp, root, f, epubcheckstr, epubcheckjar,
                java_options=()):
    epubchecker_path = os.path.join(
        echp_temp,
        epubcheckstr, epubcheckjar
    )
    jp = subprocess.Popen(['java'] + list(java_options) + [
        '-Djava.awt.headless=true', '-jar',
        '%s' % epubchecker_path,
        '%s' % os.path.join(root, f)
    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True)
    jpout, jperr = jp.communicate()
    # INFO messages (e.g. RSC-004 for obfuscated fonts) are not
    # problems
    if any(line.strip() and not line.startswith('INFO(')
           for line in jperr.splitlines()):
        print(f + ': PROBLEMS FOUND%s...' % problems_summary(jperr))
        print('Details:')
        print(with_known_explanations(jperr))
    else:
        print(f + ': OK!')
        print('')
