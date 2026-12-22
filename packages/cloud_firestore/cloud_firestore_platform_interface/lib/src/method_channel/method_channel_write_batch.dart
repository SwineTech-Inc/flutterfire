// ignore_for_file: require_trailing_commas
// Copyright 2018, the Chromium project authors.  Please see the AUTHORS file
// for details. All rights reserved. Use of this source code is governed by a
// BSD-style license that can be found in the LICENSE file.

import 'dart:async';
import 'dart:typed_data';

import 'package:cloud_firestore_platform_interface/cloud_firestore_platform_interface.dart';

import 'method_channel_firestore.dart';
import 'utils/exception.dart';

/// An implementation of [WriteBatchPlatform] that uses [MethodChannel] to
/// communicate with Firebase plugins.
///
/// Operations done on a [MethodChannelWriteBatch] do not take effect until you [commit].
///
/// Once committed, no further operations can be performed on the [MethodChannelWriteBatch],
/// nor can it be committed again.
class MethodChannelWriteBatch extends WriteBatchPlatform {
  /// Create an instance of [MethodChannelWriteBatch]
  MethodChannelWriteBatch(this.pigeonApp) : super();

  final FirestorePigeonFirebaseApp pigeonApp;

  /// Keeps track of all batch writes in order.
  List<InternalTransactionCommand> _writes = [];

  /// The committed state of this batch.
  ///
  /// Once a batch has been committed, a [StateError] will
  /// be thrown if the batch is modified after.
  bool _committed = false;

  @override
  Future<void> commit() async {
    _assertNotCommitted();
    _committed = true;

    if (_writes.isEmpty) {
      return;
    }

    try {
      await MethodChannelFirebaseFirestore.pigeonChannel
          .writeBatchCommit(pigeonApp, _writes);
    } catch (e, stack) {
      // set _committed to false so that we can try again if desired.
      _committed = false;

      convertPlatformException(e, stack);
    }
  }

  @override
  void delete(String documentPath) {
    _assertNotCommitted();
    _writes.add(InternalTransactionCommand(
      path: documentPath,
      type: InternalTransactionType.deleteType,
    ));
  }

  @override
  void set(String documentPath, Map<String, dynamic> data,
      [SetOptions? options]) {
    _assertNotCommitted();
    _writes.add(InternalTransactionCommand(
      path: documentPath,
      type: InternalTransactionType.set,
      data: data,
      option: InternalDocumentOption(
        merge: options?.merge,
        mergeFields: options?.mergeFields?.map((e) => e.components).toList(),
      ),
    ));
  }

  @override
  void update(
    String documentPath,
    Map<FieldPath, dynamic> data,
  ) {
    _assertNotCommitted();
    _writes.add(InternalTransactionCommand(
      path: documentPath,
      type: InternalTransactionType.update,
      data: data,
    ));
  }

  /// Ensures that once a batch has been committed, it can not be modified again.
  void _assertNotCommitted() {
    if (_committed) {
      throw StateError(
          'This batch has already been committed and can no longer be changed.');
    }
  }

  @override
  void removeFromBatch(String documentPath) {
    _assertNotCommitted();
    _writes.removeWhere((element) => element.path.compareTo(documentPath) == 0);
  }

  // Used for debugging/crashlytics purposes
  @override
  List<InternalTransactionCommand> getBatchData() {
    // SwineTech: copies the commands, maps and lists, so changing them does not
    // change what [commit] sends. Values inside them, such as a [Blob] or a
    // [FieldPath] key, are still shared.
    return _writes.map((write) {
      final option = write.option;
      return InternalTransactionCommand(
        type: write.type,
        path: write.path,
        data: _copyValue(write.data) as Map<Object?, Object?>?,
        option: option == null
            ? null
            : InternalDocumentOption(
                merge: option.merge,
                mergeFields:
                    option.mergeFields?.map((e) => e?.toList()).toList(),
              ),
      );
    }).toList();
  }
}

/// SwineTech: copies nested maps and lists for
/// [MethodChannelWriteBatch.getBatchData]. Other values are returned as is,
/// including [TypedData], because [Uint8List] is also a [List].
Object? _copyValue(Object? value) {
  if (value is TypedData) return value;
  if (value is Map) {
    return <Object?, Object?>{
      for (final entry in value.entries) entry.key: _copyValue(entry.value),
    };
  }
  if (value is List) {
    return <Object?>[for (final item in value) _copyValue(item)];
  }
  return value;
}
