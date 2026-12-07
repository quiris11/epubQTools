# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#

"""Checking one book with EpubCheck (option -p)."""

import os
import subprocess

# with -j: several Javas at once start faster and use less processor time
# and memory (the same messages of EpubCheck)
JAVA_OPTIONS_AT_ONCE = ['-XX:TieredStopAtLevel=1', '-XX:+UseSerialGC']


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
        print(f + ': PROBLEMS FOUND...')
        print('Details:')
        print(jperr)
    else:
        print(f + ': OK!')
        print('')
