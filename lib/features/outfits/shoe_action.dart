import 'package:flutter/material.dart';
import '../../app.dart';
import '../../core/presentation/price_format.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../catalog/discovery_screen.dart';
import '../../core/widgets/product_image.dart';
import '../products/models.dart';
import '../products/product_detail_screen.dart';
import '../catalog/shoe_bookmarks.dart';
import 'outfit_presentation.dart';
import 'shoe_styling.dart';

class OutfitShoeBuilder extends StatefulWidget {
  const OutfitShoeBuilder({
    super.key,
    required this.controller,
    required this.outfit,
    required this.builder,
    this.budget,
  });
  final AppController controller;
  final Map<String, dynamic> outfit;
  final Widget Function(Product?) builder;
  final num? budget;

  @override
  State<OutfitShoeBuilder> createState() => _OutfitShoeBuilderState();
}

class _OutfitShoeBuilderState extends State<OutfitShoeBuilder> {
  String? _key;
  ShoeSelection? _selection;
  int? _session;

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  @override
  void didUpdateWidget(OutfitShoeBuilder oldWidget) {
    super.didUpdateWidget(oldWidget);
    _refresh(previous: oldWidget);
  }

  void _refresh({OutfitShoeBuilder? previous}) {
    final c = widget.controller;
    final selection =
        c.supportsCatalogueDiscovery && isClothingBaseOutfit(widget.outfit)
        ? ShoeAction._selection(c, widget.outfit, widget.budget)
        : null;
    final key = selection == null
        ? null
        : ShoeBookmarks.outfitKey(c.email, selection);
    final changed =
        key != _key ||
        _session != c.navigationSessionEpoch ||
        previous?.controller != c ||
        previous?.outfit != widget.outfit ||
        _selection?.maxPrice != selection?.maxPrice;
    _session = c.navigationSessionEpoch;
    _key = key;
    _selection = selection;
    if (changed && key != null && selection != null) {
      c.outfitShoes.restore(key, selection);
    }
  }

  @override
  Widget build(BuildContext context) {
    final selection = _selection;
    if (selection == null || _key == null) return widget.builder(null);
    final shoes = widget.controller.outfitShoes;
    return ListenableBuilder(
      listenable: shoes,
      builder: (_, _) => widget.builder(shoes.pairFor(_key, selection)),
    );
  }
}

class ShoeAction extends StatefulWidget {
  const ShoeAction({
    super.key,
    required this.outfit,
    required this.controller,
    this.budget,
    required this.pair,
    this.hasSketch = true,
  });
  final num? budget;
  final bool hasSketch;
  final Product? pair;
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
  bool _removing = false;

  Future<void> _remove(String key) async {
    setState(() => _removing = true);
    try {
      await widget.controller.outfitShoes.remove(key);
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Не удалось убрать пару. Попробуйте ещё раз.'),
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _removing = false);
    }
  }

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
    final selection = ShoeAction._selection(controller, outfit, widget.budget);
    final maximum = selection.maxPrice;
    final key = ShoeBookmarks.outfitKey(controller.email, selection);
    final pair = widget.pair;
    if (key != null &&
        controller.supportsCatalogueDiscovery &&
        controller.outfitShoes.hasChoice(key)) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (pair != null)
            InkWell(
              onTap: () => Navigator.push(
                context,
                MaterialPageRoute(
                  builder: (_) => ProductDetailScreen(
                    controller: controller,
                    card: FeedCard(product: pair, reason: ''),
                    onCatalogueChecked: (latest) =>
                        controller.outfitShoes.rechecked(key, pair.id, latest),
                    eventMeta: const {'surface': 'catalogue_discovery'},
                  ),
                ),
              ),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Row(
                  children: [
                    if (!widget.hasSketch) ...[
                      SizedBox(
                        width: 64,
                        height: 76,
                        child: ProductFillImage(
                          imageUrl: pair.galleryUrls.first,
                          fallbackImageUrls: pair.galleryUrls,
                          showRetry: false,
                        ),
                      ),
                      const SizedBox(width: 12),
                    ],
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            [
                              pair.brand,
                              pair.title,
                            ].where((s) => s.isNotEmpty).join(' · '),
                            style: AppTextStyles.body,
                          ),
                          Text(
                            '${formatPriceAmount(pair.price)} ₽',
                            style: AppTextStyles.body,
                          ),
                          const Text(
                            'Размер уточните у магазина',
                            style: AppTextStyles.caption,
                          ),
                        ],
                      ),
                    ),
                    const Icon(Icons.chevron_right, color: AppColors.muted),
                  ],
                ),
              ),
            )
          else
            const Text(
              'Не удалось подтвердить наличие или цену пары в вашем бюджете. В сумме только одежда.',
              style: AppTextStyles.bodyMuted,
            ),
          Wrap(
            spacing: 8,
            children: [
              if (onTap != null)
                TextButton(
                  onPressed: _removing ? null : onTap,
                  child: const Text('Заменить пару'),
                ),
              TextButton(
                onPressed: _removing ? null : () => _remove(key),
                child: const Text('Убрать обувь'),
              ),
            ],
          ),
        ],
      );
    }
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
