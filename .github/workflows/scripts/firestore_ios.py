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
    errors = set()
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
                # Dart can recover an earlier error via a per-test retry.
                errors.discard(event.get("testID"))
                if event["result"] != "success":
                    failed = True
                elif not event["hidden"] and not event["skipped"]:
                    passed += 1
            elif kind == "error":
                errors.add(event["testID"])
            elif kind == "done":
                complete = event["success"] is True
    return started, failed or bool(errors), passed, complete


def capture_simulator(logs, attempt):
    simulator = os.environ.get("SIMULATOR")
    if not simulator:
        return
    path = logs / f"attempt-{attempt}-simulator.log"
    try:
        with path.open("w") as output:
            subprocess.run(
                ["xcrun", "simctl", "spawn", simulator, "log", "show", "--last", "16m",
                 "--style", "compact", "--predicate",
                 'process == "Runner" OR eventMessage CONTAINS "Runner"'],
                stdout=output, stderr=subprocess.STDOUT, timeout=15,
            )
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"Simulator diagnostics unavailable: {error}")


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
        started = timed_out = built = stalled = False
        launch_deadline = begin + launch_seconds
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
                    if not started and not built:
                        # Flutter builds again, even after the workflow's prebuild.
                        console = output.read_text(errors="replace")
                        if "Xcode build done." in console:
                            built = True
                            launch_deadline = time.monotonic() + launch_seconds
                        elif ("Running Xcode build" in console
                              or "Xcode is fetching Swift Package Manager dependencies" in console):
                            launch_deadline = deadline
                    limit = deadline if started else min(deadline, launch_deadline)
                    remaining = limit - time.monotonic()
                    if remaining <= 0:
                        # SIGTERM can flush an empty "done" event while loading.
                        # Only retry if the report was idle before termination.
                        stalled = not any(report_state(report))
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

        console = output.read_text(errors="replace")
        print(console)
        started, failed, passed, complete = report_state(report)
        print(f"Attempt {attempt} took {time.monotonic() - begin:.1f}s, exit={proc.returncode}, "
              f"started={started}, timed_out={timed_out}, passed={passed}, "
              f"failed={failed}, complete={complete}")
        if not timed_out and proc.returncode == 0 and started and complete and passed and not failed:
            return 0
        if started or passed or (complete and not stalled):
            break
        # An explicit device launch failure may itself fail the hidden loading test.
        # Match the prebuild's exception for the Swift package resolution race.
        spm_race = "Could not resolve package dependencies" in console
        if not spm_race and any(message in console for message in (
            "Could not build the application for the simulator",
            "Could not find the built application bundle",
            "Failed to build iOS app",
        )):
            break
        launch_error = ("Unable to start the app on the device" in console
                        or "Connecting to the VM Service timed out" in console)
        if not (launch_error or spm_race or stalled):
            break
        capture_simulator(logs, attempt)
        if attempt == 1 and time.monotonic() < deadline:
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
