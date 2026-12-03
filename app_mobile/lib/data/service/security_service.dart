import 'package:cryptography/cryptography.dart';

import '../../core/constants/api_constants.dart';
import '../../core/security/aes_gcm_service.dart';
import '../../core/security/rsa_service.dart';
import 'api_service.dart';
import 'package:pointycastle/export.dart';

class SecurityService {
  SecurityService._();

  /// Récupère la clé publique RSA du serveur Flask.
  static Future<RSAPublicKey> getServerPublicKey() async {
    final keyResponse = await ApiService.get(
      ApiConstants.securityPublicKey,
    );

    if (keyResponse is! Map ||
        keyResponse['success'] != true ||
        keyResponse['public_key'] is! Map) {
      throw StateError(
        'Impossible de récupérer la clé publique RSA.',
      );
    }

    final publicKeyData = keyResponse['public_key'] as Map;

    final modulus = publicKeyData['n'];
    final exponent = publicKeyData['e'];

    if (modulus is! String || exponent is! String) {
      throw StateError(
        'Paramètres de la clé publique RSA invalides.',
      );
    }

    return RsaService.parsePublicKey(
      modulusHex: modulus,
      exponentHex: exponent,
    );
  }

  /// Protège une clé AES avec RSA-OAEP-SHA256.
  static Future<String> protectAesKey(SecretKey key) async {
    final publicKey = await getServerPublicKey();

    final aesKeyBytes = await RsaService.extractAesKeyBytes(key);

    return RsaService.encryptAesKey(
      aesKey: aesKeyBytes,
      publicKey: publicKey,
    );
  }

  /// Teste le chiffrement Flutter et le déchiffrement Flask.
  static Future<Map<String, dynamic>> testEncryptionRoundTrip({
    String originalMessage = 'Test Smart Parking AES RSA',
  }) async {
    if (originalMessage.trim().isEmpty) {
      throw ArgumentError('Le message ne peut pas être vide.');
    }

    final publicKey = await getServerPublicKey();

    // Chiffrement du message avec AES-256-GCM.
    final encryptedData = await AesGcmService.encrypt(
      originalMessage,
    );

    // Protection de la clé AES avec RSA.
    final aesKeyBytes = await RsaService.extractAesKeyBytes(
      encryptedData.key,
    );

    final encryptedAesKey = RsaService.encryptAesKey(
      aesKey: aesKeyBytes,
      publicKey: publicKey,
    );

    // Paquet envoyé à Flask.
    final payload = {
      'encrypted_key': encryptedAesKey,
      'nonce': encryptedData.nonce,
      'ciphertext': encryptedData.ciphertext,
      'mac': encryptedData.mac,
    };

    final response = await ApiService.post(
      ApiConstants.securityDecryptTest,
      payload,
    );

    if (response is! Map || response['success'] != true) {
      throw StateError(
        'Le serveur a refusé le message chiffré.',
      );
    }

    final decryptedMessage = response['decrypted_data'];

    if (decryptedMessage != originalMessage) {
      throw StateError(
        'Échec : le message déchiffré ne correspond pas au message original.',
      );
    }

    return {
      'success': true,
      'message':
          'AES-256-GCM et RSA-OAEP-SHA256 vérifiés entre Flutter et Flask.',
      'original': originalMessage,
      'decrypted': decryptedMessage,
    };
  }
}
