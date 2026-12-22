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
    groups = {}
    if not report.exists():
        return started, failed, passed, complete

    with report.open("rb") as events:
        for line in events:
            if not line.endswith(b"\n"):  # The reporter may still be writing.
                break
            event = json.loads(line)
            kind = event["type"]
            if kind == "group":
                group = event["group"]
                groups[group["id"]] = group["name"]
            elif kind == "testStart" and event["test"]["groupIDs"]:
                # Loading has no groups. Dart emits group hooks as tests too,
                # even when Firebase initialization stalls before the suite.
                test = event["test"]
                parent = groups.get(test["groupIDs"][-1], "")
                prefix = f"{parent} " if parent else ""
                if test["name"] not in (prefix + "(setUpAll)", prefix + "(tearDownAll)"):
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
                ["xcrun", "simctl", "spawn", simulator, "log", "show", "--last", "21m",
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


def run(command, logs, launch_seconds=480, budget_seconds=1200):
    deadline = time.monotonic() + budget_seconds
    for attempt in (1, 2):
        report = logs / f"attempt-{attempt}.json"
        output = logs / f"attempt-{attempt}.log"
        begin = time.monotonic()
        if begin >= deadline:
            break
        print(f"iOS attempt {attempt} starting, {deadline - begin:.0f}s remaining")
        # Reserve the remaining time for the retry, including its Xcode build.
        # Flutter's JSON test events are independent of SDK progress messages.
        started = timed_out = False
        limit = min(deadline, begin + launch_seconds) if attempt == 1 else deadline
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
                        limit = deadline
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

        console = output.read_text(errors="replace")
        print(console)
        # A SIGTERM during suite loading can flush an empty "done" event.
        # Once a real test starts, even a late failure must remain a failure.
        reported_start, failed, passed, complete = report_state(report)
        started = started or reported_start
        print(f"Attempt {attempt} took {time.monotonic() - begin:.1f}s, exit={proc.returncode}, "
              f"started={started}, timed_out={timed_out}, passed={passed}, "
              f"failed={failed}, complete={complete}")
        if not timed_out and started and complete and passed and not failed:
            if proc.returncode == 0:
                return 0
            # Flutter can exit 1 on this error alone, after every test has passed.
            if proc.returncode == 1 and "Failed to foreground app" in console:
                print(f"All {passed} tests passed. Accepting Flutter's foreground error.")
                return 0
        if started or passed:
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
