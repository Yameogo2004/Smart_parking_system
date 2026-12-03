import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../../core/constants/app_colors.dart';
import '../../../../core/constants/app_radius.dart';
import '../../../../core/constants/app_spacing.dart';
import '../../../../core/routing/route_names.dart';
import '../../../../core/theme/text_styles.dart';
import '../../../../data/models/payment.dart';
import '../../../../providers/admin_providers.dart';
import '../../../widgets/layout/dashboard_shell.dart';
import '../../../widgets/status/status_badge.dart';

class AdminPaiementsScreen extends StatefulWidget {
  const AdminPaiementsScreen({super.key});

  @override
  State<AdminPaiementsScreen> createState() => _AdminPaiementsScreenState();
}

class _AdminPaiementsScreenState extends State<AdminPaiementsScreen>
    with SingleTickerProviderStateMixin {
  late TabController _tabController;

  Timer? _autoRefreshTimer;

  @override
  void initState() {
    super.initState();
    _tabController = TabController(length: 2, vsync: this);

    WidgetsBinding.instance.addPostFrameCallback((_) {
      context.read<AdminProvider>().loadPaymentsScreenData();
      _startPolling();
    });
  }

  @override
  void dispose() {
    _autoRefreshTimer?.cancel();
    _tabController.dispose();
    super.dispose();
  }

  void _startPolling() {
    _autoRefreshTimer = Timer.periodic(const Duration(seconds: 15), (_) {
      if (!mounted) return;
      context.read<AdminProvider>().loadPaymentsScreenData();
    });
  }

  @override
  Widget build(BuildContext context) {
    return Consumer<AdminProvider>(
      builder: (context, provider, _) {
        if (provider.isLoading &&
            provider.parkingPayments.isEmpty &&
            provider.evPayments.isEmpty) {
          return const Scaffold(
            body: Center(
              child: CircularProgressIndicator(),
            ),
          );
        }

        if (provider.errorMessage != null &&
            provider.parkingPayments.isEmpty &&
            provider.evPayments.isEmpty) {
          return AdminModuleShell(
            currentRoute: RouteNames.adminPayments,
            title: 'Payments Center',
            subtitle: 'Suivi financier parking et recharge Ã©lectrique.',
            child: Center(
              child: Padding(
                padding: const EdgeInsets.all(AppSpacing.xl),
                child: Text(
                  provider.errorMessage!,
                  textAlign: TextAlign.center,
                  style: AppTextStyles.bodyMedium.copyWith(
                    color: AppColors.danger,
                  ),
                ),
              ),
            ),
          );
        }

        final parkingPayments = provider.parkingPayments;

        final evPayments = provider.evPayments
            .map(
              (payment) => Payment(
                id: payment.id,
                montant: payment.amount,
                statut: payment.status,
              ),
            )
            .toList();

        final double totalParkingAmount = parkingPayments.fold<double>(
          0,
          (sum, payment) => sum + payment.montant,
        );

        final double totalEvAmount = evPayments.fold<double>(
          0,
          (sum, payment) => sum + payment.montant,
        );

        final double totalAmount = totalParkingAmount + totalEvAmount;

        return AdminModuleShell(
          currentRoute: RouteNames.adminPayments,
          title: 'Payments Center',
          subtitle:
              'Tableaux de paiement parking et recharge Ã©lectrique en temps rÃ©el.',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              LayoutBuilder(
                builder: (context, constraints) {
                  int count = 3;
                  if (constraints.maxWidth < 900) count = 2;
                  if (constraints.maxWidth < 620) count = 1;

                  return GridView.count(
                    crossAxisCount: count,
                    crossAxisSpacing: AppSpacing.dashboardGridGap,
                    mainAxisSpacing: AppSpacing.dashboardGridGap,
                    shrinkWrap: true,
                    physics: const NeverScrollableScrollPhysics(),
                    childAspectRatio: count == 1 ? 3.2 : 1.4,
                    children: [
                      _PaymentSummaryCard(
                        title: 'Montant total',
                        value: '${totalAmount.toStringAsFixed(2)} MAD',
                        color: AppColors.primary,
                        icon: Icons.payments_rounded,
                      ),
                      _PaymentSummaryCard(
                        title: 'Paiements parking',
                        value: '${parkingPayments.length}',
                        color: AppColors.success,
                        icon: Icons.local_parking_rounded,
                      ),
                      _PaymentSummaryCard(
                        title: 'Sessions recharge EV',
                        value: '${evPayments.length}',
                        color: AppColors.parkingElectric,
                        icon: Icons.ev_station_rounded,
                      ),
                    ],
                  );
                },
              ),
              const SizedBox(height: AppSpacing.sectionGap),
              Container(
                decoration: BoxDecoration(
                  color: AppColors.card,
                  borderRadius: BorderRadius.circular(AppRadius.xxl),
                  border: Border.all(color: AppColors.border),
                ),
                child: Column(
                  children: [
                    TabBar(
                      controller: _tabController,
                      indicatorColor: AppColors.primary,
                      labelColor: AppColors.primary,
                      unselectedLabelColor: AppColors.textSecondary,
                      tabs: const [
                        Tab(text: 'Parking'),
                        Tab(text: 'Recharge EV'),
                      ],
                    ),
                    SizedBox(
                      height: 520,
                      child: TabBarView(
                        controller: _tabController,
                        children: [
                          _PaymentsList(
                            payments: parkingPayments,
                            emptyLabel: 'Aucun paiement parking trouvÃ©.',
                          ),
                          _PaymentsList(
                            payments: evPayments,
                            emptyLabel: 'Aucun paiement EV trouvÃ©.',
                            isEv: true,
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        );
      },
    );
  }
}

class _PaymentSummaryCard extends StatelessWidget {
  final String title;
  final String value;
  final Color color;
  final IconData icon;

  const _PaymentSummaryCard({
    required this.title,
    required this.value,
    required this.color,
    required this.icon,
  });

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(AppSpacing.lg),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(AppRadius.xxl),
        border: Border.all(color: AppColors.border),
      ),
      child: Row(
        children: [
          Container(
            width: 50,
            height: 50,
            decoration: BoxDecoration(
              color: color.withValues(alpha: 0.14),
              borderRadius: BorderRadius.circular(AppRadius.lg),
            ),
            child: Icon(icon, color: color),
          ),
          const SizedBox(width: AppSpacing.md),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(value, style: AppTextStyles.headlineMedium),
                const SizedBox(height: AppSpacing.xxs),
                Text(title, style: AppTextStyles.bodySmall),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _PaymentsList extends StatelessWidget {
  final List<Payment> payments;
  final String emptyLabel;
  final bool isEv;

  const _PaymentsList({
    required this.payments,
    required this.emptyLabel,
    this.isEv = false,
  });

  @override
  Widget build(BuildContext context) {
    if (payments.isEmpty) {
      return Center(
        child: Text(
          emptyLabel,
          style: AppTextStyles.bodyMedium.copyWith(
            color: AppColors.textSecondary,
          ),
        ),
      );
    }

    return ListView.separated(
      padding: const EdgeInsets.all(AppSpacing.lg),
      itemCount: payments.length,
      separatorBuilder: (_, __) => const SizedBox(height: AppSpacing.sm),
      itemBuilder: (context, index) {
        final payment = payments[index];
        return _PaymentCard(
          payment: payment,
          isEv: isEv,
        );
      },
    );
  }
}

class _PaymentCard extends StatefulWidget {
  final Payment payment;
  final bool isEv;

  const _PaymentCard({
    required this.payment,
    this.isEv = false,
  });

  @override
  State<_PaymentCard> createState() => _PaymentCardState();
}

class _PaymentCardState extends State<_PaymentCard> {
  bool _isConfirming = false;

  bool get _canConfirm {
    return !widget.isEv &&
        widget.payment.paymentMethod?.trim().toLowerCase() == 'cash' &&
        widget.payment.statut.trim().toLowerCase() == 'pending';
  }

  Future<void> _confirmPayment() async {
    if (_isConfirming || !_canConfirm) return;

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Confirmer le paiement'),
        content: Text(
          'Confirmez-vous avoir reçu ${widget.payment.montant.toStringAsFixed(2)} MAD '
          'en espèces pour le paiement parking #${widget.payment.id} ?',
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

    setState(() => _isConfirming = true);

    try {
      final success = await context
          .read<AdminProvider>()
          .confirmParkingPayment(paymentId: widget.payment.id);

      if (!mounted) return;

      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            success
                ? 'Paiement #${widget.payment.id} confirmé avec succès.'
                : 'Échec de la confirmation du paiement.',
          ),
          backgroundColor: success ? Colors.green : Colors.red,
        ),
      );
    } catch (e) {
      if (!mounted) return;

      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Erreur : $e'),
          backgroundColor: Colors.red,
        ),
      );
    } finally {
      if (mounted) {
        setState(() => _isConfirming = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final payment = widget.payment;
    final isEv = widget.isEv;
    final statusColor = _statusColor(payment.statut);

    return Container(
      padding: const EdgeInsets.all(AppSpacing.lg),
      decoration: BoxDecoration(
        color: AppColors.surfaceLight,
        borderRadius: BorderRadius.circular(AppRadius.xl),
        border: Border.all(color: AppColors.border),
      ),
      child: Row(
        children: [
          Container(
            width: 52,
            height: 52,
            decoration: BoxDecoration(
              color: statusColor.withValues(alpha: 0.14),
              borderRadius: BorderRadius.circular(AppRadius.lg),
            ),
            child: Icon(
              isEv ? Icons.ev_station_rounded : Icons.payments_rounded,
              color: statusColor,
            ),
          ),
          const SizedBox(width: AppSpacing.md),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '${payment.montant.toStringAsFixed(2)} MAD',
                  style: AppTextStyles.cardTitle,
                ),
                const SizedBox(height: AppSpacing.xxs),
                Text(
                  isEv
                      ? 'Session recharge #${payment.id}'
                      : 'Paiement parking #${payment.id}',
                  style: AppTextStyles.bodySmall,
                ),
                if (!isEv && payment.paymentMethod != null) ...[
                  const SizedBox(height: AppSpacing.xxs),
                  Text(
                    'Mode : ${payment.paymentMethod}',
                    style: AppTextStyles.bodySmall,
                  ),
                ],
                if (_canConfirm) ...[
                  const SizedBox(height: AppSpacing.sm),
                  FilledButton.icon(
                    onPressed: _isConfirming ? null : _confirmPayment,
                    icon: _isConfirming
                        ? const SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                            ),
                          )
                        : const Icon(Icons.check_circle_outline),
                    label: Text(
                      _isConfirming ? 'Confirmation...' : 'Confirmer',
                    ),
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(width: AppSpacing.sm),
          StatusBadge(
            label: payment.statut,
            variant: _variant(payment.statut),
          ),
        ],
      ),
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

  Color _statusColor(String status) {
    switch (status.toLowerCase()) {
      case 'paid':
      case 'success':
      case 'completed':
        return AppColors.success;
      case 'pending':
        return AppColors.warning;
      case 'failed':
      case 'error':
        return AppColors.danger;
      default:
        return AppColors.info;
    }
  }
}
