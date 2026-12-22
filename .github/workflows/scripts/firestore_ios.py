"""Bound Firestore's iOS simulator launch without retrying test failures."""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def report_state(report):
    """Return (started, failed, passed, complete) from the Dart JSON reporter."""
    started = failed = complete = False
    passed = 0
    if not report.exists():
        return started, failed, passed, complete

    with report.open("rb") as events:
        for line in events:
            if not line.endswith(b"\n"):  # The reporter may still be writing.
                break
            event = json.loads(line)
            kind = event["type"]
            if kind == "testStart" and event["test"]["groupIDs"]:
                # The synthetic suite-loading test has no groups.
                started = True
            elif kind == "testDone":
                if event["result"] != "success":
                    failed = True
                elif not event["hidden"] and not event["skipped"]:
                    passed += 1
            elif kind == "error":
                failed = True
            elif kind == "done":
                complete = event["success"] is True
    return started, failed, passed, complete


def stop_group(proc):
    # A stuck Flutter process can leave xcrun log readers behind.
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def run(command, logs, launch_seconds=300, budget_seconds=900):
    deadline = time.monotonic() + budget_seconds
    for attempt in (1, 2):
        report = logs / f"attempt-{attempt}.json"
        output = logs / f"attempt-{attempt}.log"
        begin = time.monotonic()
        if begin >= deadline:
            break
        print(f"iOS attempt {attempt} starting, {deadline - begin:.0f}s remaining")
        started = timed_out = False
        # A regular file avoids waiting for a pipe inherited by simulator tools.
        with output.open("x") as log:
            proc = subprocess.Popen(
                [*command, f"--file-reporter=json:{report}"],
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
            )
            try:
                while proc.poll() is None:
                    if not started and report_state(report)[0]:
                        started = True
                        print(f"Test execution started after {time.monotonic() - begin:.1f}s")
                    limit = deadline if started else min(deadline, begin + launch_seconds)
                    remaining = limit - time.monotonic()
                    if remaining <= 0:
                        timed_out = True
                        break
                    try:
                        proc.wait(timeout=min(remaining, 1))
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if proc.returncode != 0:
                    stop_group(proc)
                    proc.wait()

        started, failed, passed, complete = report_state(report)
        print(f"Attempt {attempt} took {time.monotonic() - begin:.1f}s, exit={proc.returncode}, "
              f"started={started}, timed_out={timed_out}, passed={passed}, "
              f"failed={failed}, complete={complete}")
        if not timed_out and proc.returncode == 0 and started and complete and passed and not failed:
            return 0
        if started or complete or passed:
            break
        # An explicit device launch failure may itself fail the hidden loading test.
        launch_error = "Unable to start the app on the device" in output.read_text(errors="replace")
        if not launch_error and (failed or not timed_out):
            break
        if attempt == 1:
            print("No test started. Retrying launch once on the booted simulator.")
    return 1


if __name__ == "__main__":
    def cancel(signum, frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, cancel)
    logs = Path(os.environ["RUNNER_TEMP"]) / "firestore-ios"
    logs.mkdir()
    sys.exit(run(["flutter", "test", os.environ["TEST_TARGET"], "-d", os.environ["SIMULATOR"],
                  "--timeout", "10x", "--dart-define=CI=true"], logs))
