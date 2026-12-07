# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#

"""Work on several books at once (option -j). Every book is processed in
a separate process; its messages are collected there and handed back, so the
main process prints them book after book, in the usual order (the screen and
the log file look as without -j)."""

import io
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor
from contextlib import redirect_stderr, redirect_stdout


def number_of_processors():
    count = getattr(os, 'process_cpu_count', os.cpu_count)()
    return count or 1


def captured(task):
    """Call func(*func_args) of task and return (its stdout, its stderr,
    whether it added a book to the books finished with problems)."""
    func, func_args = task
    from .epubqfix import problem_files
    before = len(problem_files)
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        func(*func_args)
    return out.getvalue(), err.getvalue(), len(problem_files) > before


def run(func, arg_lists, jobs):
    """Call func(*func_args) for every func_args of arg_lists, jobs at
    once, and yield the results of captured() in the order of arg_lists.
    func must be a function of a module (the process imports it by name).
    The processes are started fresh ('spawn', also on Linux), so they don't
    inherit the state of the main process (its replaced sys.stdout, the
    lists of qfix)."""
    executor = ProcessPoolExecutor(
        jobs, mp_context=multiprocessing.get_context('spawn'))
    try:
        yield from executor.map(captured, [(func, a) for a in arg_lists])
    finally:
        # after Ctrl+C or an error don't wait for the books not started
        executor.shutdown(cancel_futures=True)
