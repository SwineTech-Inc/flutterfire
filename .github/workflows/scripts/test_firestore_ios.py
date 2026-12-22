"""Run with python3 -m unittest test_firestore_ios.py from this directory."""

import sys
import tempfile
import unittest
from pathlib import Path

from firestore_ios import run

# A real subprocess exercises file buffering, deadlines and process exit codes.
FAKE = """
import json, sys, time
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
    if mode == 'launch-error':
        print('Unable to start the app on the device')
        emit('testDone', hidden=True, result='error', skipped=False)
        emit('done', success=False)
        sys.exit(1)
    if mode == 'build-error':
        sys.exit(1)
    emit('testDone', hidden=True, result='success', skipped=False)
    emit('testStart', test={'groupIDs': [2]})
    if mode == 'slow':
        time.sleep(1.4)
    if mode == 'active-hang':
        time.sleep(30)
    if mode == 'fail':
        print('Unable to start the app on the device')
        emit('testDone', hidden=False, result='failure', skipped=False)
        sys.exit(1)
    emit('testDone', hidden=False, result='success', skipped=mode=='skip')
    if mode != 'incomplete':
        emit('done', success=True)
    if mode == 'foreground':
        print('Failed to foreground app')
        sys.exit(1)
"""

class FirestoreIOS(unittest.TestCase):
    def check_run(self, mode, expected, attempts=1):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            result = run([sys.executable, '-c', FAKE, mode], logs,
                         launch_seconds=1, budget_seconds=3)
            self.assertEqual(result, expected)
            self.assertEqual(len(list(logs.glob('attempt-*.log'))), attempts)
            if mode in ('twice', 'hang'):
                self.assertIn('Xcode build done.', (logs / 'attempt-1.log').read_text())

    def test_launch_retry(self):
        for mode in ['hang', 'launch-error']:
            with self.subTest(mode=mode):
                self.check_run(mode, 0, attempts=2)

    def test_active_tests_can_outlive_launch_deadline(self):
        self.check_run('slow', 0)

    def test_launch_retries_only_once(self):
        self.check_run('twice', 1, attempts=2)

    def test_no_retry_or_false_success(self):
        for mode in ['build-error', 'foreground', 'fail', 'skip', 'incomplete', 'active-hang']:
            with self.subTest(mode=mode):
                self.check_run(mode, 1)
