"""The on-disk mailbox: unit tree, identity, timestamps, provenance, HTML text.

``ArchiveStorage`` is the handle. This package must not import ``convert`` at
module level (the suffix set is loaded lazily from the convert registry).
"""
