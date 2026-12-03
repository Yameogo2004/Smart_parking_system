import 'package:flutter/material.dart';

import '../../../../core/constants/api_constants.dart';
import '../../../../data/service/api_service.dart';

class MyVehiclesScreen extends StatefulWidget {
  const MyVehiclesScreen({super.key});

  @override
  State<MyVehiclesScreen> createState() => _MyVehiclesScreenState();
}

class _MyVehiclesScreenState extends State<MyVehiclesScreen> {
  List<Map<String, dynamic>> _vehicles = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _loadVehicles();
  }

  Future<void> _loadVehicles() async {
    if (mounted) {
      setState(() {
        _loading = true;
        _error = null;
      });
    }

    try {
      final response = await ApiService.get(
        ApiConstants.myVehicles,
        requiresAuth: true,
      );

      if (response is! Map) {
        throw Exception('Réponse du serveur invalide.');
      }

      if (response['success'] != true) {
        throw Exception(
          response['error']?.toString() ??
              'Impossible de charger vos véhicules.',
        );
      }

      final rawVehicles = response['vehicules'];

      final vehicles = rawVehicles is List
          ? rawVehicles
              .whereType<Map>()
              .map((item) => Map<String, dynamic>.from(item))
              .toList()
          : <Map<String, dynamic>>[];

      if (!mounted) return;

      setState(() {
        _vehicles = vehicles;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;

      setState(() {
        _error = e.toString();
        _loading = false;
      });
    }
  }

  Future<void> _showAddVehicleDialog() async {
    final plaqueController = TextEditingController();
    final modelController = TextEditingController();
    String vehicleType = 'Voiture';
    final formKey = GlobalKey<FormState>();

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        bool submitting = false;

        return StatefulBuilder(
          builder: (context, setDialogState) {
            return AlertDialog(
              title: const Text('Ajouter un véhicule'),
              content: Form(
                key: formKey,
                child: SingleChildScrollView(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      TextFormField(
                        controller: plaqueController,
                        textCapitalization: TextCapitalization.characters,
                        decoration: const InputDecoration(
                          labelText: 'Numéro de plaque',
                          prefixIcon: Icon(Icons.confirmation_number_outlined),
                        ),
                        validator: (value) {
                          if (value == null || value.trim().isEmpty) {
                            return 'Saisissez une plaque.';
                          }
                          if (value.trim().length > 20) {
                            return 'Maximum 20 caractères.';
                          }
                          return null;
                        },
                      ),
                      const SizedBox(height: 12),
                      TextFormField(
                        controller: modelController,
                        decoration: const InputDecoration(
                          labelText: 'Modèle du véhicule',
                          prefixIcon: Icon(Icons.directions_car_outlined),
                        ),
                        validator: (value) {
                          if (value != null && value.length > 100) {
                            return 'Maximum 100 caractères.';
                          }
                          return null;
                        },
                      ),
                      const SizedBox(height: 12),
                      DropdownButtonFormField<String>(
                        value: vehicleType,
                        decoration: const InputDecoration(
                          labelText: 'Type de véhicule',
                          prefixIcon: Icon(Icons.category_outlined),
                        ),
                        items: const [
                          DropdownMenuItem(
                            value: 'Voiture',
                            child: Text('Voiture'),
                          ),
                          DropdownMenuItem(
                            value: 'Moto',
                            child: Text('Moto'),
                          ),
                          DropdownMenuItem(
                            value: 'Camion',
                            child: Text('Camion'),
                          ),
                          DropdownMenuItem(
                            value: 'Autre',
                            child: Text('Autre'),
                          ),
                        ],
                        onChanged: (value) {
                          if (value != null) {
                            setDialogState(() {
                              vehicleType = value;
                            });
                          }
                        },
                      ),
                    ],
                  ),
                ),
              ),
              actions: [
                TextButton(
                  onPressed:
                      submitting ? null : () => Navigator.pop(dialogContext),
                  child: const Text('Annuler'),
                ),
                ElevatedButton(
                  onPressed: submitting
                      ? null
                      : () async {
                          if (!formKey.currentState!.validate()) return;

                          setDialogState(() {
                            submitting = true;
                          });

                          try {
                            final response = await ApiService.post(
                              ApiConstants.myVehicles,
                              {
                                'plaque': plaqueController.text.trim(),
                                'modele': modelController.text.trim(),
                                'type': vehicleType,
                              },
                              requiresAuth: true,
                            );

                            if (response is! Map ||
                                response['success'] != true) {
                              throw Exception(
                                response is Map
                                    ? response['error']?.toString() ??
                                        'Ajout impossible.'
                                    : 'Réponse du serveur invalide.',
                              );
                            }

                            if (!dialogContext.mounted) return;

                            Navigator.pop(dialogContext);

                            if (!mounted) return;

                            ScaffoldMessenger.of(context).showSnackBar(
                              const SnackBar(
                                content: Text('Véhicule enregistré.'),
                                backgroundColor: Colors.green,
                              ),
                            );

                            await _loadVehicles();
                          } catch (e) {
                            if (!dialogContext.mounted) return;

                            setDialogState(() {
                              submitting = false;
                            });

                            ScaffoldMessenger.of(dialogContext).showSnackBar(
                              SnackBar(
                                content: Text(
                                  e.toString().replaceFirst('Exception: ', ''),
                                ),
                                backgroundColor: Colors.red,
                              ),
                            );
                          }
                        },
                  child: submitting
                      ? const SizedBox(
                          height: 18,
                          width: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Text('Enregistrer'),
                ),
              ],
            );
          },
        );
      },
    );

    plaqueController.dispose();
    modelController.dispose();
  }

  Widget _buildVehicleCard(Map<String, dynamic> vehicle) {
    final plaque = vehicle['plaque']?.toString() ?? 'Plaque inconnue';
    final model = vehicle['modele']?.toString() ?? 'Modèle non renseigné';
    final type = vehicle['type']?.toString() ?? 'Type non renseigné';
    final suspect =
        vehicle['suspect'] == true || vehicle['suspect']?.toString() == '1';
    final parked =
        vehicle['est_gare'] == true || vehicle['est_gare']?.toString() == '1';

    final status = suspect
        ? 'Véhicule signalé'
        : parked
            ? 'Actuellement stationné'
            : 'Non stationné';

    final statusColor = suspect
        ? Colors.red
        : parked
            ? Colors.green
            : Colors.blueGrey;

    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Row(
          children: [
            Container(
              width: 52,
              height: 52,
              decoration: BoxDecoration(
                color: Colors.blue.withValues(alpha: 0.10),
                borderRadius: BorderRadius.circular(12),
              ),
              child: const Icon(
                Icons.directions_car,
                size: 30,
                color: Colors.blue,
              ),
            ),
            const SizedBox(width: 14),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    plaque,
                    style: const TextStyle(
                      fontSize: 17,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text('$model • $type'),
                  const SizedBox(height: 7),
                  Row(
                    children: [
                      Icon(Icons.circle, size: 9, color: statusColor),
                      const SizedBox(width: 6),
                      Flexible(
                        child: Text(
                          status,
                          style: TextStyle(
                            color: statusColor,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Mes véhicules'),
        actions: [
          IconButton(
            tooltip: 'Actualiser',
            onPressed: _loadVehicles,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _showAddVehicleDialog,
        icon: const Icon(Icons.add),
        label: const Text('Ajouter'),
      ),
      body: RefreshIndicator(
        onRefresh: _loadVehicles,
        child: _loading
            ? const Center(child: CircularProgressIndicator())
            : _error != null
                ? ListView(
                    physics: const AlwaysScrollableScrollPhysics(),
                    children: [
                      const SizedBox(height: 100),
                      const Icon(
                        Icons.error_outline,
                        size: 50,
                        color: Colors.red,
                      ),
                      const SizedBox(height: 12),
                      Center(
                        child: Padding(
                          padding: const EdgeInsets.all(16),
                          child: Text(
                            _error!,
                            textAlign: TextAlign.center,
                          ),
                        ),
                      ),
                      Center(
                        child: ElevatedButton.icon(
                          onPressed: _loadVehicles,
                          icon: const Icon(Icons.refresh),
                          label: const Text('Réessayer'),
                        ),
                      ),
                    ],
                  )
                : _vehicles.isEmpty
                    ? ListView(
                        physics: const AlwaysScrollableScrollPhysics(),
                        children: const [
                          SizedBox(height: 110),
                          Icon(
                            Icons.directions_car_outlined,
                            size: 65,
                            color: Colors.grey,
                          ),
                          SizedBox(height: 16),
                          Center(
                            child: Text(
                              'Vous n’avez pas encore de véhicule.',
                              textAlign: TextAlign.center,
                            ),
                          ),
                          SizedBox(height: 8),
                          Center(
                            child: Text(
                              'Utilisez le bouton Ajouter pour commencer.',
                              textAlign: TextAlign.center,
                            ),
                          ),
                        ],
                      )
                    : ListView(
                        padding: const EdgeInsets.fromLTRB(16, 16, 16, 90),
                        physics: const AlwaysScrollableScrollPhysics(),
                        children: [
                          Text(
                            '${_vehicles.length} véhicule(s) enregistré(s)',
                            style: Theme.of(context).textTheme.titleMedium,
                          ),
                          const SizedBox(height: 14),
                          ..._vehicles.map(_buildVehicleCard),
                        ],
                      ),
      ),
    );
  }
}
