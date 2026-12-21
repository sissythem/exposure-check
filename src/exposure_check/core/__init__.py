"""Decisions over plain data, with no I/O.

An import-linter contract in `pyproject.toml` stops this package importing
the adapters, the command line, or a library that reads files or the network,
and ruff bans `importlib.import_module`. The builtins `open()` and
`__import__` need no import, so review holds those.
"""
