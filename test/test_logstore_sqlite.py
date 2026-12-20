#!/usr/bin/env python3
# -*- coding: utf-8 -*-

# Copyright (C) 2009-2026:
#    Gabes Jean, naparuba@gmail.com
#    Gerhard Lausser, Gerhard.Lausser@consol.de
#    Gregory Starck, g.starck@gmail.com
#    Hartmut Goebel, h.goebel@goebel-consult.de
#
# This file is part of Shinken.
#
# Shinken is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# Shinken is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with Shinken.  If not, see <http://www.gnu.org/licenses/>.

"""Python 3 test suite for the logstore-sqlite module.

Run it from the module repository root, in a source checkout layout
where this repository sits in the ``modules/`` directory of a shinken
core checkout (the layout the shinken daemons use)::

    cd modules/mod-logstore-sqlite
    python3 -m unittest test.test_logstore_sqlite -v

Requirements:
- the shinken core source tree, importable (this file puts the core
  root and the ``modules/`` directory on ``sys.path``);
- the core runtime dependencies (bottle, cheroot, requests, regex,
  jaraco-text) — ``shinken.basemodule`` imports ``shinken.http_daemon``
  which requires bottle;
- the mod-livestatus module checked out as ``modules/mod-livestatus``:
  the logstore module resolves it at import time through
  ``modulesctx.get_module('livestatus')`` and reuses its
  ``LiveStatusStack``/``Logline`` classes.

About the ``livestatus`` alias below: in an *installed* layout the
modules directory holds an entry named ``livestatus`` (the module
package itself), so ``modulesctx.get_module('livestatus')`` imports it
directly. In a *source* checkout the package is only importable as
``mod-livestatus.module`` (repository directory name), so this file
registers that alias in ``sys.modules`` before importing the logstore
module. No module code is modified for the tests.
"""

import importlib
import os
import shutil
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

_HERE = os.path.dirname(os.path.abspath(__file__))
_MODULE_ROOT = os.path.dirname(_HERE)                  # modules/mod-logstore-sqlite
_MODULES_DIR = os.path.dirname(_MODULE_ROOT)           # modules/
_MAIN_ROOT = os.path.dirname(_MODULES_DIR)             # shinken core root
for _p in (_MAIN_ROOT, _MODULES_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from shinken.modulesctx import modulesctx

modulesctx.set_modulesdir(_MODULES_DIR)

if 'livestatus' not in sys.modules:
    sys.modules['livestatus'] = importlib.import_module('mod-livestatus.module')

logstore_sqlite = importlib.import_module('mod-logstore-sqlite.module.module')
LiveStatusLogStoreSqlite = logstore_sqlite.LiveStatusLogStoreSqlite
LiveStatusSqlStack = logstore_sqlite.LiveStatusSqlStack
DEFAULT_LOGS_AGE = logstore_sqlite.DEFAULT_LOGS_AGE

# A log line as written by the shinken broker in nagios.log format.
# Logline (from mod-livestatus) parses it into a SERVICE ALERT entry.
LOG_LINE = '[%d] SERVICE ALERT: test_host_0;test_ok_0;CRITICAL;HARD;1;i am CRITICAL'


def make_modconf(**overrides):
    """Minimal module configuration object (getattr-based, like the
    shinken.objects.module.Module objects the broker passes)."""
    conf = {
        'module_name': 'LogStore',
        'module_type': 'logstore_sqlite',
        'properties': {
            'daemons': ['livestatus'],
            'type': 'logstore_sqlite',
            'external': False,
            'phases': ['running'],
        },
        'modules': [],
        'get_name': lambda: 'LogStore',
    }
    conf.update(overrides)
    return SimpleNamespace(**conf)


def make_instance(**overrides):
    """Instanciate LiveStatusLogStoreSqlite without the 1s startup sleep
    and with the database files inside a temporary directory."""
    tmpdir = tempfile.mkdtemp(prefix='logstore-sqlite-test-')
    overrides.setdefault('database_file', os.path.join(tmpdir, 'livelogs.db'))
    with patch('time.sleep'):
        instance = LiveStatusLogStoreSqlite(make_modconf(**overrides))
    return instance, tmpdir


class ModuleLoadingTest(unittest.TestCase):
    """The module must expose what ModulesManager expects and get_instance
    must build a LiveStatusLogStoreSqlite."""

    def test_properties(self):
        self.assertEqual('logstore_sqlite', logstore_sqlite.properties['type'])
        self.assertEqual(['livestatus'], logstore_sqlite.properties['daemons'])
        self.assertFalse(logstore_sqlite.properties['external'])
        self.assertEqual(['running'], logstore_sqlite.properties['phases'])

    def test_get_instance(self):
        instance, tmpdir = make_instance()
        try:
            self.assertIsInstance(instance, LiveStatusLogStoreSqlite)
            self.assertEqual('LogStore', instance.name)
            self.assertFalse(instance.is_external)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_get_instance_from_plugin_manager_entry_point(self):
        tmpdir = tempfile.mkdtemp(prefix='logstore-sqlite-test-')
        try:
            plugin = make_modconf(database_file=os.path.join(tmpdir, 'livelogs.db'))
            with patch('time.sleep'):
                instance = logstore_sqlite.get_instance(plugin)
            self.assertIsInstance(instance, LiveStatusLogStoreSqlite)
            self.assertEqual('LogStore', instance.name)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)


class ConfigurationTest(unittest.TestCase):
    """Configuration parsing of the module __init__ (max_logs_age,
    flags, journal_mode, archive path)."""

    def test_max_logs_age_variants(self):
        cases = [
            ({}, 365),              # absent -> '365' default, in days
            ({'max_logs_age': '5'}, 5),
            ({'max_logs_age': '10d'}, 10),
            ({'max_logs_age': '2w'}, 14),
            ({'max_logs_age': '3m'}, 93),
            ({'max_logs_age': '1y'}, 365),
        ]
        for overrides, expected in cases:
            with self.subTest(overrides=overrides):
                instance, tmpdir = make_instance(**overrides)
                try:
                    self.assertEqual(expected, instance.max_logs_age)
                finally:
                    shutil.rmtree(tmpdir, ignore_errors=True)

    def test_max_logs_age_invalid_falls_back_to_default(self):
        instance, tmpdir = make_instance(max_logs_age='not-a-duration')
        try:
            self.assertEqual(DEFAULT_LOGS_AGE, instance.max_logs_age)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_flags_and_journal_mode(self):
        instance, tmpdir = make_instance()
        try:
            self.assertFalse(instance.use_aggressive_sql)
            self.assertFalse(instance.read_only)
            self.assertEqual('truncate', instance.journal_mode)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

        instance, tmpdir = make_instance(use_aggressive_sql='1', read_only='1',
                                         journal_mode='wal')
        try:
            self.assertTrue(instance.use_aggressive_sql)
            self.assertTrue(instance.read_only)
            self.assertEqual('wal', instance.journal_mode)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_archive_path_is_created_next_to_database(self):
        instance, tmpdir = make_instance()
        try:
            expected = os.path.join(tmpdir, 'archives')
            self.assertEqual(expected, instance.archive_path)
            self.assertTrue(os.path.isdir(expected))
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)


class SqlFilterTest(unittest.TestCase):
    """make_sql_filter maps livestatus filter operators to SQL clauses.

    The instance is built without __init__ (the filters do not use any
    instance state).
    """

    def setUp(self):
        self.instance = object.__new__(LiveStatusLogStoreSqlite)

    def test_eq(self):
        clause, values = self.instance.make_sql_filter('=', 'host_name', 'test_host_0')()
        self.assertEqual('host_name = ?', clause)
        self.assertEqual(('test_host_0',), values)

    def test_eq_empty_reference_is_null(self):
        clause, values = self.instance.make_sql_filter('=', 'host_name', '')()
        self.assertEqual('host_name IS NULL', clause)
        self.assertEqual((), values)

    def test_ne(self):
        clause, values = self.instance.make_sql_filter('!=', 'state', '2')()
        self.assertEqual('state != ?', clause)
        self.assertEqual(('2',), values)

    def test_match(self):
        clause, values = self.instance.make_sql_filter('~', 'plugin_output', 'CRIT')()
        self.assertEqual('plugin_output LIKE ?', clause)
        self.assertEqual(('%CRIT%',), values)

    def test_eq_nocase(self):
        clause, values = self.instance.make_sql_filter('=~', 'host_name', 'TEST_HOST_0')()
        self.assertEqual('host_name = ?', clause)
        self.assertEqual(('test_host_0',), values)

    def test_comparisons(self):
        for operator, expected in [('<', 'time < ?'), ('>', 'time > ?'),
                                   ('<=', 'time <= ?'), ('>=', 'time >= ?')]:
            with self.subTest(operator=operator):
                clause, values = self.instance.make_sql_filter(operator, 'time', '1234')()
                self.assertEqual(expected, clause)
                self.assertEqual(('1234',), values)

    def test_not_match(self):
        clause, values = self.instance.make_sql_filter('!~', 'host_name', 'foo')()
        self.assertEqual('NOT host_name LIKE ?', clause)
        self.assertEqual(('%foo%',), values)

    def test_unknown_attribute_is_always_true(self):
        clause, values = self.instance.make_sql_filter('=', 'not_a_column', 'x')()
        self.assertEqual('1 = 1', clause)
        self.assertEqual((), values)


class SqlStackTest(unittest.TestCase):
    """LiveStatusSqlStack combines the SQL filter clauses with
    AND/OR/NOT, like the livestatus filter stack does for python
    filters."""

    def make_stack(self):
        instance = object.__new__(LiveStatusLogStoreSqlite)
        stack = LiveStatusSqlStack()
        return instance, stack

    def test_empty_stack_returns_always_true_filter(self):
        _, stack = self.make_stack()
        clause, values = stack.get_stack()()
        self.assertEqual('1 = ?', clause)
        self.assertEqual([1], values)

    def test_and_elements(self):
        instance, stack = self.make_stack()
        stack.put_stack(instance.make_sql_filter('=', 'host_name', 'h1'))
        stack.put_stack(instance.make_sql_filter('>', 'time', '100'))
        stack.and_elements(2)
        clause, values = stack.get_stack()()
        self.assertEqual('(time > ? AND host_name = ?)', clause)
        self.assertEqual(('100', 'h1'), tuple(values))

    def test_or_elements(self):
        instance, stack = self.make_stack()
        stack.put_stack(instance.make_sql_filter('=', 'host_name', 'h1'))
        stack.put_stack(instance.make_sql_filter('=', 'host_name', 'h2'))
        stack.or_elements(2)
        clause, values = stack.get_stack()()
        self.assertEqual('(host_name = ? OR host_name = ?)', clause)
        self.assertEqual(('h2', 'h1'), tuple(values))

    def test_not_elements(self):
        instance, stack = self.make_stack()
        stack.put_stack(instance.make_sql_filter('=', 'host_name', 'h1'))
        stack.not_elements()
        clause, values = stack.get_stack()()
        self.assertEqual('(NOT host_name = ?)', clause)
        self.assertEqual(('h1',), tuple(values))

    def test_and_elements_with_single_filter_is_noop(self):
        instance, stack = self.make_stack()
        stack.put_stack(instance.make_sql_filter('=', 'host_name', 'h1'))
        stack.and_elements(1)
        self.assertEqual(1, stack.qsize())
        clause, _ = stack.get_stack()()
        self.assertEqual('host_name = ?', clause)


class SqliteRoundtripTest(unittest.TestCase):
    """Functional test against a real (temporary) sqlite database:
    table creation, log brok insertion, select and the livestatus
    get_live_data_log query path."""

    def setUp(self):
        self.instance, self.tmpdir = make_instance()
        self.instance.open()
        self.instance.prepare_log_db_table()

    def tearDown(self):
        self.instance.close()
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def manage_log_line(self, line):
        brok = SimpleNamespace(data={'log': line})
        self.instance.manage_log_brok(brok)

    def test_insert_and_select_log_line(self):
        self.manage_log_line(LOG_LINE % int(time.time()))
        rows = self.instance.execute(
            'SELECT host_name, service_description, state, state_type, type FROM logs')
        self.assertEqual(1, len(rows))
        host_name, service_description, state, state_type, type_ = rows[0]
        self.assertEqual('test_host_0', host_name)
        self.assertEqual('test_ok_0', service_description)
        self.assertEqual(2, state)             # CRITICAL (INT column affinity)
        self.assertEqual('HARD', state_type)
        self.assertEqual('SERVICE ALERT', type_)

    def test_select_generator_yields_batches(self):
        self.manage_log_line(LOG_LINE % int(time.time()))
        batches = list(self.instance.select('SELECT * FROM logs'))
        rows = [row for batch in batches for row in batch]
        self.assertEqual(1, len(rows))
        # 16 columns in the logs table
        self.assertEqual(16, len(rows[0]))

    def test_invalid_log_lines_are_not_stored(self):
        # Lines matching the "do not store" pattern are skipped, and
        # lines Logline cannot parse raise inside manage_log_brok,
        # which logs and swallows the error: nothing is inserted.
        self.manage_log_line('[%d] SERVICE ALERT: malformed' % int(time.time()))
        rows = self.instance.execute('SELECT * FROM logs')
        self.assertEqual(0, len(rows))

    def test_get_live_data_log_with_time_filter(self):
        now = int(time.time())
        self.manage_log_line(LOG_LINE % now)
        self.instance.add_filter('>=', 'time', str(now - 60))
        rows = list(self.instance.get_live_data_log())
        self.assertEqual(1, len(rows))
        self.assertEqual('test_host_0', rows[0].host_name)
        self.assertEqual('test_ok_0', rows[0].service_description)

    def test_get_live_data_log_with_excluding_filter(self):
        now = int(time.time())
        self.manage_log_line(LOG_LINE % now)
        # Bound the time range on both sides so the query stays inside
        # today (an unbounded lower bound would make the module scan the
        # archive directory day by day since 1970).
        self.instance.add_filter('>=', 'time', str(now - 120))
        self.instance.add_filter('<', 'time', str(now - 60))
        rows = list(self.instance.get_live_data_log())
        self.assertEqual(0, len(rows))

    def test_log_db_relevant_files_includes_main_for_today(self):
        now = int(time.time())
        relevant = self.instance.log_db_relevant_files(now - 60, now)
        handles = [entry[1] for entry in relevant]
        self.assertIn('main', handles)


class ReadOnlyModeTest(unittest.TestCase):
    """A read_only logstore must not create the logs table nor write
    any log line (open() still creates an empty database file, this is
    the pre-existing behaviour of the module)."""

    def test_read_only_writes_nothing(self):
        instance, tmpdir = make_instance(read_only='1')
        try:
            instance.open()
            instance.prepare_log_db_table()
            brok = SimpleNamespace(data={'log': LOG_LINE % int(time.time())})
            instance.manage_log_brok(brok)
            rows = instance.execute("SELECT name FROM sqlite_master WHERE type='table'")
            self.assertEqual([], rows)
        finally:
            instance.close()
            shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
