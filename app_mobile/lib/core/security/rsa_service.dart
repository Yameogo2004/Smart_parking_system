import 'dart:convert';
import 'dart:typed_data';

import 'package:pointycastle/export.dart';
import 'package:cryptography/cryptography.dart';

class RsaService {
  RsaService._();

  /// Convertit une chaîne hexadécimale en BigInt.
  static BigInt _hexToBigInt(String hex) {
    final normalized = hex.replaceAll(RegExp(r'[^0-9a-fA-F]'), '');

    if (normalized.isEmpty) {
      throw const FormatException('Valeur RSA hexadécimale invalide.');
    }

    return BigInt.parse('0x$normalized');
  }

  /// Reconstruit une clé publique RSA à partir de n et e.
  static RSAPublicKey parsePublicKey({
    required String modulusHex,
    required String exponentHex,
  }) {
    final modulus = _hexToBigInt(modulusHex);
    final exponent = _hexToBigInt(exponentHex);

    if (modulus.bitLength < 2048) {
      throw ArgumentError('La clé RSA doit avoir au moins 2048 bits.');
    }

    return RSAPublicKey(modulus, exponent);
  }

  /// Chiffre une clé AES avec RSA-OAEP-SHA256.
  static String encryptAesKey({
    required Uint8List aesKey,
    required RSAPublicKey publicKey,
  }) {
    if (aesKey.length != 32) {
      throw ArgumentError('La clé AES-256 doit contenir 32 octets.');
    }

    final cipher = OAEPEncoding.withSHA256(RSAEngine());

    cipher.init(
      true,
      PublicKeyParameter<RSAPublicKey>(publicKey),
    );

    final encryptedKey = cipher.process(aesKey);

    return base64Encode(encryptedKey);
  }

  /// Extrait les octets d'une clé secrète AES.
  static Future<Uint8List> extractAesKeyBytes(SecretKey key) async {
    return Uint8List.fromList(await key.extractBytes());
  }
}
