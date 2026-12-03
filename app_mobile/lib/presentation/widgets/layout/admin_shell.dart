import 'package:flutter/material.dart';

import '../../../core/constants/app_spacing.dart';
import '../../../core/theme/theme_extensions.dart';
import 'admin_sidebar.dart';
import './admin_topbar.dart';

class AdminShell extends StatelessWidget {
  final String currentRoute;
  final String title;
  final String? subtitle;
  final Widget body;
  final List<Widget>? topbarActions;
  final Widget? floatingActionButton;
  final Future<void> Function()? onRefresh;
  final bool scrollable;

  const AdminShell({
    super.key,
    required this.currentRoute,
    required this.title,
    this.subtitle,
    required this.body,
    this.topbarActions,
    this.floatingActionButton,
    this.onRefresh,
    this.scrollable = true,
  });

  @override
  Widget build(BuildContext context) {
    final colors = context.appColors;

    return Scaffold(
      backgroundColor: colors.background,
      floatingActionButton: floatingActionButton,
      body: LayoutBuilder(
        builder: (context, constraints) {
          final bool showSidebar = constraints.maxWidth >= 1100;
          final bool tabletSidebar = constraints.maxWidth >= 900;

          final Widget content = Column(
            children: [
              AdminTopbar(
                title: title,
                subtitle: subtitle,
                actions: topbarActions,
                showMenuButton: !showSidebar,
              ),
              Expanded(
                child: _AdminContentContainer(
                  onRefresh: onRefresh,
                  scrollable: scrollable,
                  child: body,
                ),
              ),
            ],
          );

          if (showSidebar) {
            return Row(
              children: [
                AdminSidebar(currentRoute: currentRoute),
                Expanded(
                  child: SafeArea(child: content),
                ),
              ],
            );
          }

          if (tabletSidebar) {
            return Row(
              children: [
                AdminSidebar(
                  currentRoute: currentRoute,
                  compact: true,
                ),
                Expanded(
                  child: SafeArea(child: content),
                ),
              ],
            );
          }

          return SafeArea(
            child: Scaffold(
              backgroundColor: colors.background,
              drawer: Drawer(
                backgroundColor: colors.surface,
                child: AdminSidebar(
                  currentRoute: currentRoute,
                  isDrawer: true,
                ),
              ),
              body: content,
            ),
          );
        },
      ),
    );
  }
}

class _AdminContentContainer extends StatelessWidget {
  final Widget child;
  final Future<void> Function()? onRefresh;
  final bool scrollable;

  const _AdminContentContainer({
    required this.child,
    required this.onRefresh,
    required this.scrollable,
  });

  @override
  Widget build(BuildContext context) {
    Widget content;

    if (scrollable) {
      content = ListView(
        physics: onRefresh != null
            ? const AlwaysScrollableScrollPhysics()
            : const BouncingScrollPhysics(),
        padding: const EdgeInsets.all(AppSpacing.xl),
        children: [
          Align(
            alignment: Alignment.topCenter,
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 1400),
              child: child,
            ),
          ),
        ],
      );

      if (onRefresh != null) {
        content = RefreshIndicator(
          color: Theme.of(context).colorScheme.primary,
          onRefresh: onRefresh!,
          child: content,
        );
      }
    } else {
      content = Padding(
        padding: const EdgeInsets.all(AppSpacing.xl),
        child: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 1400),
            child: child,
          ),
        ),
      );
    }

    return content;
  }
}
