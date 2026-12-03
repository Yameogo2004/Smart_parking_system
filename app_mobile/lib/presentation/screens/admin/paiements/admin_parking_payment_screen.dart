import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../../core/routing/route_names.dart';
import '../../../../core/theme/text_styles.dart';
import '../../../../providers/admin_providers.dart';
import '../../../widgets/layout/admin_shell.dart';
import '../../../widgets/status/status_badge.dart';
import '../../../widgets/table/app_data_table.dart';

class AdminParkingPaymentsScreen extends StatefulWidget {
  const AdminParkingPaymentsScreen({super.key});

  @override
  State<AdminParkingPaymentsScreen> createState() =>
      _AdminParkingPaymentsScreenState();
}

class _AdminParkingPaymentsScreenState
    extends State<AdminParkingPaymentsScreen> {
  final Set<int> _confirmingPayments = {};

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      context.read<AdminProvider>().loadParkingPayments();
    });
  }

  Future<void> _confirmPayment(int paymentId) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Confirmer le paiement'),
        content: Text(
          'Confirmer la réception en espèces du paiement #$paymentId ?',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: const Text('Confirmer'),
          ),
        ],
      ),
    );

    if (confirmed != true || !mounted) return;

    setState(() => _confirmingPayments.add(paymentId));

    final success = await context
        .read<AdminProvider>()
        .confirmParkingPayment(paymentId: paymentId);

    if (!mounted) return;

    setState(() => _confirmingPayments.remove(paymentId));

    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          success
              ? 'Paiement #$paymentId confirmé avec succès.'
              : 'Échec de la confirmation du paiement #$paymentId.',
        ),
        backgroundColor: success ? Colors.green : Colors.red,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Consumer<AdminProvider>(
      builder: (context, provider, _) {
        final payments = provider.parkingPayments;

        return AdminShell(
          currentRoute: RouteNames.adminParkingPayments,
          title: 'Parking Payments',
          subtitle: 'Transactions liées au stationnement classique.',
          onRefresh: provider.loadParkingPayments,
          body: AppDataTable(
            emptyLabel: 'Aucun paiement parking trouvé.',
            columns: const [
              AppDataTableColumn(label: 'Référence', flex: 2),
              AppDataTableColumn(label: 'Montant', flex: 2),
              AppDataTableColumn(label: 'Type', flex: 2),
              AppDataTableColumn(label: 'Statut', flex: 2),
              AppDataTableColumn(label: 'Action', flex: 2),
            ],
            rows: payments.map((payment) {
              final isCash = payment.paymentMethod?.toLowerCase() == 'cash';
              final isPending = payment.statut.toLowerCase() == 'pending';
              final isConfirming = _confirmingPayments.contains(payment.id);

              return AppDataTableRowData(
                cells: [
                  AppDataTableCell(
                    flex: 2,
                    child: Text(
                      '#${payment.id}',
                      style: AppTextStyles.titleMedium,
                    ),
                  ),
                  AppDataTableCell(
                    flex: 2,
                    child: Text(
                      '${payment.montant.toStringAsFixed(2)} MAD',
                    ),
                  ),
                  AppDataTableCell(
                    flex: 2,
                    child: Text(isCash ? 'Espèces' : 'Parking'),
                  ),
                  AppDataTableCell(
                    flex: 2,
                    child: StatusBadge(
                      label: payment.statut,
                      variant: _variant(payment.statut),
                    ),
                  ),
                  AppDataTableCell(
                    flex: 2,
                    child: isCash && isPending
                        ? FilledButton(
                            onPressed: isConfirming
                                ? null
                                : () => _confirmPayment(payment.id),
                            child: isConfirming
                                ? const SizedBox(
                                    width: 16,
                                    height: 16,
                                    child: CircularProgressIndicator(
                                      strokeWidth: 2,
                                    ),
                                  )
                                : const Text('Confirmer'),
                          )
                        : const Text('—'),
                  ),
                ],
              );
            }).toList(),
          ),
        );
      },
    );
  }

  StatusBadgeVariant _variant(String status) {
    switch (status.toLowerCase()) {
      case 'paid':
      case 'success':
      case 'completed':
        return StatusBadgeVariant.success;
      case 'pending':
        return StatusBadgeVariant.warning;
      case 'failed':
      case 'error':
        return StatusBadgeVariant.danger;
      default:
        return StatusBadgeVariant.info;
    }
  }
}
