import 'package:flutter/material.dart';
import '../../app.dart';
import '../../core/presentation/price_format.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../catalog/discovery_screen.dart';
import 'outfit_presentation.dart';
import 'shoe_styling.dart';

class ShoeAction extends StatefulWidget {
  const ShoeAction({
    super.key,
    required this.outfit,
    required this.controller,
    this.budget,
    this.hasSketch = true,
  });
  final num? budget;
  final bool hasSketch;
  @override
  State<ShoeAction> createState() => _ShoeActionState();
  final Map<String, dynamic> outfit;
  final AppController controller;

  static ShoeSelection _selection(
    AppController controller,
    Map<String, dynamic> outfit,
    num? budget,
  ) {
    final profile = num.tryParse('${controller.fitProfile['budget_max']}');
    return ShoeSelection(
      outfit,
      budget: profile == null || (budget != null && budget < profile)
          ? budget
          : profile,
    );
  }

  static VoidCallback? open(
    BuildContext context,
    AppController controller,
    Map<String, dynamic> outfit, {
    num? budget,
  }) {
    if (!controller.supportsCatalogueDiscovery ||
        !isClothingBaseOutfit(outfit)) {
      return null;
    }
    final selection = _selection(controller, outfit, budget);
    if ((selection.maxPrice ?? 25000) < 300) return null;
    return () => Navigator.of(context).push(
      MaterialPageRoute(
        builder: (_) =>
            DiscoveryScreen(controller: controller, shoeSelection: selection),
      ),
    );
  }
}

class _ShoeActionState extends State<ShoeAction> {
  bool _ownPair = false;

  @override
  void didUpdateWidget(ShoeAction oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.outfit['id'] != oldWidget.outfit['id']) _ownPair = false;
  }

  @override
  Widget build(BuildContext context) {
    final controller = widget.controller;
    final outfit = widget.outfit;
    final onTap = ShoeAction.open(
      context,
      controller,
      outfit,
      budget: widget.budget,
    );
    final maximum = ShoeAction._selection(
      controller,
      outfit,
      widget.budget,
    ).maxPrice;
    if (_ownPair) {
      return TextButton.icon(
        onPressed: () => setState(() => _ownPair = false),
        icon: const Icon(Icons.check_circle_outline),
        label: const Text('Со своей обувью · Изменить'),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          widget.hasSketch
              ? clothingBaseMessage
              : 'В стоимость входит только одежда.',
          style: AppTextStyles.bodyMuted,
        ),
        if (onTap != null) ...[
          const SizedBox(height: 10),
          TextButton(
            onPressed: onTap,
            style: TextButton.styleFrom(
              foregroundColor: AppColors.accentSoft,
              backgroundColor: const Color(0xff352e26),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(14),
              ),
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
            ),
            child: Row(
              children: [
                const Icon(Icons.grid_view_rounded, size: 17),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    maximum == null
                        ? 'Подобрать обувь'
                        : 'Подобрать обувь до ${formatPriceAmount(maximum)} ₽',
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                ),
                const Icon(Icons.arrow_forward_rounded, size: 18),
              ],
            ),
          ),
          TextButton(
            onPressed: () => setState(() => _ownPair = true),
            child: const Text('Обувь у меня есть'),
          ),
        ] else if (controller.supportsCatalogueDiscovery)
          const Text(
            'На обувь осталось меньше 300 ₽.',
            style: AppTextStyles.bodyMuted,
          ),
      ],
    );
  }
}
