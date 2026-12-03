import 'dart:async';
import 'dart:convert';

import 'package:cryptography/cryptography.dart';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../constants/api_constants.dart';
import '../errors/app_exception.dart';
import '../errors/error_messages.dart';
import '../security/aes_gcm_service.dart';
import '../../data/service/security_service.dart';
import 'auth_interceptor.dart';
import 'network_info.dart';

class ApiClient {
  final http.Client client;
  final NetworkInfo networkInfo;
  final AuthInterceptor authInterceptor;

  ApiClient({
    required this.client,
    required this.networkInfo,
    required this.authInterceptor,
  });

  Future<dynamic> get(
    String endpoint, {
    bool requiresAuth = false,
    Map<String, String>? headers,
  }) {
    return _sendRequest(
      method: _HttpMethod.get,
      endpoint: endpoint,
      requiresAuth: requiresAuth,
      headers: headers,
    );
  }

  Future<dynamic> post(
    String endpoint, {
    Map<String, dynamic>? body,
    bool requiresAuth = false,
    Map<String, String>? headers,
  }) {
    return _sendRequest(
      method: _HttpMethod.post,
      endpoint: endpoint,
      body: body,
      requiresAuth: requiresAuth,
      headers: headers,
    );
  }

  Future<dynamic> put(
    String endpoint, {
    Map<String, dynamic>? body,
    bool requiresAuth = true,
    Map<String, String>? headers,
  }) {
    return _sendRequest(
      method: _HttpMethod.put,
      endpoint: endpoint,
      body: body,
      requiresAuth: requiresAuth,
      headers: headers,
    );
  }

  Future<dynamic> delete(
    String endpoint, {
    Map<String, dynamic>? body,
    bool requiresAuth = true,
    Map<String, String>? headers,
  }) {
    return _sendRequest(
      method: _HttpMethod.delete,
      endpoint: endpoint,
      body: body,
      requiresAuth: requiresAuth,
      headers: headers,
    );
  }

  // Routes dont les échanges doivent être chiffrés.
  bool _requiresEncryption(Uri uri, _HttpMethod method) {
    final path = uri.path;
    final httpMethod = method.name.toUpperCase();

    const secureRoutes = {
      'POST /api/auth/login',
      'POST /api/auth/register',
      'POST /api/admin/users',
      'POST /api/reservation',
      'POST /api/payment/process',
      'POST /api/mes-vehicules',
    };

    if (secureRoutes.contains('$httpMethod $path')) {
      return true;
    }

    if (httpMethod == 'POST' &&
        path.startsWith('/api/reservation/') &&
        path.endsWith('/annuler')) {
      return true;
    }

    if (httpMethod == 'PUT' &&
        path.startsWith('/api/admin/alertes/') &&
        path.endsWith('/resoudre')) {
      return true;
    }

    if (httpMethod == 'PUT' &&
        path.startsWith('/api/admin/paiements/') &&
        path.endsWith('/confirmer')) {
      return true;
    }
    return false;
  }

  // Déchiffre la réponse AES-GCM reçue de Flask.
  Future<http.Response> _decryptResponse(
    http.Response response,
    SecretKey aesKey,
  ) async {
    if (response.body.isEmpty) {
      return response;
    }

    dynamic decoded;

    try {
      decoded = jsonDecode(response.body);
    } catch (_) {
      if (response.statusCode >= 400) {
        return response;
      }
      throw const FormatException(
        'Réponse chiffrée du serveur invalide.',
      );
    }

    if (decoded is! Map || decoded['encrypted'] != true) {
      // Les erreurs de déchiffrement Flask sont retournées en clair.
      if (response.statusCode >= 400) {
        return response;
      }

      throw const FormatException(
        'La réponse du serveur ne contient pas une enveloppe chiffrée.',
      );
    }

    final nonce = decoded['nonce'];
    final ciphertext = decoded['ciphertext'];
    final mac = decoded['mac'];

    if (nonce is! String || ciphertext is! String || mac is! String) {
      throw const FormatException(
        'Champs de réponse AES-GCM manquants.',
      );
    }

    final plaintext = await AesGcmService.decrypt(
      secretKey: aesKey,
      nonce: nonce,
      ciphertext: ciphertext,
      mac: mac,
    );
    debugPrint(
      '[SECURITE] Reponse dechiffree avec succes (AES-256-GCM).',
    );

    return http.Response(
      plaintext,
      response.statusCode,
      headers: response.headers,
      request: response.request,
      isRedirect: response.isRedirect,
      persistentConnection: response.persistentConnection,
      reasonPhrase: response.reasonPhrase,
    );
  }

  Future<dynamic> _sendRequest({
    required _HttpMethod method,
    required String endpoint,
    Map<String, dynamic>? body,
    bool requiresAuth = false,
    Map<String, String>? headers,
  }) async {
    if (!kIsWeb) {
      final isConnected = await networkInfo.isConnected;

      if (!isConnected) {
        throw const NetworkException(
          ErrorMessages.networkError,
        );
      }
    }

    final uri = Uri.parse('${ApiConstants.baseUrl}$endpoint');

    final mergedHeaders = await authInterceptor.buildHeaders(
      requiresAuth: requiresAuth,
      extraHeaders: headers,
    );

    try {
      final shouldEncrypt = _requiresEncryption(uri, method);

      Map<String, dynamic>? requestBody = body;
      SecretKey? responseAesKey;

      if (shouldEncrypt) {
        // 1. Chiffrement du JSON avec une nouvelle clé AES-256.
        final encrypted = await AesGcmService.encrypt(
          jsonEncode(body ?? <String, dynamic>{}),
        );

        responseAesKey = encrypted.key;

        // 2. Protection de la clé AES avec la clé publique RSA Flask.
        final encryptedAesKey =
            await SecurityService.protectAesKey(encrypted.key);

        // 3. Construction de l'enveloppe attendue par Flask.
        requestBody = {
          'encrypted_key': encryptedAesKey,
          'nonce': encrypted.nonce,
          'ciphertext': encrypted.ciphertext,
          'mac': encrypted.mac,
        };
      }

      debugPrint('================ API REQUEST ================');
      debugPrint('METHOD: ${method.name.toUpperCase()}');
      debugPrint('URL: $uri');
      debugPrint(
          'ENCRYPTION: ${shouldEncrypt ? 'AES-256-GCM + RSA-OAEP-SHA256' : 'Non'}');
      debugPrint('REQUIRES AUTH: $requiresAuth');

      late final http.Response response;

      final encodedBody = requestBody != null ? jsonEncode(requestBody) : null;

      switch (method) {
        case _HttpMethod.get:
          response = await client
              .get(uri, headers: mergedHeaders)
              .timeout(ApiConstants.receiveTimeout);
          break;

        case _HttpMethod.post:
          response = await client
              .post(
                uri,
                headers: mergedHeaders,
                body: encodedBody,
              )
              .timeout(ApiConstants.receiveTimeout);
          break;

        case _HttpMethod.put:
          response = await client
              .put(
                uri,
                headers: mergedHeaders,
                body: encodedBody,
              )
              .timeout(ApiConstants.receiveTimeout);
          break;

        case _HttpMethod.delete:
          response = await client
              .delete(
                uri,
                headers: mergedHeaders,
                body: encodedBody,
              )
              .timeout(ApiConstants.receiveTimeout);
          break;
      }

      debugPrint('================ API RESPONSE ================');
      debugPrint('STATUS: ${response.statusCode}');

      // 4. Déchiffrement de la réponse avec la même clé AES.
      http.Response finalResponse = response;

      if (responseAesKey != null) {
        finalResponse = await _decryptResponse(
          response,
          responseAesKey,
        );
      }

      return _handleResponse(finalResponse);
    } on TimeoutException {
      throw const NetworkException(
        ErrorMessages.timeoutError,
        code: 'timeout',
        statusCode: 408,
      );
    } on http.ClientException catch (e) {
      debugPrint('HTTP CLIENT EXCEPTION: ${e.message}');

      throw NetworkException(
        e.message,
        code: 'client_exception',
      );
    } on FormatException catch (e) {
      debugPrint('FORMAT EXCEPTION: $e');

      throw const ServerException(
        'Réponse serveur invalide.',
        code: 'invalid_json',
      );
    } on AppException {
      rethrow;
    } catch (e, stackTrace) {
      debugPrint('API ERROR: $e');
      debugPrint(stackTrace.toString());

      throw UnknownException(
        e.toString(),
        code: 'unknown_error',
      );
    }
  }

  dynamic _handleResponse(http.Response response) {
    final statusCode = response.statusCode;
    final body = response.body;

    dynamic decodedBody;

    if (body.isNotEmpty) {
      try {
        decodedBody = jsonDecode(body);
      } catch (_) {
        decodedBody = body;
      }
    }

    if (statusCode >= 200 && statusCode < 300) {
      return decodedBody;
    }

    final fallbackMessage = _extractMessage(decodedBody);

    switch (statusCode) {
      case 400:
        throw ValidationException(
          ErrorMessages.fromStatusCode(
            statusCode,
            fallbackMessage: fallbackMessage,
          ),
          code: 'bad_request',
          statusCode: statusCode,
        );

      case 401:
        throw AuthException(
          ErrorMessages.fromStatusCode(
            statusCode,
            fallbackMessage: fallbackMessage,
          ),
          code: 'unauthorized',
          statusCode: statusCode,
        );

      case 403:
        throw ForbiddenException(
          ErrorMessages.fromStatusCode(
            statusCode,
            fallbackMessage: fallbackMessage,
          ),
          code: 'forbidden',
          statusCode: statusCode,
        );

      case 404:
        throw NotFoundException(
          ErrorMessages.fromStatusCode(
            statusCode,
            fallbackMessage: fallbackMessage,
          ),
          code: 'not_found',
          statusCode: statusCode,
        );

      case 500:
      case 502:
      case 503:
      case 504:
        throw ServerException(
          ErrorMessages.fromStatusCode(
            statusCode,
            fallbackMessage: fallbackMessage,
          ),
          code: 'server_error',
          statusCode: statusCode,
        );

      default:
        throw UnknownException(
          ErrorMessages.fromStatusCode(
            statusCode,
            fallbackMessage: fallbackMessage,
          ),
          code: 'unknown_http_error',
          statusCode: statusCode,
        );
    }
  }

  String? _extractMessage(dynamic decodedBody) {
    if (decodedBody == null) return null;

    if (decodedBody is Map<String, dynamic>) {
      if (decodedBody['message'] is String &&
          (decodedBody['message'] as String).trim().isNotEmpty) {
        return decodedBody['message'] as String;
      }

      if (decodedBody['error'] is String &&
          (decodedBody['error'] as String).trim().isNotEmpty) {
        return decodedBody['error'] as String;
      }
    }

    if (decodedBody is String && decodedBody.trim().isNotEmpty) {
      return decodedBody;
    }

    return null;
  }
}

enum _HttpMethod {
  get,
  post,
  put,
  delete,
}
