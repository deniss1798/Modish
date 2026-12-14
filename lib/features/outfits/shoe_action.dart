import 'package:flutter/material.dart';
import '../../app.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../catalog/discovery_screen.dart';
import 'outfit_presentation.dart';
import 'shoe_styling.dart';

class ShoeAction extends StatelessWidget {
  const ShoeAction({super.key, required this.outfit, required this.controller});
  final Map<String, dynamic> outfit;
  final AppController controller;

  static ShoeSelection _selection(
    AppController controller,
    Map<String, dynamic> outfit,
  ) => ShoeSelection(
    outfit,
    budget: num.tryParse('${controller.fitProfile['budget_max']}'),
  );

  static VoidCallback? open(
    BuildContext context,
    AppController controller,
    Map<String, dynamic> outfit,
  ) {
    if (!controller.supportsCatalogueDiscovery ||
        !isClothingBaseOutfit(outfit)) {
      return null;
    }
    final selection = _selection(controller, outfit);
    if ((selection.maxPrice ?? 25000) < 300) return null;
    return () => Navigator.of(context).push(
      MaterialPageRoute(
        builder: (_) =>
            DiscoveryScreen(controller: controller, shoeSelection: selection),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final onTap = open(context, controller, outfit);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const Text(clothingBaseMessage, style: AppTextStyles.bodyMuted),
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
            child: const Row(
              children: [
                Icon(Icons.grid_view_rounded, size: 17),
                SizedBox(width: 10),
                Expanded(
                  child: Text(
                    'Подобрать обувь',
                    style: TextStyle(fontWeight: FontWeight.w600),
                  ),
                ),
                Icon(Icons.arrow_forward_rounded, size: 18),
              ],
            ),
          ),
        ] else if (controller.supportsCatalogueDiscovery)
          const Text(
            'Бюджет образа уже исчерпан.',
            style: AppTextStyles.bodyMuted,
          ),
      ],
    );
  }
}
