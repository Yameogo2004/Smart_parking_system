import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import '../../../core/security/aes_gcm_service.dart';
import '../../../data/service/security_service.dart';

class SecurityTestScreen extends StatefulWidget {
  const SecurityTestScreen({super.key});

  @override
  State<SecurityTestScreen> createState() => _SecurityTestScreenState();
}

class _SecurityTestScreenState extends State<SecurityTestScreen> {
  final TextEditingController _textController = TextEditingController(
    text: 'Test Smart Parking AES RSA',
  );

  bool _textLoading = false;
  bool _streamLoading = false;
  bool _imageLoading = false;

  String? _textResult;
  String? _streamResult;
  String? _imageResult;

  String? _textError;
  String? _streamError;
  String? _imageError;

  Uint8List? _selectedImage;
  String? _selectedImageName;

  @override
  void dispose() {
    _textController.dispose();
    super.dispose();
  }

  // ---------------------------------------------------------
  // TEST 1 : TEXTE - FLUTTER VERS FLASK
  // ---------------------------------------------------------

  Future<void> _runTextTest() async {
    setState(() {
      _textLoading = true;
      _textResult = null;
      _textError = null;
    });

    try {
      final response = await SecurityService.testEncryptionRoundTrip(
        originalMessage: _textController.text.trim(),
      );

      if (!mounted) return;

      setState(() {
        _textResult = response['message'].toString();
      });
    } catch (e) {
      if (!mounted) return;

      setState(() {
        _textError = e.toString();
      });
    } finally {
      if (mounted) {
        setState(() {
          _textLoading = false;
        });
      }
    }
  }

  // ---------------------------------------------------------
  // TEST 2 : FLUX DE CAPTEURS SIMULE
  // ---------------------------------------------------------

  Future<void> _runStreamTest() async {
    setState(() {
      _streamLoading = true;
      _streamResult = null;
      _streamError = null;
    });

    try {
      // Événements fictifs représentant les capteurs du parking.
      final sensorEvents = [
        {
          'capteur': 'IR_ENTREE',
          'evenement': 'vehicule_detecte',
          'valeur': 1,
        },
        {
          'capteur': 'HX711',
          'evenement': 'poids_detecte',
          'valeur': 1250,
        },
        {
          'capteur': 'IR_PLACE_01',
          'evenement': 'place_occupee',
          'valeur': 1,
        },
        {
          'capteur': 'ELEVATEUR',
          'evenement': 'etage_attribue',
          'valeur': 2,
        },
        {
          'capteur': 'IR_SORTIE',
          'evenement': 'sortie_detectee',
          'valeur': 1,
        },
      ];

      // Chaque événement est converti en données binaires.
      final originalChunks =
          sensorEvents.map((event) => utf8.encode(jsonEncode(event))).toList();

      final originalBytes = originalChunks.expand((chunk) => chunk).toList();

      // Une clé AES commune au flux.
      final streamKey = await AesGcmService.newKey();

      // Simulation du flux de données.
      final inputStream = Stream<List<int>>.fromIterable(
        originalChunks,
      );

      // Chiffrement de chaque événement.
      final encryptedStream = await AesGcmService.encryptStream(
        input: inputStream,
        secretKey: streamKey,
      );

      // Protection de la clé AES avec RSA.
      final encryptedAesKey = await SecurityService.protectAesKey(
        encryptedStream.key,
      );

      // Déchiffrement local pour vérifier l'intégrité.
      final decryptedBytes = await AesGcmService.decryptStream(
        encryptedStream,
      );

      final isIdentical = listEquals(
        originalBytes,
        decryptedBytes,
      );

      if (!isIdentical) {
        throw StateError(
          'Le flux déchiffré ne correspond pas au flux original.',
        );
      }

      if (!mounted) return;

      setState(() {
        _streamResult = 'Flux vérifié avec succès.\n'
            'Événements traités : ${sensorEvents.length}\n'
            'Blocs chiffrés : ${encryptedStream.chunks.length}\n'
            'Taille des données : ${originalBytes.length} octets\n'
            'Clé AES protégée par RSA : ${encryptedAesKey.isNotEmpty ? "Oui" : "Non"}\n'
            'Comparaison original / déchiffré : identique.';
      });
    } catch (e) {
      if (!mounted) return;

      setState(() {
        _streamError = e.toString();
      });
    } finally {
      if (mounted) {
        setState(() {
          _streamLoading = false;
        });
      }
    }
  }

  // ---------------------------------------------------------
  // SELECTION D'UNE IMAGE
  // ---------------------------------------------------------

  Future<void> _pickImage() async {
    try {
      final picker = ImagePicker();

      final pickedFile = await picker.pickImage(
        source: ImageSource.gallery,
      );

      if (pickedFile == null) return;

      final bytes = await pickedFile.readAsBytes();

      // Limite de sécurité : 10 Mo.
      if (bytes.length > 10 * 1024 * 1024) {
        if (!mounted) return;

        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              'Image trop volumineuse. Taille maximale : 10 Mo.',
            ),
          ),
        );
        return;
      }

      if (!mounted) return;

      setState(() {
        _selectedImage = bytes;
        _selectedImageName = pickedFile.name;
        _imageResult = null;
        _imageError = null;
      });
    } catch (e) {
      if (!mounted) return;

      setState(() {
        _imageError = 'Erreur de sélection : $e';
      });
    }
  }

  // ---------------------------------------------------------
  // TEST 3 : CHIFFREMENT D'UNE IMAGE
  // ---------------------------------------------------------

  Future<void> _runImageTest() async {
    if (_selectedImage == null) {
      setState(() {
        _imageError = 'Sélectionne d’abord une image.';
      });
      return;
    }

    setState(() {
      _imageLoading = true;
      _imageResult = null;
      _imageError = null;
    });

    try {
      final originalBytes = _selectedImage!;

      // Chiffrement AES-256-GCM.
      final encryptedData = await AesGcmService.encryptBytes(originalBytes);

      // Protection de la clé AES avec RSA-OAEP-SHA256.
      final encryptedAesKey = await SecurityService.protectAesKey(
        encryptedData.key,
      );

      // Déchiffrement local.
      final decryptedBytes = await AesGcmService.decryptBytes(
        secretKey: encryptedData.key,
        nonce: encryptedData.nonce,
        ciphertext: encryptedData.ciphertext,
        mac: encryptedData.mac,
      );

      final isIdentical = listEquals(
        originalBytes,
        decryptedBytes,
      );

      if (!isIdentical) {
        throw StateError(
          'L’image déchiffrée ne correspond pas à l’originale.',
        );
      }

      if (!mounted) return;

      setState(() {
        _imageResult = 'Image vérifiée avec succès.\n'
            'Fichier : $_selectedImageName\n'
            'Taille originale : ${originalBytes.length} octets\n'
            'Taille chiffrée : ${base64Decode(encryptedData.ciphertext).length} octets\n'
            'Clé AES protégée par RSA : ${encryptedAesKey.isNotEmpty ? "Oui" : "Non"}\n'
            'Comparaison original / déchiffré : identique.';
      });
    } catch (e) {
      if (!mounted) return;

      setState(() {
        _imageError = e.toString();
      });
    } finally {
      if (mounted) {
        setState(() {
          _imageLoading = false;
        });
      }
    }
  }

  // ---------------------------------------------------------
  // AFFICHAGE DES RESULTATS
  // ---------------------------------------------------------

  Widget _resultBox(String? result, String? error) {
    if (result == null && error == null) {
      return const SizedBox.shrink();
    }

    final success = result != null;

    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(top: 14),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: success
            ? Colors.green.withOpacity(0.08)
            : Colors.red.withOpacity(0.08),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(
          color: success ? Colors.green : Colors.red,
        ),
      ),
      child: Text(
        success ? result : error!,
        style: TextStyle(
          color: success ? Colors.green.shade800 : Colors.red,
          fontWeight: FontWeight.w600,
        ),
      ),
    );
  }

  Widget _sectionCard({
    required IconData icon,
    required String title,
    required String description,
    required Widget content,
  }) {
    return Card(
      margin: const EdgeInsets.only(bottom: 20),
      elevation: 2,
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(icon, color: Colors.blue, size: 27),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    title,
                    style: const TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Text(description),
            const SizedBox(height: 18),
            content,
          ],
        ),
      ),
    );
  }

  Widget _actionButton({
    required String label,
    required IconData icon,
    required bool loading,
    required VoidCallback onPressed,
  }) {
    return SizedBox(
      width: double.infinity,
      child: ElevatedButton.icon(
        onPressed: loading ? null : onPressed,
        icon: loading
            ? const SizedBox(
                height: 18,
                width: 18,
                child: CircularProgressIndicator(
                  strokeWidth: 2,
                ),
              )
            : Icon(icon),
        label: Text(
          loading ? 'Test en cours...' : label,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Sécurité AES / RSA'),
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(20),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 650),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Icon(
                  Icons.shield_outlined,
                  size: 65,
                  color: Colors.blue,
                ),
                const SizedBox(height: 12),
                const Text(
                  'Démonstration du chiffrement',
                  textAlign: TextAlign.center,
                  style: TextStyle(
                    fontSize: 23,
                    fontWeight: FontWeight.bold,
                  ),
                ),
                const SizedBox(height: 8),
                const Text(
                  'AES-256-GCM pour les données et '
                  'RSA-OAEP-SHA256 pour protéger les clés AES.',
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: 25),

                // TEST TEXTE
                _sectionCard(
                  icon: Icons.message_outlined,
                  title: '1. Chiffrement d’un texte',
                  description: 'Le texte est chiffré dans Flutter, puis envoyé '
                      'à Flask pour être déchiffré.',
                  content: Column(
                    children: [
                      TextField(
                        controller: _textController,
                        maxLines: 3,
                        decoration: const InputDecoration(
                          labelText: 'Message à chiffrer',
                          border: OutlineInputBorder(),
                        ),
                      ),
                      const SizedBox(height: 14),
                      _actionButton(
                        label: 'Tester le chiffrement du texte',
                        icon: Icons.lock,
                        loading: _textLoading,
                        onPressed: _runTextTest,
                      ),
                      _resultBox(_textResult, _textError),
                    ],
                  ),
                ),

                // TEST FLUX
                _sectionCard(
                  icon: Icons.sensors,
                  title: '2. Chiffrement du flux des capteurs',
                  description:
                      'Simulation de plusieurs événements du parking : '
                      'détection du véhicule, poids, occupation d’une place '
                      'et attribution d’un étage.',
                  content: Column(
                    children: [
                      const Text(
                        'Les événements sont transformés en données '
                        'binaires, chiffrés séparément, puis déchiffrés '
                        'pour vérifier leur intégrité.',
                      ),
                      const SizedBox(height: 14),
                      _actionButton(
                        label: 'Lancer la simulation du flux',
                        icon: Icons.sync_lock,
                        loading: _streamLoading,
                        onPressed: _runStreamTest,
                      ),
                      _resultBox(_streamResult, _streamError),
                    ],
                  ),
                ),

                // TEST IMAGE
                _sectionCard(
                  icon: Icons.image_outlined,
                  title: '3. Chiffrement d’une image',
                  description: 'Sélectionne une image depuis ton ordinateur. '
                      'Elle sera chiffrée puis déchiffrée pour vérifier '
                      'que les octets sont identiques.',
                  content: Column(
                    children: [
                      SizedBox(
                        width: double.infinity,
                        child: OutlinedButton.icon(
                          onPressed: _imageLoading ? null : _pickImage,
                          icon: const Icon(Icons.folder_open),
                          label: const Text('Sélectionner une image'),
                        ),
                      ),
                      if (_selectedImage != null) ...[
                        const SizedBox(height: 12),
                        ClipRRect(
                          borderRadius: BorderRadius.circular(8),
                          child: Image.memory(
                            _selectedImage!,
                            height: 180,
                            fit: BoxFit.contain,
                          ),
                        ),
                        const SizedBox(height: 8),
                        Text(
                          'Fichier : $_selectedImageName',
                          textAlign: TextAlign.center,
                        ),
                        Text(
                          'Taille : ${_selectedImage!.length} octets',
                          textAlign: TextAlign.center,
                        ),
                      ],
                      const SizedBox(height: 14),
                      _actionButton(
                        label: 'Chiffrer et vérifier l’image',
                        icon: Icons.enhanced_encryption,
                        loading: _imageLoading,
                        onPressed: _runImageTest,
                      ),
                      _resultBox(_imageResult, _imageError),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
