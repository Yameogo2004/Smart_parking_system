import 'package:flutter/material.dart';

import '../../../core/constants/app_strings.dart';
import '../../../core/routing/route_names.dart';

class AdminNavigationItem {
  final String label;
  final String route;
  final IconData icon;

  const AdminNavigationItem({
    required this.label,
    required this.route,
    required this.icon,
  });
}

List<AdminNavigationItem> adminNavigationItems(BuildContext context) => [
      AdminNavigationItem(
        label: context.t.text('nav.dashboard'),
        route: RouteNames.dashboard,
        icon: Icons.dashboard_rounded,
      ),
      AdminNavigationItem(
        label: context.t.text('nav.parking'),
        route: RouteNames.adminParking,
        icon: Icons.local_parking_rounded,
      ),
      AdminNavigationItem(
        label: context.t.text('nav.vehicles'),
        route: RouteNames.adminVehicles,
        icon: Icons.directions_car_filled_rounded,
      ),
      AdminNavigationItem(
        label: context.t.text('nav.alerts'),
        route: RouteNames.adminAlerts,
        icon: Icons.warning_amber_rounded,
      ),
      AdminNavigationItem(
        label: context.t.text('nav.payments'),
        route: RouteNames.adminPayments,
        icon: Icons.payments_rounded,
      ),
      AdminNavigationItem(
        label: context.t.text('nav.statistics'),
        route: RouteNames.adminStatistics,
        icon: Icons.insights_rounded,
      ),
      AdminNavigationItem(
        label: context.t.text('IoT'),
        route: RouteNames.adminIotDashboard,
        icon: Icons.sensors_rounded,
      ),
      AdminNavigationItem(
        label: context.t.text('nav.settings'),
        route: RouteNames.adminSettings,
        icon: Icons.settings_rounded,
      ),
    ];
