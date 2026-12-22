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
    if mode == 'fetch':
        print('Xcode is fetching Swift Package Manager dependencies.', flush=True)
        time.sleep(1.4)
    if mode in ('cold', 'fetch'):
        print('Running Xcode build...', flush=True)
        if mode == 'cold':
            time.sleep(1.4)
        print('Xcode build done.', flush=True)
    if mode in ('launch-error', 'vm-timeout', 'build-error', 'bundle', 'spm'):
        if mode == 'bundle':
            print('Could not find the built application bundle at /tmp/test.app.')
        if mode == 'spm':
            print('Could not resolve package dependencies')
        if mode in ('build-error', 'spm'):
            print('Failed to build iOS app')
            print('Could not build the application for the simulator.')
        print('Connecting to the VM Service timed out.' if mode == 'vm-timeout'
              else 'Unable to start the app on the device.')
        emit('testDone', hidden=True, result='error', skipped=False)
        emit('done', success=False)
        sys.exit(1)
    if mode == 'recovered':
        emit('error', testID=3)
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
    emit('testDone', testID=3, hidden=False, result='success', skipped=mode=='skip')
    if mode != 'incomplete':
        emit('done', success=True)
    if mode == 'foreground':
        print('Failed to foreground app')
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
        for mode in ['shutdown', 'spm', 'hang', 'launch-error', 'vm-timeout']:
            with self.subTest(mode=mode):
                self.check_run(mode, 0, attempts=2)

    def test_active_tests_can_outlive_launch_deadline(self):
        self.check_run('slow', 0)

    def test_cold_build_can_outlive_launch_deadline(self):
        for mode in ('fetch', 'cold'):
            with self.subTest(mode=mode):
                self.check_run(mode, 0)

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

    def test_no_retry_or_false_success(self):
        for mode in ['bundle', 'build-error', 'foreground', 'fail', 'skip', 'incomplete', 'active-hang']:
            with self.subTest(mode=mode):
                self.check_run(mode, 1)
