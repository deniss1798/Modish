import 'package:flutter/material.dart';
import '../../app.dart';
import '../../core/presentation/price_format.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/widgets/modish_widgets.dart';
import '../../core/widgets/product_image.dart';
import '../outfits/outfit_collage.dart';
import '../outfits/outfits_screen.dart';
import '../outfits/outfit_detail_screen.dart';
import '../outfits/outfit_presentation.dart';
import '../outfits/shoe_action.dart';
import '../outfits/shoe_styling.dart';
import '../products/models.dart' as prod;
import '../products/product_detail_screen.dart';
import '../shopping/shopping_task_screen.dart';
import 'feed_screen.dart';

/// Keep the swipe deck unmounted until requested. A preview is not a swipe impression.
class StylistHome extends StatefulWidget {
  const StylistHome({super.key, required this.controller});
  final AppController controller;
  @override
  State<StylistHome> createState() => _StylistHomeState();
}

class _StylistHomeState extends State<StylistHome> {
  bool _swiping = false;
  AppController get c => widget.controller;
  void _search([String? occasion]) =>
      ShoppingTaskScreen.start(context, c, occasion: occasion);

  @override
  Widget build(BuildContext context) {
    if (_swiping) {
      return FeedScreen(
        controller: c,
        onBackToHome: () => setState(() => _swiping = false),
      );
    }
    final looks = c.outfits
        .where((o) {
          final items = o['products'];
          return items is Map &&
              items['shoes'] is Map &&
              (items['one_piece'] is Map ||
                  (items['top'] is Map && items['bottom'] is Map));
        })
        .take(3)
        .toList();
    // An approved clothing base is still useful if no shoe size is verified.
    // Give complete looks priority, and never advertise a sketch as stock.
    final base = looks.isEmpty
        ? c.outfits.where(isClothingBaseOutfit).firstOrNull
        : null;
    final card = c.currentProduct;
    return RefreshIndicator(
      onRefresh: () async {
        await c.refreshFeedFromUser();
      },
      child: ListView(
        key: const PageStorageKey('stylist-home'),
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(18, 18, 18, 28),
        children: [
          EditorialHeading(
            'Для вас',
            trailing: IconButton(
              tooltip: 'Поиск',
              onPressed: () => _search(),
              icon: const Icon(Icons.search),
            ),
          ),
          const SizedBox(height: 14),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: [
                for (final item in const [
                  ('На каждый день', 'daily'),
                  ('В офис', 'office'),
                  ('На вечер', 'evening'),
                ])
                  Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: ActionChip(
                      label: Text(item.$1),
                      onPressed: () => c.supportsIntentClothingBase
                          ? _search(item.$1.toLowerCase())
                          : OutfitsScreen.openScenario(context, c, item.$2),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(height: 14),
          if (looks.isNotEmpty)
            _hero(looks.first)
          else if (base != null)
            _hero(base)
          else if (c.isLoading)
            const LinearProgressIndicator()
          else
            SoftCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Соберите образ',
                    style: AppTextStyles.screenTitle,
                  ),
                  const SizedBox(height: 8),
                  Text(
                    c.productFeedError ??
                        'Готового комплекта с обувью пока нет. Выберите случай или опишите, что хочется надеть.',
                    style: AppTextStyles.bodyMuted,
                  ),
                  const SizedBox(height: 12),
                  PrimaryButton(
                    label: 'Подобрать образ',
                    onPressed: () => _search(),
                  ),
                  if (c.outfits.isNotEmpty)
                    TextButton(
                      onPressed: () => c.setTab(1),
                      child: const Text('Посмотреть сочетания одежды'),
                    ),
                ],
              ),
            ),
          const SizedBox(height: 14),
          SecondaryButton(
            label: 'Перейти к свайпам',
            onPressed: () => setState(() => _swiping = true),
          ),
          if (card != null) ...[
            const SizedBox(height: 24),
            const Text(
              'Вещь из вашей ленты',
              style: AppTextStyles.sectionTitle,
            ),
            const SizedBox(height: 10),
            SoftCard(
              child: ListTile(
                contentPadding: EdgeInsets.zero,
                leading: SizedBox(
                  width: 52,
                  child: ProductFillImage(
                    imageUrl: card.product.imageUrl,
                    borderRadius: BorderRadius.circular(10),
                  ),
                ),
                title: Text(
                  card.product.title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
                subtitle: Text(
                  '${card.product.shopLabel} · ${formatPriceAmount(card.product.price)} ₽',
                ),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => Navigator.of(context).push(
                  MaterialPageRoute(
                    builder: (_) =>
                        ProductDetailScreen(controller: c, card: card),
                  ),
                ),
              ),
            ),
          ],
          if (looks.length > 1 || (base != null && c.outfits.length > 1))
            TextButton(
              onPressed: () => c.setTab(1),
              child: Text(base != null ? 'Все сочетания одежды' : 'Все образы'),
            ),
        ],
      ),
    );
  }

  Widget _hero(Map<String, dynamic> look) => OutfitShoeBuilder(
    controller: c,
    outfit: look,
    builder: (pair) => _lookCard(look, pair),
  );

  Widget _lookCard(Map<String, dynamic> look, prod.Product? pair) {
    final base = isClothingBaseOutfit(look);
    final shops = (look['products'] as Map).values
        .whereType<Map>()
        .map((p) => p['shop_label'])
        .whereType<String>()
        .where((s) => s.trim().isNotEmpty)
        .toSet();
    if (pair != null && pair.shopLabel.isNotEmpty) shops.add(pair.shopLabel);
    void open() => Navigator.of(context).push(
      MaterialPageRoute(
        builder: (_) => OutfitDetailScreen(controller: c, outfit: look),
      ),
    );
    return Material(
      color: const Color(0xff211e1a),
      borderRadius: BorderRadius.circular(24),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: open,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            OutfitCollage(
              preview: pair,
              outfit: look,
              maxHeight: 282,
              onShoeTap: base ? ShoeAction.open(context, c, look) : null,
            ),
            Padding(
              padding: const EdgeInsets.all(18),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (base && pair == null) ...[
                    Text(
                      'ОСНОВА ОБРАЗА',
                      style: AppTextStyles.caption.copyWith(
                        letterSpacing: 1.6,
                        color: AppColors.accentSoft,
                      ),
                    ),
                    const SizedBox(height: 4),
                  ],
                  Text(
                    outfitScenarioLabel('${look['style_direction']}'),
                    style: AppTextStyles.screenTitle,
                  ),
                  if (shops.isNotEmpty)
                    Text(shops.join(' · '), style: AppTextStyles.bodyMuted),
                  const SizedBox(height: 14),
                  Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              '${formatPriceAmount(ShoeSelection.total(look, pair))} ₽',
                              style: AppTextStyles.price,
                            ),
                            Text(
                              base && pair == null
                                  ? 'Одежда без доставки'
                                  : 'Без учёта доставки',
                              style: AppTextStyles.caption,
                            ),
                          ],
                        ),
                      ),
                      IconButton.filled(
                        tooltip: base && pair == null
                            ? 'Открыть основу образа'
                            : 'Открыть образ',
                        onPressed: open,
                        style: IconButton.styleFrom(
                          backgroundColor: AppColors.accent,
                          foregroundColor: AppColors.bg,
                        ),
                        icon: const Icon(Icons.arrow_forward_rounded),
                      ),
                    ],
                  ),
                  if (base) ...[
                    const SizedBox(height: 12),
                    ShoeAction(outfit: look, controller: c, pair: pair),
                  ],
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
