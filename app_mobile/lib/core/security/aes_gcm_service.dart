import 'dart:convert';
import 'dart:typed_data';

import 'package:cryptography/cryptography.dart';

class AesGcmResult {
  final SecretKey key;
  final String nonce;
  final String ciphertext;
  final String mac;

  AesGcmResult({
    required this.key,
    required this.nonce,
    required this.ciphertext,
    required this.mac,
  });

  Map<String, String> toJson() {
    return {
      'nonce': nonce,
      'ciphertext': ciphertext,
      'mac': mac,
    };
  }
}

class AesGcmBytesResult {
  final SecretKey key;
  final String nonce;
  final String ciphertext;
  final String mac;

  AesGcmBytesResult({
    required this.key,
    required this.nonce,
    required this.ciphertext,
    required this.mac,
  });
}

class AesGcmStreamChunk {
  final String nonce;
  final String ciphertext;
  final String mac;

  AesGcmStreamChunk({
    required this.nonce,
    required this.ciphertext,
    required this.mac,
  });
}

class AesGcmStreamResult {
  final SecretKey key;
  final List<AesGcmStreamChunk> chunks;

  AesGcmStreamResult({
    required this.key,
    required this.chunks,
  });
}

class AesGcmService {
  AesGcmService._();

  static final AesGcm _algorithm = AesGcm.with256bits();

  static Future<SecretKey> newKey() async {
    return _algorithm.newSecretKey();
  }

  /// Chiffrement d'un texte avec AES-256-GCM.
  static Future<AesGcmResult> encrypt(String plaintext) async {
    final secretKey = await _algorithm.newSecretKey();
    final nonce = _algorithm.newNonce();

    final secretBox = await _algorithm.encrypt(
      utf8.encode(plaintext),
      secretKey: secretKey,
      nonce: nonce,
    );

    return AesGcmResult(
      key: secretKey,
      nonce: base64Encode(secretBox.nonce),
      ciphertext: base64Encode(secretBox.cipherText),
      mac: base64Encode(secretBox.mac.bytes),
    );
  }

  /// Déchiffrement d'un texte.
  static Future<String> decrypt({
    required SecretKey secretKey,
    required String nonce,
    required String ciphertext,
    required String mac,
  }) async {
    final secretBox = SecretBox(
      base64Decode(ciphertext),
      nonce: base64Decode(nonce),
      mac: Mac(base64Decode(mac)),
    );

    final clearBytes = await _algorithm.decrypt(
      secretBox,
      secretKey: secretKey,
    );

    return utf8.decode(clearBytes);
  }

  /// Chiffrement de données binaires : image, fichier, etc.
  static Future<AesGcmBytesResult> encryptBytes(
    List<int> data,
  ) async {
    final secretKey = await _algorithm.newSecretKey();
    final nonce = _algorithm.newNonce();

    final secretBox = await _algorithm.encrypt(
      data,
      secretKey: secretKey,
      nonce: nonce,
    );

    return AesGcmBytesResult(
      key: secretKey,
      nonce: base64Encode(secretBox.nonce),
      ciphertext: base64Encode(secretBox.cipherText),
      mac: base64Encode(secretBox.mac.bytes),
    );
  }

  /// Déchiffrement de données binaires.
  static Future<Uint8List> decryptBytes({
    required SecretKey secretKey,
    required String nonce,
    required String ciphertext,
    required String mac,
  }) async {
    final secretBox = SecretBox(
      base64Decode(ciphertext),
      nonce: base64Decode(nonce),
      mac: Mac(base64Decode(mac)),
    );

    final clearBytes = await _algorithm.decrypt(
      secretBox,
      secretKey: secretKey,
    );

    return Uint8List.fromList(clearBytes);
  }

  /// Chiffre chaque élément reçu dans le flux avec un nonce distinct.
  static Future<AesGcmStreamResult> encryptStream({
    required Stream<List<int>> input,
    required SecretKey secretKey,
  }) async {
    final encryptedChunks = <AesGcmStreamChunk>[];

    await for (final data in input) {
      if (data.isEmpty) continue;

      final nonce = _algorithm.newNonce();

      final secretBox = await _algorithm.encrypt(
        data,
        secretKey: secretKey,
        nonce: nonce,
      );

      encryptedChunks.add(
        AesGcmStreamChunk(
          nonce: base64Encode(secretBox.nonce),
          ciphertext: base64Encode(secretBox.cipherText),
          mac: base64Encode(secretBox.mac.bytes),
        ),
      );
    }

    return AesGcmStreamResult(
      key: secretKey,
      chunks: encryptedChunks,
    );
  }

  /// Déchiffre les éléments du flux dans leur ordre d'origine.
  static Future<Uint8List> decryptStream(
    AesGcmStreamResult encryptedStream,
  ) async {
    final output = <int>[];

    for (final chunk in encryptedStream.chunks) {
      final secretBox = SecretBox(
        base64Decode(chunk.ciphertext),
        nonce: base64Decode(chunk.nonce),
        mac: Mac(base64Decode(chunk.mac)),
      );

      final clearBytes = await _algorithm.decrypt(
        secretBox,
        secretKey: encryptedStream.key,
      );

      output.addAll(clearBytes);
    }

    return Uint8List.fromList(output);
  }
}
