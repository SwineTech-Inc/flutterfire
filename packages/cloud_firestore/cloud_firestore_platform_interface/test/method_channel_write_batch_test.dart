// Copyright 2026, the Chromium project authors.  Please see the AUTHORS file
// for details. All rights reserved. Use of this source code is governed by a
// BSD-style license that can be found in the LICENSE file.

// SwineTech: pins the fork's `getBatchData()` returning a detached copy, so
// callers cannot change what `commit()` sends.

import 'package:cloud_firestore_platform_interface/cloud_firestore_platform_interface.dart';
import 'package:cloud_firestore_platform_interface/src/method_channel/method_channel_write_batch.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mockito/mockito.dart';

import 'pigeon/test_api.dart';

class _FakeFirebaseFirestoreHostApi extends Mock
    implements TestFirebaseFirestoreHostApi {
  List<InternalTransactionCommand?>? committedWrites;

  @override
  Future<void> writeBatchCommit(
    FirestorePigeonFirebaseApp app,
    List<InternalTransactionCommand?> writes,
  ) async {
    committedWrites = writes;
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late _FakeFirebaseFirestoreHostApi hostApi;
  late MethodChannelWriteBatch batch;

  setUp(() {
    hostApi = _FakeFirebaseFirestoreHostApi();
    TestFirebaseFirestoreHostApi.setUp(hostApi);
    batch = MethodChannelWriteBatch(
      FirestorePigeonFirebaseApp(
        appName: 'test',
        settings: InternalFirebaseSettings(ignoreUndefinedProperties: false),
        databaseURL: '(default)',
      ),
    );
  });

  tearDown(() {
    TestFirebaseFirestoreHostApi.setUp(null);
  });

  test('getBatchData() cannot add or remove writes', () async {
    batch.set('a/1', {'n': 1});

    batch.getBatchData().clear();
    await batch.commit();

    expect(hostApi.committedWrites, hasLength(1));
    expect(hostApi.committedWrites!.single!.path, 'a/1');
  });

  test('getBatchData() copies commands and nested data', () async {
    batch.set('a/1', {
      'm': {'n': 1},
      'l': [1],
    });

    final copy = batch.getBatchData().single;
    copy.path = 'a/2';
    (copy.data!['m']! as Map)['n'] = 2;
    (copy.data!['l']! as List).add(2);
    await batch.commit();

    final write = hostApi.committedWrites!.single!;
    expect(write.path, 'a/1');
    expect(write.data, {
      'm': {'n': 1},
      'l': [1],
    });
  });

  test('getBatchData() copies merge fields', () {
    // Not a const literal, which could not be changed even without the copy.
    final components = ['n'];
    batch.set(
      'a/1',
      {'n': 1},
      SetOptions(mergeFields: [FieldPath(components)]),
    );

    final mergeFields = batch.getBatchData().single.option!.mergeFields!;
    mergeFields[0]![0] = 'changed';
    mergeFields.clear();

    expect(batch.getBatchData().single.option!.mergeFields, [
      ['n'],
    ]);
  });

  test('getBatchData() returns deletes', () {
    batch.delete('a/1');

    final command = batch.getBatchData().single;
    expect(command.type, InternalTransactionType.deleteType);
    expect(command.path, 'a/1');
    expect(command.data, isNull);
    expect(command.option, isNull);
  });
}
