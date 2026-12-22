# SwineTech Custom Flutterfire — BOM Port Runbook

Executable process for porting SwineTech's custom Flutterfire changes forward onto a new
Firebase **BOM** release. This is the modern (Pigeon‑26 / pub‑workspace / relative‑path) procedure,
refined during the **4.16.1** port. It supersedes the older steps in the Confluence page
"Custom Flutterfire Package" (swinetech.atlassian.net › PigFlow), which assumed the pre‑workspace,
git‑ref era.

> TL;DR for the next port: branch off the new upstream release → diff the *previous* SwineTech working
> branch against *its* baseline to see our changes → re‑apply them onto the new baseline (adapting for
> drift), generated Pigeon files included (**never regenerate them**) → `dart analyze` → revert repo‑wide
> format noise → convert pubspecs to **relative paths** → verify a standalone `flutter pub get` dedupes
> `_flutterfire_internals` → carry the pull request checks forward and publish the Android library they use.

---

## 1. What we customize (the deliverables)

All package customization lives in **`cloud_firestore`** + **`_flutterfire_internals`** (plus two
non‑package changes, below):

1. **QuerySnapshotChanges feature** — a "true" query snapshot that streams only the *changed* documents
   (`DocumentChange`s + metadata) instead of the whole result set. New public `Query.snapshotChanges()`.
2. **write_batch fixes** — reset `_committed = false;` in the commit `catch` so a failed commit can retry,
   plus `removeFromBatch()` and `getBatchData()` API additions.
3. **exception.dart** — for `not-found` errors whose message contains `NOT_FOUND:`, surface the
   Firestore‑provided reason/document path instead of the generic message.

**Platforms:** the new methods in items 1 and 2 are implemented for Android, iOS and macOS. macOS shares the iOS
source through one symlink per file, so every iOS file we add needs a matching link under `macos/`. On web they
throw, and the Windows plugin doesn't compile. Charlotte, the only user of this line, builds only Android and iOS.

**Non‑package change — CI Cloud Functions lockfile (ENG‑78):** `.github/workflows/scripts/functions/package-lock.json`
pins patched versions upstream doesn't resolve yet: `websocket-driver` 0.8.3, `body-parser` 1.20.9 with `express` 4.22.3
and `qs` 6.16.3, `@fastify/busboy` 3.2.7, `fast-xml-parser` 5.12.1, `protobufjs` 7.6.6, `proxy-addr` 2.0.8,
`@grpc/grpc-js` 1.14.7 and `semver` 7.8.6. Dependabot can't open pull requests for files under `.github/workflows/`,
so this lockfile is updated by hand. It lives outside `packages/`, so Step 1's added‑file listing won't surface it.
Don't hand‑merge the lockfile: take the new baseline's copy and regenerate:
```bash
cd .github/workflows/scripts/functions && npm update websocket-driver body-parser express qs @fastify/busboy \
  fast-xml-parser protobufjs proxy-addr @grpc/grpc-js semver --package-lock-only --lockfile-version=2
```
Drop a package from the list once upstream resolves a patched version on its own.

**Non‑package change — pull request checks (ENG-1695):** the checks build and test the fork's own packages, not the
published ones. Two workflows do this:

- **`swinetech-firestore`** runs on every pull request. Its one job, **Firestore Dart tests**, checks that both example
  apps take every Firebase package from this repository, then runs the `_flutterfire_internals`,
  `cloud_firestore_platform_interface` and `cloud_firestore` tests.
- **`e2e-firestore`** runs only when a path in its filters changes. On the fork, Android and iOS run by default
  for affected paths. Android also checks that Gradle selected the fork's Firestore library and runs the plugin's
  Android unit tests. No job calls `snapshotChanges()` on a device.
- **To include macOS, web and web-wasm**, add the `firestore-extended` label to the pull request before the next
  push or reopen. Adding or removing a label alone does not trigger a run. The normal path filters still apply.
  Remove the label to return to mobile-only checks on the next run. The fork skips these three jobs on non-PR
  runs. Other repository owners keep the upstream platform selection.
- **Firestore iOS on the fork.** Retry once if Flutter exits before a real test starts or no test has started
  after eight minutes, including the Xcode rebuild. Both attempts share 20 minutes. Once a test starts,
  the suite runs within the remaining budget without another launch. Success requires a
  completed passing report and a clean exit. The one exit accepted after a passing report is Flutter's
  "Failed to foreground app" error. This job starts only the Firestore emulator.
  GitHub-hosted runners skip simulator shutdown because GitHub discards the VM. Self-hosted runners retain it.
  When available, the `firestore-ios-<run attempt>` artifact retains attempt logs, Flutter JSON reports,
  launch diagnostics and up to two hosted simulator crash excerpts for seven days. Diagnostic failures do not change the test verdict.

Carry all of these forward. Edits to upstream files are marked with a `SwineTech:` comment, except where the table
says otherwise.

| File | What the fork needs in it |
|---|---|
| `.github/workflows/swinetech-firestore.yml` | New file. |
| `.github/workflows/scripts/fetch-fork-firestore.sh` | New file. Downloads the fork's Android Firestore library and checks its hashes (Step 2b). |
| `.github/workflows/e2e_tests_firestore.yaml` | The Flutter pins, `fork-firestore: true` on `android`, the owner check for `fork-firestore` on `ios`, the `firestore-extended` guards on macOS and both web jobs, the `windows` skip, and `packages/_flutterfire_internals/**` in both path filters. |
| `.github/workflows/reusable_e2e_android.yaml` | The `fork-firestore` input and the steps that use it. |
| `.github/workflows/reusable_e2e_ios.yaml` | Keep the default-off `fork-firestore` input, macos-26 runner with iOS 26.5+ (26.x) and separate compile cache until [runner-images #15553](https://github.com/actions/runner-images/issues/15553) is resolved, wrapper tests, Firestore-only command and timeout, Functions install and cache-save guards, hosted shutdown override, boot marker, bounded crash collection, upload and full-dump guard. |
| `.github/workflows/scripts/firestore_ios.py` and `test_firestore_ios.py` | Run `python3 -m unittest test_firestore_ios.py` in that directory to check launch retries and verdicts. |
| `.github/workflows/reusable_e2e_changes.yaml` | `packages/_flutterfire_internals/**` in the shared filter, and the package's `ios/**` in the macOS filter. |
| `packages/cloud_firestore/cloud_firestore/example/pubspec.yaml` and `pipeline_example/pubspec.yaml` beside it | Local paths (Step 7). |
| `packages/cloud_firestore/cloud_firestore/example/android/build.gradle` | The `fork-maven` repository and the `force` line. |
| `packages/cloud_firestore/cloud_firestore/pipeline_example/android/build.gradle.kts` | The same two. It reads the main example's `fork-maven` folder. |
| `packages/cloud_firestore/cloud_firestore/example/android/.gitignore` | Ignores `fork-maven`. |
| `gradle.properties` and `gradle/wrapper/gradle-wrapper.properties` in `packages/cloud_firestore/cloud_firestore/example/android/` | Android Gradle Plugin 8.11.1 and Gradle 8.14, which Flutter 3.47.8 needs. No comment marks these. Keep upstream's versions if they are newer. |
| Two links under `packages/cloud_firestore/cloud_firestore/macos/`, to `FLTQuerySnapshotChangesStreamHandler.m` and `.h` | New files. The macOS sources need them to compile. |

Tests to carry with them: the two `not-found` tests in `packages/_flutterfire_internals/test/exception_test.dart`, and
the test files that Step 1 lists.

- **Windows is skipped** on the fork (`github.repository_owner != 'SwineTech-Inc'`) because the plugin doesn't compile
  there. The generated `windows/messages.g.h` declares the three `*Changes` methods and nothing implements them.
- **Flutter is pinned** to charlotte's version, 3.47.8, in `swinetech-firestore.yml` and in the `android`, `ios`,
  `macos` and `web` jobs of `e2e_tests_firestore.yaml`. When charlotte moves, move all of them together.
- **`web-wasm` has its own pin**, 3.44.0. It is upstream's, added to check whether a `startAfter` failure in the wasm
  build happens only on 3.47. Remove it only when that failure is gone on the newer version.
- **`e2e_tests_pipeline.yaml` doesn't download the library.** It is disabled on the fork, and its Android job stops early
  without its secrets. If it is ever turned on, its Android job must run `fetch-fork-firestore.sh` before it builds.

**Why all the BOM packages get touched (not just cloud_firestore):** `_flutterfire_internals` carries the
exception.dart change, and every firebase package depends on it. For a consumer to get *one* forked copy
of `_flutterfire_internals` (not a pub.dev copy), every fork‑family package must reference its
intra‑family deps from the fork, not pub.dev.

## 2. Branch model

| Role | Name | Notes |
|------|------|-------|
| Pristine upstream baseline | `SwineTech/bom_X.Y.Z-baseline` | exact upstream release commit, untouched |
| Fork branch (the default branch) | `SwineTech/bom_X.Y.Z-a` | baseline + our customizations; changes land only by pull request |
| Work branch | any name, from `-a` | carries the port until its pull request into `-a` merges |
| Reference (previous port) | `origin/SwineTech/bom_<prev>-a` (or `bom_<prev>`) | the last *committed* customization to copy from |

- The **reference** is the diff `SwineTech/bom_<prev>-baseline` → `SwineTech/bom_<prev>(-a)`. That diff *is*
  the customization set to replicate.
- **`-a` is the first cut, not a revision marker.** Before any fork commit exists, push `-baseline` and `-a`
  at the upstream commit and have an organization owner make `-a` the default branch: the organization
  ruleset protects only the default branch. Rebase-merge the work branch's pull request into `-a`, never
  squash. Revisions are annotated tags `SwineTech/bom_X.Y.Z-a.N` on the merged `-a` commit, and consumers
  pin the tag. With the relative‑path pubspecs (below) a revision is cheap: merge the fix, cut the next tag,
  move charlotte's refs — no fork‑pubspec churn. The full procedure is pigflow's
  [`charlotte/SWINETECH_FIREBASE_FORK.md` §10](https://github.com/SwineTech-Inc/pigflow/blob/master/charlotte/SWINETECH_FIREBASE_FORK.md#10-runbook-re-forking-onto-a-new-baseline).
- An *aborted/unfinished* port branch is NOT a usable reference — use the last fully committed one.

**Pull request rules:**

- Never put `[skip ci]` or a `skip-checks: true` line in a commit message. GitHub skips the checks when the
  latest commit has one.
- Changing a pull request's base branch doesn't start the checks. Push a commit, or close and reopen it.
- Before merging, confirm that **Firestore Dart tests** passed on the latest commit. No branch rule requires it, so
  GitHub allows the merge without it. Check any `e2e-firestore` jobs that ran too.

## 3. Prerequisites

```bash
dart pub global activate melos
dart pub global activate flutter_plugin_tools
brew install clang-format swiftformat jq
```
Toolchain seen for 4.16.1: flutter 3.41.0, dart 3.11.0, pigeon 26.3.4 (google-java-format NOT needed).
Building the examples for Android uses Gradle 8.14: run it with Java 17 or 21. It can't run on Java 25.

---

## 4. Procedure

### Step 0 — Create the branches
Find the upstream release commit (its `chore(release): publish packages` commit; note the BoM version).
Push `SwineTech/bom_X.Y.Z-baseline` and `SwineTech/bom_X.Y.Z-a` at it (identical at first), have an
organization owner make `-a` the default branch (§2), then create a work branch from `-a` for every step
below. Bootstrap so analysis/codegen work:
```bash
melos bootstrap   # resolves the pub workspace (flutter pub get at the root)
```

### Step 1 — Bring in the NEW feature files (added, not modified) verbatim
These don't exist upstream, so copy them straight from the reference branch:
```bash
git diff --name-status --diff-filter=A <prev-baseline>..<prev-ref> -- packages   # list the added files
git checkout <prev-ref> -- <each added path>
```
For 4.16.1 these were 10 files: 2 Android (`streamhandler/QuerySnapshotChangesStreamHandler.java`,
`streamhandler/QuerySnapshotWrapper.java`), 4 iOS (`FLTQuerySnapshotChangesStreamHandler.m`/`.h`,
`QuerySnapshotWrapper.m`/`.h`), 4 Dart (`query_snapshot_changes.dart`,
`platform_interface_query_snapshot_changes.dart`, `method_channel_query_snapshot_changes.dart`,
`method_channel/utils/method_channel_query_snapshot_changes.dart`).

For 5.1.0 the listing gives 13 files: 1 Android, 2 iOS, 2 macOS links, 3 Dart, 3 Android unit tests and 2 Dart test
files. The macOS links must stay symlinks: `git ls-files -s` shows mode `120000` for them.

The listing covers only `packages/`. Copy all new files under `.github/workflows/` from §1 the same way, and this
runbook.

### Step 2 — Hand‑apply the MODIFIED‑file edits, then rename `Pigeon*` → `Internal*`
For each modified, non‑generated, non‑pubspec file, view `git diff <prev-baseline>..<prev-ref> -- <file>`
and apply the hunk onto the new baseline (adapt where upstream drifted). **Files that are *identical*
between the new baseline and the old baseline can just be `git checkout <prev-ref> -- <file>`** (verify with
`git diff --quiet <prev-baseline>..<new-baseline> -- <file>` first; `query.dart` qualified in 4.16.1).

Do the same for the modified `.github/` and example app files in §1's table.

**Pigeon‑26 rename (critical):** Pigeon ≥ 26 forbids class names starting with `Pigeon`. Upstream renamed
the message types `Pigeon*` → `Internal*`. So our new pigeon class is **`InternalQuerySnapshotChanges`**, and
ported code referencing the 11 message types must use `Internal*`. Rename with a guard that protects
`toPigeon*` method names and `FirestorePigeonFirebaseApp`:
```
(?<![A-Za-z])Pigeon<Type>\b   →   Internal<Type>
```
Merge points worth noting: `exception.dart` (splice the not‑found block into the `if (details != null)`
branch); `method_channel_firestore.dart` already uses `PigeonCodec()` for channels (use it for the new
`querySnapshotChangesChannel`); pigeon input `pigeons/messages.dart` gets the new class + 3 `@async` host
methods (`namedQueryGetChanges`, `queryGetChanges`, `querySnapshotChanges`).

### Step 2b — Native: MIRROR the upstream regular‑query path (do NOT copy the old wrapper approach)
**Biggest lesson of the 4.16.1 port.** The old reference used a `QuerySnapshotWrapper` + a manual
`List`‑decode on the Dart side. Under Pigeon 26 that is fragile — upstream rewrote the *regular* query path
to **emit the Pigeon object directly** through the Pigeon‑aware codec. Mirror that for the changes feature:

- **Android** `QuerySnapshotChangesStreamHandler.java`: `events.success(PigeonParser.toPigeonQuerySnapshotChanges(qs, behavior))`
  (mirror `QuerySnapshotsStreamHandler`). Add `toPigeonQuerySnapshotChanges` to `PigeonParser` (mirror
  `toPigeonQuerySnapshot`, minus `documents`). Add 3 plugin methods mirroring `namedQueryGet`/`queryGet`/`querySnapshot`
  (register `QuerySnapshotChangesStreamHandler` on `METHOD_CHANNEL_NAME + "/queryChanges"`); import the handler class.
- **iOS** `FLTQuerySnapshotChangesStreamHandler.m`: `events([FirestorePigeonParser toPigeonQuerySnapshotChanges:... ])`
  (mirror `FLTQuerySnapshotStreamHandler`). Add `toPigeonQuerySnapshotChanges` to `FirestorePigeonParser` (`.h`+`.m`).
  Add 3 plugin methods mirroring `namedQueryGetApp`/`queryGetApp`/`querySnapshotApp`; add the import + a
  `kFLTFirebaseFirestoreQuerySnapshotChangesEventChannelName = @".../queryChanges"` constant.
- **Dart** `method_channel_query.dart` `snapshotChanges()`: mirror `snapshots()` — call `querySnapshotChanges`,
  listen on `querySnapshotChangesChannel`, then `final result = snapshot as InternalQuerySnapshotChanges;`.
  Since 5.1.0 `snapshots()` delegates to an `async*` `_snapshots()`, so a listener cancelled while registering
  never attaches natively (upstream `f09c359f4`); `snapshotChanges()` mirrors it with `_snapshotChanges()`.
  Unlike `snapshots()`, it also forwards completion (`onDone: controller.close`): Android ends a failed
  changes stream with an error and then `endOfStream()`.

Consequence: the codec `writeQuerySnapshotWrapper` dispatch and the iOS writer wrapper serialization are
**unnecessary and skipped**; the copied `QuerySnapshotWrapper.*` files **and** the `utils/method_channel_query_snapshot_changes.dart` duplicate
are unused in this approach — **delete them** (done in 4.16.1, so the new-file set is effectively 6, not 10).
`android/build.gradle`: **re‑add** the `mavenLocal()` repos + custom Firestore impl lines — the
swap‑in point for a locally‑built custom Firestore AAR (the separate "custom firebase‑android‑sdk" task). Pin to
the BOM's resolved Firestore version + `-a`: for 5.1.0, firebase‑bom `35.1.0` → Firestore `27.1.0` → build the
fork AAR as `27.1.0-a`, whose POM lists `firebase-common 23.0.0` + `play-services-tasks 18.4.0`. Derive the
versions from `firebase_core/android/gradle.properties` (`FirebaseSDKVersion`) → the firebase‑bom POM →
the firestore POM, all under `dl.google.com/dl/android/maven2`.

> **⚠️ The `-a` AAR will NOT be used unless you `force` it — pinning the version is not enough.** The
> firebase‑bom (applied transitively by `firebase_core` + every other `firebase_*` plugin the app uses)
> pins `firebase-firestore:27.1.0`, and Gradle ranks a bare `27.1.0` **above** `27.1.0-a` (any plain `-a`
> qualifier sorts *below* the release). So the BoM silently wins, the **stock** SDK loads, and the custom
> AAR is never even fetched (symptom: logcat prints `(27.1.0)`, not `(27.1.0-a)`). Fix: in the **consuming
> app's** `android/build.gradle` (e.g. `charlotte/android/build.gradle`) add a hard override inside `allprojects`:
> ```groovy
> configurations.all { resolutionStrategy {
>     force 'com.google.firebase:firebase-firestore:27.1.0-a'
> } }
> ```
> Use `force`, **not** `strictly` (`27.1.0-a` is below the BoM floor of `27.1.0`, so `strictly` fails the
> build as unsatisfiable) and **not** a version bump like `27.1.1-a` (it wins only until the next BoM pins
> `27.1.1`, then silently reverts to stock). `force` is BoM‑bump‑proof but sticky — when re‑forking against
> a newer BoM, bump the published version **and** this pin together. Verify (no device needed) with
> `./gradlew :app:dependencies --configuration <flavor>RuntimeClasspath` from the app's `android/` →
> expect `firebase-firestore:27.1.0 -> 27.1.0-a`.
>
> **Build the AAR with the cache OFF:** the SDK repo sets `org.gradle.caching=true`, so rebuild via
> `./gradlew :firebase-firestore:clean :firebase-firestore:publishMavenAarPublicationToMavenLocal --no-build-cache --rerun-tasks`.
> When verifying the AAR contents, grep the **specific** removed string (e.g. `received (%s): %s`), not the
> substring `Stream received` — the latter also matches the unrelated, never‑removed `Stream received headers` log.

**Publish the library for the checks (ENG-1695).** The example apps, and so the Android job, get the fork's Firestore
library from a public release on `SwineTech-Inc/firebase-android-sdk`. For 5.1.0 that is the release
`SwineTech/bom_27.1.0-a.1`. After building a new AAR:

1. Create a release on the matching `firebase-android-sdk` tag, which must be pushed first, with the AAR and its POM.
   The build above leaves both in `~/.m2/repository/com/google/firebase/firebase-firestore/<version>/`. Use the same two
   files that charlotte ships, not a second build:
   ```bash
   gh release create 'SwineTech/bom_<version>.<N>' --verify-tag -R SwineTech-Inc/firebase-android-sdk \
     --title 'SwineTech/bom_<version>.<N>' --notes 'Firestore library for the flutterfire checks' \
     firebase-firestore-<version>.aar firebase-firestore-<version>.pom
   ```
   Here `<version>` includes the `-a`, as in `27.1.0-a`.
2. Update these together:
   - the `implementation` line in the plugin's `android/build.gradle`
   - the `force` lines in `example/android/build.gradle` and `pipeline_example/android/build.gradle.kts`
   - `VERSION`, `TAG`, `AAR_SHA256` and `POM_SHA256` in `.github/workflows/scripts/fetch-fork-firestore.sh`
     (`shasum -a 256 <file>` prints a hash)
3. Run the script from the repository root. It must print `OK` for both files. To try the files before publishing them,
   set `FORK_FIRESTORE_BASE_URL` to `file://` and the folder that holds them.
   ```bash
   .github/workflows/scripts/fetch-fork-firestore.sh packages/cloud_firestore/cloud_firestore/example/android/fork-maven
   ```

The Android job fails if the plugin and the main example's `force` line disagree. No job builds `pipeline_example` for
Android, so check its line by hand. Both examples look for this library only in `fork-maven`, never in `mavenLocal()`,
so **anyone building either example for Android locally must run the script first**.

Also restore `setLoggingEnabled(false)` ("can enable for debugging") — but in 4.16.1 it goes in
`FlutterFirebaseFirestorePlugin.getFirestoreFromPigeon` (right after `setFirestoreSettings`), NOT the codec,
since the instance/settings path moved codec→plugin in the Pigeon‑26 era.

### Step 2c — Verify every `*Changes` artifact matches its CURRENT non‑`*Changes` source (ALL file types)
This is the diligence the Confluence doc demands. Every `*Changes` function/type is derived from a non‑`*Changes`
original (`querySnapshotChanges`←`querySnapshot`, `QuerySnapshotChanges`←`QuerySnapshot`, `toPigeonQuerySnapshotChanges`←`toPigeonQuerySnapshot`, …).
**Upstream may have changed the original between the previous and the new baseline**, so confirm each `*Changes`
artifact carries that change. There are two production methods, verified differently:

- **Mirror‑derived** (Step 2/2b built it by copying the *current* non‑`*Changes` source and swapping the
  type/name): all native Java + ObjC plugin methods, the `*PigeonParser` converters, the stream handlers, and
  Dart `method_channel_query.dart`'s `snapshots`. → Current by construction. Confirm by undoing the swap and
  diffing against the current source; the residual must be empty **except** the *intended* `documents` omission
  in the two `toPigeonQuerySnapshot` converters and cosmetic auto‑formatter line‑wrapping. (Script in §6.)
- **Copied** from the previous `-a` reference (Step 1 `git checkout`): the new Dart files + the checked‑out
  `query.dart`. These are modeled on the *previous* baseline and can be **stale**. → Confirm by base→base diffing
  each MODEL source; if a model drifted, fold the same change into the copied `*Changes` file.

`dart analyze` is a backstop for **Dart only** (a stale `Pigeon*`/type reference fails analysis). The `e2e-firestore`
jobs compile the Java and ObjC, but a compile can't tell that a mirrored method missed an upstream change. The explicit
diff is the only guard there — don't skip it.

`*Changes` ↔ source map (verify each):

| `*Changes` artifact | derived from | produced by | verify with |
|---|---|---|---|
| Java `querySnapshotChanges` / `queryGetChanges` / `namedQueryGetChanges` | `querySnapshot` / `queryGet` / `namedQueryGet` | mirror | swap‑diff |
| Java `PigeonParser.toPigeonQuerySnapshotChanges` | `toPigeonQuerySnapshot` | mirror (− documents) | swap‑diff |
| Java `QuerySnapshotChangesStreamHandler` | `QuerySnapshotsStreamHandler` | mirror | swap‑diff |
| iOS `querySnapshotChangesApp` / `queryGetChangesApp` / `namedQueryGetChangesApp` | `…App` counterparts | mirror | swap‑diff |
| iOS `FirestorePigeonParser toPigeonQuerySnapshotChanges` | `toPigeonQuerySnapshot` | mirror (− documents) | swap‑diff |
| iOS `FLTQuerySnapshotChangesStreamHandler` | `FLTQuerySnapshotStreamHandler` | mirror | swap‑diff |
| Dart `method_channel_query.snapshotChanges` + `_snapshotChanges` | same‑file `snapshots` + `_snapshots` | mirror | swap‑diff |
| Dart `query.dart snapshotChanges` (abstract + `_Json` + `_WithConverter`) | same‑file `snapshots` | copied (`query.dart` checkout) | base→base drift of `query.dart` |
| Dart `platform_interface_query.snapshotChanges` (abstract) | same‑file `snapshots` | hand‑added | base→base drift of file |
| Dart `query_snapshot_changes.dart` (`QuerySnapshotChanges` / `_Json` / `_WithConverter`) | `query_snapshot.dart` | copied | base→base drift |
| Dart `platform_interface_query_snapshot_changes.dart` (`QuerySnapshotChangesPlatform`) | `platform_interface_query_snapshot.dart` | copied | base→base drift |
| Dart `method_channel_query_snapshot_changes.dart` (`MethodChannelQuerySnapshotChanges`) | `method_channel_query_snapshot.dart` (+ uses `method_channel_document_change.dart`) | copied | base→base drift |
| Pigeon `messages.dart` `InternalQuerySnapshotChanges` | `InternalQuerySnapshot` | hand‑added | structural review |

```bash
# (a) drift check for the COPIED Dart files — did their MODEL sources change between baselines?
for f in cloud_firestore/lib/src/query.dart \
         cloud_firestore/lib/src/query_snapshot.dart \
         cloud_firestore_platform_interface/lib/src/platform_interface/platform_interface_query.dart \
         cloud_firestore_platform_interface/lib/src/platform_interface/platform_interface_query_snapshot.dart \
         cloud_firestore_platform_interface/lib/src/method_channel/method_channel_query_snapshot.dart \
         cloud_firestore_platform_interface/lib/src/method_channel/method_channel_document_change.dart; do
  echo "== $f =="; git --no-pager diff <prev-baseline>..<new-baseline> -- "packages/cloud_firestore/$f"
done
# Any non-empty diff that ISN'T just the Pigeon*->Internal* rename must be folded into the copied *Changes file.
# (b) mirror-faithfulness for the mirror-derived functions: use the verify_mirror snippet in §6.
```
In 4.16.1, only `method_channel_query_snapshot.dart` + `method_channel_document_change.dart` drifted, and both
only by the `Pigeon*`→`Internal*` rename — already reflected (and `dart analyze` would fail on a stale ref).

### Step 3 — `generate_pigeon.sh`: keep the UPSTREAM script; verify + patch (don't port old script edits)
`pigeons/generate_pigeon.sh` is an **upstream** file and the current one already does all custom‑codec
reparenting (Java/iOS/Dart/Windows) + the Windows enum‑collision fix. The old reference's edits were
path/format adaptations already absorbed upstream (and the `newIndex → index` patch was an *upstream*
transform that upstream later dropped — do **not** re‑add it). The feature needs **no new script logic**.

### Step 4 — Do NOT regenerate Pigeon; carry the generated files over by hand
Pigeon is hand‑maintained in this fork (`pigeons/messages.dart` says so). Regenerating replaces hand edits
in the generated files, such as the length‑tolerant `isPartial` decode in `messages.pigeon.dart` that lets
iOS's 2‑field payload decode instead of throwing a `RangeError`. Re‑apply the
`InternalQuerySnapshotChanges` / `isPartial` hunks with the rest of the fork's commits, then check that the
generated files' baseline→head diffstat matches the previous fork's. For 5.1.0 against 4.20.0 both read
6 files, +1084 −194:
```bash
git diff --stat 39b9ef50b6 12d11df6f2 -- ':(glob)packages/cloud_firestore/**/messages.pigeon.dart' ':(glob)packages/cloud_firestore/**/GeneratedAndroidFirebaseFirestore.java' ':(glob)packages/cloud_firestore/**/FirestoreMessages.g.*' ':(glob)packages/cloud_firestore/**/messages.g.*'
git diff --stat fee5385a40 e6fd80d61 -- ':(glob)packages/cloud_firestore/**/messages.pigeon.dart' ':(glob)packages/cloud_firestore/**/GeneratedAndroidFirebaseFirestore.java' ':(glob)packages/cloud_firestore/**/FirestoreMessages.g.*' ':(glob)packages/cloud_firestore/**/messages.g.*'
```

### Step 5 — `dart analyze` gate (workspace still intact)
```bash
dart analyze packages/_flutterfire_internals
dart analyze packages/cloud_firestore/cloud_firestore_platform_interface
dart analyze packages/cloud_firestore/cloud_firestore
```
Must be clean. **Do this BEFORE converting pubspecs** — once deps point to paths, local analysis resolves
siblings from the converted tree, not the workspace.

### Step 6 — Revert the spurious repo‑wide formatting
`generate_pigeon.sh` runs `melos format-ci` (swiftformat + flutter_plugin_tools) across the whole repo,
reformatting unrelated packages. Revert everything that is NOT in our feature/generated set:
```bash
git diff --name-only <prev-baseline> <prev-ref> | grep -v pubspec.yaml | sort -u > /tmp/legit.txt
git status --short | grep -vE '^\?\?|^A ' | awk '{print $NF}' | sort -u > /tmp/changed.txt
comm -23 /tmp/changed.txt /tmp/legit.txt | xargs git checkout HEAD --
```
Sanity‑check the revert list first (group by package; confirm no feature/generated file is in it).

### Step 7 — BOM pubspec conversion → RELATIVE PATHS
**Approach (verified by spike):** relative‑`path:` deps inside a git dependency resolve within the *single*
git checkout the consumer pulls; when every top‑level fork dep points at the same repo+ref, all the shared
siblings (esp. `_flutterfire_internals`) dedupe to one copy. This is better than git‑url‑per‑dep because the
fork pubspecs carry **no `ref:`** — refs live only in charlotte, so version bumps never re‑touch them.

For each fork‑family package: convert every intra‑fork dependency from a hosted constraint to relative
`path:`, and strip `resolution: workspace`. Then remove the whole family (incl. examples) from the root
`pubspec.yaml` `workspace:` list. **Also strip `resolution: workspace` from the family's `example/`
pubspecs** (else a standalone `pub get` errors on the orphaned workspace marker). Leave external deps
(meta, collection, flutter, plugin_platform_interface, web, …) alone. Versions stay unchanged for an initial cut.

Fork‑family set (update per release): `_flutterfire_internals`; and the main/`_platform_interface`/`_web`
packages of: cloud_firestore, firebase_core, firebase_analytics, firebase_app_check,
firebase_app_installations, firebase_auth, firebase_crashlytics (no web), firebase_messaging, firebase_performance.

Use the script in §6. It skips the example apps, so edit these two by hand:
`packages/cloud_firestore/cloud_firestore/example/pubspec.yaml` and `pipeline_example/pubspec.yaml` beside it. Both take
`cloud_firestore` and `firebase_core` from local paths. Otherwise they build the published packages, or don't resolve:
```yaml
  cloud_firestore:
    path: ..
  firebase_core:
    path: ../../../firebase_core/firebase_core
```

Then set the Flutter pins (§1) to the version charlotte uses.

### Step 8 — Verify consumption (no push needed)
```bash
cd packages/cloud_firestore/cloud_firestore && flutter pub get   # standalone, via relative paths
# inspect .dart_tool/package_config.json: _flutterfire_internals must appear exactly once,
# and fork packages must resolve to local relative paths.
```
Then check both examples and run the Dart tests, as **Firestore Dart tests** does on the pull request. From the
repository root, with the pinned Flutter version:
```bash
(
set -euo pipefail   # stop at the first failure, without closing your shell
for app in example pipeline_example; do
  (cd packages/cloud_firestore/cloud_firestore/$app && flutter pub get && flutter pub deps --json |
    jq -r '.packages[] | select(.kind != "root") | select(.name | test("^(_flutterfire_internals|cloud_firestore.*|firebase_.*)$")) | "\(.name) \(.source)"')
done   # every line must end in "path"
for package in _flutterfire_internals cloud_firestore/cloud_firestore_platform_interface cloud_firestore/cloud_firestore; do
  (cd packages/$package && flutter test)
done
)
```
The true end‑to‑end check is charlotte `flutter pub get` against the pushed branch (requires a push).

### Step 9 — charlotte (separate repo, follow‑up)
Point charlotte's refs at the `SwineTech/bom_X.Y.Z-a.N` tag, which must be pushed first; pigflow's
`charlotte/SWINETECH_FIREBASE_FORK.md` §10 Step 3 lists every place. To develop against a local checkout,
see that document's
[Developing against a local FlutterFire checkout](https://github.com/SwineTech-Inc/pigflow/blob/master/charlotte/SWINETECH_FIREBASE_FORK.md#developing-against-a-local-flutterfire-checkout).

---

## 5. Known gotchas / lessons

- **Pigeon‑26 `Pigeon`→`Internal` rename** is mandatory; new class is `InternalQuerySnapshotChanges`.
- **Mirror the upstream direct‑emit pattern**, not the old wrapper + manual‑decode (Step 2b).
- **`generate_pigeon.sh` seds are brittle** → verify they landed (Step 4); don't re‑add the dropped `newIndex→index`.
- **Relative‑path pubspecs dedupe** and kill ref‑churn; git‑url‑per‑dep is the fallback only if dedup ever fails.
- **Pipelines namespace collision (consumer side):** cloud_firestore 4.16.x exports public top‑level names via
  `part` — notably `enum Type` (also `Field`, `Constant`, `Expression`, `Count`, `Sum`, `Ordering`, …). These
  shadow `dart:core` `Type` / app names in any consumer library that imports cloud_firestore and uses the bare
  identifier. The fork can't fix it (parts can't be selectively hidden). Consumer fix:
  `import 'package:cloud_firestore/cloud_firestore.dart' hide Type;` on the affected library. In charlotte the
  only hit was `lib/services/database.dart`.
- **Native code is NOT compile‑verified** by `dart analyze` — only Dart + pub resolution. The `e2e-firestore` jobs
  compile Java and ObjC on the pull request. Nothing compiles the Windows C++. To build the example locally, use a
  throwaway worktree (`git worktree add --detach <folder>`): the steps below overwrite Firebase config files, including an
  untracked `google-services.json`, and leave untracked links in the plugin's `ios/` folder that must not be committed. Run
  `dart ./.github/workflows/scripts/generate-dummy-firebase-configs.dart --firestore-native` from the repository root for
  placeholder Firebase config. For Android, also run `fetch-fork-firestore.sh` first (Step 2b), then `flutter build apk --debug` in the example. For iOS, also run
  `.github/workflows/scripts/link-example-plugin-package-deps.sh packages/cloud_firestore/cloud_firestore/example ios`
  first, then `flutter build ios --no-codesign --simulator --debug`.
- **The fork's library must come from `fork-maven`.** If Gradle can't find the `-a` version of
  `firebase-firestore` when it builds an example, `fetch-fork-firestore.sh` wasn't run or its `VERSION` is old (Step 2b).
- **"Publishable package can't have path/git dependencies"** analyze warnings on converted pubspecs are
  cosmetic for git/path consumption (pub only enforces on `pub publish`, which the fork never does).

## 6. Reusable scripts

**Pubspec conversion (relative paths).** Update `BOM` to the release's fork‑family package names, then:
```python
# convert_pubspecs.py — run from the flutterfire repo root
import os, re
ROOT=os.getcwd(); PKGS=os.path.join(ROOT,"packages")
BOM={ "_flutterfire_internals",
 "cloud_firestore","cloud_firestore_platform_interface","cloud_firestore_web",
 "firebase_core","firebase_core_platform_interface","firebase_core_web",
 "firebase_analytics","firebase_analytics_platform_interface","firebase_analytics_web",
 "firebase_app_check","firebase_app_check_platform_interface","firebase_app_check_web",
 "firebase_app_installations","firebase_app_installations_platform_interface","firebase_app_installations_web",
 "firebase_auth","firebase_auth_platform_interface","firebase_auth_web",
 "firebase_crashlytics","firebase_crashlytics_platform_interface",
 "firebase_messaging","firebase_messaging_platform_interface","firebase_messaging_web",
 "firebase_performance","firebase_performance_platform_interface","firebase_performance_web" }
name_to_dir={}
for dp,_,fs in os.walk(PKGS):
    if any(p in ("example","pipeline_example",".dart_tool","build","test") for p in dp.split(os.sep)): continue
    if "pubspec.yaml" in fs:
        m=re.search(r'^name:\s*(\S+)\s*$', open(os.path.join(dp,"pubspec.yaml")).read(4000), re.M)
        if m and m.group(1) in BOM: name_to_dir[m.group(1)]=dp
for name,d in name_to_dir.items():
    p=os.path.join(d,"pubspec.yaml"); lines=open(p).read().split("\n"); out=[]; i=0; in_deps=False
    while i<len(lines):
        l=lines[i]
        if re.match(r'^[A-Za-z_]',l): in_deps=l.split(":")[0] in ("dependencies","dev_dependencies")
        if re.match(r'^resolution:\s*workspace\s*$',l): i+=1; continue
        m=re.match(r'^(\s{2})([A-Za-z0-9_]+):(.*)$',l)
        if in_deps and m and m.group(2) in BOM and m.group(2)!=name:
            dep=m.group(2); rel=os.path.relpath(name_to_dir[dep],d); j=i+1
            while j<len(lines) and re.match(r'^\s{4,}',lines[j]): j+=1
            out+= [f"  {dep}:", f"    path: {rel}"]; i=j; continue
        out.append(l); i+=1
    open(p,"w").write("\n".join(out))
# also strip 'resolution: workspace' from each family example/, and remove the family dirs from
# the root pubspec.yaml 'workspace:' list (see git history of this branch for the exact edit).
```

**Verify relative‑path dedup before converting the real tree (optional spike):** build a throwaway git repo
mirroring `packages/<group>/<pkg>` with two top‑level packages whose chains both reach `_flutterfire_internals`
via `path:`, then a consumer that git‑pulls both via a `file://` url at one ref; `dart pub get` and confirm
`_flutterfire_internals` appears once in `package_config.json`.

**`*Changes` mirror‑faithfulness (Step 2c).** Confirms each mirror‑derived `*Changes` function is byte‑identical
to its current non‑`*Changes` source after undoing the name/type swap (comments + whitespace ignored). Empty
residual = faithful; the two `toPigeonQuerySnapshot` converters legitimately differ by the `documents` omission.
```python
# verify_mirror.py — run from the flutterfire repo root
import re, difflib, os
REPO=os.getcwd()
def cur(p): return open(os.path.join(REPO,p),errors='replace').read()
def extract(content, sig_re):              # brace-match a Java/ObjC/Dart function from its signature line
    lines=content.split('\n')
    for i,l in enumerate(lines):
        if re.search(sig_re,l):
            buf=[];d=0;started=False
            for j in range(i,len(lines)):
                buf.append(lines[j])
                for ch in lines[j]:
                    if ch=='{':d+=1;started=True
                    elif ch=='}':d-=1
                if started and d==0: return '\n'.join(buf)
    return None
def code(t):                               # strip comments + blank lines, collapse whitespace
    out=[]
    for x in (t or '').split('\n'):
        s=re.sub(r'\s+',' ',x.strip())
        if s and not s.startswith(('//','*','/*','///')): out.append(s)
    return out
def check(changes, nonchanges, repls, label, intended=''):
    norm=changes
    for x,y in repls: norm=norm.replace(x,y)
    diff=[d for d in difflib.unified_diff(code(nonchanges),code(norm),lineterm='',n=0)
          if d[0] in '+-' and not d.startswith(('+++','---'))]
    print(f'{label}: {"IDENTICAL" if not diff else str(len(diff))+" diff line(s)"}'+(f'  (intended: {intended})' if diff and intended else ''))
    for d in diff: print('   ',d)
PJ='packages/cloud_firestore/cloud_firestore/android/src/main/java/io/flutter/plugins/firebase/firestore/FlutterFirebaseFirestorePlugin.java'
# example pair (repeat for queryGet/namedQueryGet, the iOS *App methods, the parsers, and the stream handlers):
pj=cur(PJ)
check(extract(pj,r'void querySnapshotChanges\('), extract(pj,r'void querySnapshot\('),
      [('querySnapshotChanges','querySnapshot'),('QuerySnapshotChangesStreamHandler','QuerySnapshotsStreamHandler'),('"/queryChanges"','"/query"')],
      'Java plugin querySnapshot')
```
For a full run, repeat `check(...)` for every row of the Step 2c table: Java plugin ×3, `PigeonParser`, the
Java + iOS stream handlers, the iOS plugin ×3, `FirestorePigeonParser`, and Dart `method_channel_query`
(the iOS `*App` methods anchor on selectors like `r'querySnapshotChangesApp:'`; the parsers' `documents`
omission shows up as the only intended residual).

## 7. Per‑port checklist
- [ ] `-baseline` and `-a` pushed at the upstream release commit, `-a` made the default branch, work branch from `-a`; `melos bootstrap` OK.
- [ ] New feature files copied; modified files re‑applied; `Pigeon*`→`Internal*` rename done.
- [ ] Native mirrors the upstream direct‑emit path (Step 2b).
- [ ] Every file in §1's pull request checks table carried forward; both macOS links are still symlinks and resolve.
- [ ] AAR and POM published on the matching `firebase-android-sdk` tag; plugin version, both `force` lines and `fetch-fork-firestore.sh` updated together; the script prints `OK` twice (Step 2b).
- [ ] Every `*Changes` artifact verified consistent with its CURRENT non‑`*Changes` source — Java, ObjC **and** Dart (Step 2c).
- [ ] Pigeon **not** regenerated; generated files carried over by hand, diffstat matching the previous fork's (Step 4).
- [ ] `dart analyze` clean on the 3 firestore packages (workspace intact).
- [ ] Spurious repo‑wide formatting reverted.
- [ ] Pubspecs converted to relative paths; `resolution: workspace` stripped (packages + examples); family removed from root workspace.
- [ ] Both Firestore examples use local paths for `cloud_firestore` and `firebase_core`; Flutter pins match charlotte in both workflows (Step 7).
- [ ] Standalone `flutter pub get` dedupes `_flutterfire_internals` to one copy.
- [ ] Every Firebase package in both examples comes from a path, and the three Dart test suites pass (Step 8).
- [ ] No skip markers in commit messages; **Firestore Dart tests** passed on the latest commit before merging (§2).
- [ ] (Follow‑ups) `e2e-firestore` jobs checked; pull request into `-a` (rebase-merge); `-a.N` tag; charlotte ref update; `hide Type` if Pipelines collisions surface.
