"""Run with python3 -m unittest test_firestore_ios.py from this directory."""

import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from firestore_ios import capture_simulator, run

# A real subprocess exercises file buffering, deadlines and process exit codes.
FAKE = """
import json, signal, sys, time
from pathlib import Path

report = Path(sys.argv[-1].split('json:', 1)[1])
mode = sys.argv[1] if not report.with_name('attempt-1.json').exists() else 'pass'
with report.open('w') as f:
    def emit(kind, **values):
        print(json.dumps(dict(type=kind, **values)), file=f, flush=True)
    emit('testStart', test={'groupIDs': []})
    if sys.argv[1] == 'twice' or mode == 'hang':
        print('Xcode build done.', flush=True)
        time.sleep(30)
    if mode == 'shutdown':
        def terminate(*args):
            emit('done', success=True)
            sys.exit(0)
        signal.signal(signal.SIGTERM, terminate)
        time.sleep(30)
    if mode in ('build-stall', 'silent'):
        if mode == 'build-stall':
            print('Running Xcode build...', flush=True)
        time.sleep(30)
    if mode in ('early-exit', 'build-error', 'slow-retry'):
        if mode == 'build-error':
            print('Failed to build iOS app')
        emit('testDone', hidden=True, result='error', skipped=False)
        emit('done', success=False)
        sys.exit(1)
    if sys.argv[1] == 'slow-retry':
        time.sleep(1.4)
    emit('testDone', hidden=True, result='success', skipped=False)
    emit('group', group={'id': 2, 'name': 'cloud_firestore'})
    if mode in ('setup-hang', 'setup-fail'):
        emit('testStart', test={'groupIDs': [2], 'name': 'cloud_firestore (setUpAll)'})
        if mode == 'setup-hang':
            time.sleep(30)
        emit('testDone', hidden=False, result='error', skipped=False)
        emit('testStart', test={'groupIDs': [2], 'name': 'cloud_firestore (tearDownAll)'})
        emit('testDone', hidden=True, result='success', skipped=False)
        emit('done', success=False)
        sys.exit(1)
    emit('testStart', test={'groupIDs': [2], 'name': 'cloud_firestore example'})
    if mode == 'recovered':
        emit('error', testID=3)
    if mode == 'slow':
        time.sleep(1.4)
    if mode == 'active-hang':
        time.sleep(30)
    if mode == 'fail':
        print('Unable to start the app on the device')
        print('Failed to foreground app; open returned 1')
        emit('testDone', hidden=False, result='failure', skipped=False)
        sys.exit(1)
    emit('testDone', testID=3, hidden=False, result='success', skipped=mode in ('skip', 'foreground-skip'))
    if mode not in ('incomplete', 'foreground-incomplete'):
        emit('done', success=True)
    if mode.startswith('foreground'):
        print('Failed to foreground app; open returned 1')
        sys.exit(2 if mode == 'foreground-crash' else 1)
    if mode == 'exit-1':
        sys.exit(1)
"""

class FirestoreIOS(unittest.TestCase):
    def check_run(self, mode, expected, attempts=1):
        with tempfile.TemporaryDirectory() as tmp, patch('firestore_ios.capture_simulator') as capture:
            logs = Path(tmp)
            result = run([sys.executable, '-c', FAKE, mode], logs,
                         launch_seconds=1, budget_seconds=3)
            self.assertEqual(result, expected)
            self.assertEqual(len(list(logs.glob('attempt-[12].log'))), attempts)
            self.assertEqual(capture.call_count, 2 if mode == 'twice' else attempts - 1)
            if mode in ('twice', 'hang'):
                self.assertIn('Xcode build done.', (logs / 'attempt-1.log').read_text())

    def test_launch_retry(self):
        for mode in ['shutdown', 'silent', 'hang', 'build-stall', 'early-exit', 'build-error']:
            with self.subTest(mode=mode):
                self.check_run(mode, 0, attempts=2)

    def test_retry_before_first_test_including_group_hooks(self):
        for mode in ('setup-hang', 'setup-fail'):
            with self.subTest(mode=mode):
                self.check_run(mode, 0, attempts=2)

    def test_active_tests_can_outlive_launch_deadline(self):
        self.check_run('slow', 0)

    def test_retry_can_use_remaining_budget_for_rebuild(self):
        self.check_run('slow-retry', 0, attempts=2)

    def test_simulator_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ', SIMULATOR='test'):
            with patch('firestore_ios.subprocess.run') as cmd:
                capture_simulator(Path(tmp), 1)
            self.assertIn('test', cmd.call_args.args[0])
            self.assertTrue((Path(tmp) / 'attempt-1-simulator.log').exists())

    def test_flutter_retry_can_recover(self):
        self.check_run('recovered', 0)

    def test_launch_retries_only_once(self):
        self.check_run('twice', 1, attempts=2)

    def test_foreground_error_after_a_passing_suite(self):
        self.check_run('foreground', 0)

    def test_no_retry_or_false_success(self):
        for mode in ['fail', 'skip', 'incomplete', 'active-hang', 'exit-1', 'foreground-crash',
                     'foreground-skip', 'foreground-incomplete']:
            with self.subTest(mode=mode):
                self.check_run(mode, 1)
