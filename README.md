mod-logstore-sqlite
===================

Shinken module for exporting logs to a sqlite db from the Livestatus module

Requirements: Shinken >= 3.0 (Python 3.12+) and the mod-livestatus module
(import-time dependency, resolved through ``modulesctx.get_module('livestatus')``).

Tests
=====

The test suite targets Python 3 and uses only the stdlib ``unittest``
module. It runs from a source checkout layout where this repository sits
in the ``modules/`` directory of a shinken core checkout, next to
``mod-livestatus``::

    cd modules/mod-logstore-sqlite
    python3 -m unittest test.test_logstore_sqlite -v

The shinken core runtime dependencies (bottle, cheroot, requests, regex,
jaraco-text) must be installed in the Python environment used to run the
tests; shinken itself is imported from the core source tree. The GitHub
Actions workflow (``.github/workflows/ci.yml``) reproduces this setup on
Python 3.12, 3.13 and 3.14.
