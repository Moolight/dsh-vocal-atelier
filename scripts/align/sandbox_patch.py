"""Make tempfile usable inside the DSH Windows sandbox.

CPython's os.mkdir(path, mode) only takes the "inherit the parent security
descriptor" fast path when mode == 0o777. tempfile.mkdtemp passes 0o700, so the
directory it creates does not inherit the workspace grant and every write inside
it fails with PermissionError. Import this module first in any script that lets
a library create temp directories.
"""
import os
import random
import string
import tempfile


def _mkdtemp(suffix=None, prefix=None, dir=None):
    suffix = suffix or ""
    prefix = prefix or "tmp"
    directory = dir or tempfile.gettempdir()
    for _ in range(100000):
        name = os.path.join(
            directory,
            "%s%s%s" % (prefix, "".join(random.choices(string.ascii_lowercase + string.digits, k=8)), suffix),
        )
        try:
            os.makedirs(name)
        except FileExistsError:
            continue
        return name
    raise FileExistsError("could not create a unique temporary directory")


def _mkstemp(suffix=None, prefix=None, dir=None, text=False):
    suffix = suffix or ""
    prefix = prefix or "tmp"
    directory = dir or tempfile.gettempdir()
    flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | (getattr(os, "O_BINARY", 0) if not text else 0)
    for _ in range(100000):
        name = os.path.join(
            directory,
            "%s%s%s" % (prefix, "".join(random.choices(string.ascii_lowercase + string.digits, k=8)), suffix),
        )
        try:
            fd = os.open(name, flags, 0o666)
        except FileExistsError:
            continue
        return fd, name
    raise FileExistsError("could not create a unique temporary file")


tempfile.mkdtemp = _mkdtemp
tempfile.TemporaryDirectory._mkdtemp = staticmethod(_mkdtemp)
tempfile.mkstemp = _mkstemp
tempfile.NamedTemporaryFile._mkstemp = staticmethod(_mkstemp)
