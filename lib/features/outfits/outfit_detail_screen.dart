import 'dart:async';
import 'package:dio/dio.dart';
import '../shopping/shopping_task_screen.dart';
import 'package:flutter/material.dart';
import '../../core/network/merchant_link.dart';
import '../../app.dart';
import '../../core/presentation/price_format.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/widgets/modish_widgets.dart';
import '../../core/widgets/product_image.dart';
import '../products/models.dart' as prod;
import '../products/product_detail_screen.dart';
import 'outfit_presentation.dart';
import 'outfit_collage.dart';
import 'shoe_action.dart';
import 'shoe_styling.dart';

class OutfitDetailScreen extends StatefulWidget {
  const OutfitDetailScreen({
    super.key,
    required this.outfit,
    required this.controller,
  });
  final Map<String, dynamic> outfit;
  final AppController controller;

  @override
  State<OutfitDetailScreen> createState() => _OutfitDetailScreenState();
}

class _OutfitDetailScreenState extends State<OutfitDetailScreen> {
  AppController get controller => widget.controller;
  Map<String, dynamic> get outfit => widget.outfit;
  late bool _saved;
  bool _saving = false;
  int? _reaction;
  bool _rating = false;
  Future<void> _rate(int value) async {
    final current = _reaction ?? outfit['reaction'] ?? 0;
    final next = current == value ? 0 : value;
    final session = controller.navigationSessionEpoch;
    final id = outfit['id'];
    setState(() => _rating = true);
    final ok = await controller.rateLook('$id', next);
    if (!mounted ||
        controller.navigationSessionEpoch != session ||
        id != outfit['id']) {
      return;
    }
    setState(() {
      _rating = false;
      if (ok) _reaction = next;
    });
    if (!ok) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(controller.error ?? 'Не удалось сохранить оценку.'),
        ),
      );
    }
  }

  @override
  void initState() {
    super.initState();
    _saved = outfit['is_saved'] == true;
  }

  @override
  void didUpdateWidget(covariant OutfitDetailScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.outfit['id'] != outfit['id']) {
      _rating = false;
      _reaction = null;
    }
    if (oldWidget.outfit != outfit) _saved = outfit['is_saved'] == true;
  }

  static const _slots = [
    ('one_piece', 'Платье / комплект'),
    ('top', 'Верх'),
    ('bottom', 'Низ'),
    ('shoes', 'Обувь'),
  ];

  Future<void> _toggleSaved(BuildContext context) async {
    if (_saving || controller.isLoading) return;
    final id = '${outfit['id']}';
    final saved =
        _saved ||
        controller.savedOutfits.any((row) => row['id'] == outfit['id']);
    final actionController = controller;
    final session = actionController.navigationSessionEpoch;
    final route = ModalRoute.of(context);
    setState(() => _saving = true);
    try {
      final confirmed = saved
          ? await actionController.unsaveOutfit(id)
          : await actionController.saveOutfit(id);
      if (!context.mounted ||
          !identical(controller, actionController) ||
          session != actionController.navigationSessionEpoch ||
          id != '${outfit['id']}') {
        return;
      }
      final error = actionController.error;
      if (confirmed) setState(() => _saved = !saved);
      // Opening a product or another route while this request completes must
      // not let the old detail pop that newer screen or show its old message.
      if (route?.isCurrent != true) return;
      if (!confirmed) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              error ?? 'Не удалось изменить сохранённое. Попробуйте ещё раз.',
            ),
          ),
        );
        return;
      }
      final message = error != null
          ? '${saved ? 'Образ убран из сохранённого' : 'Образ сохранён'}, но список не удалось обновить. '
                'Проверьте интернет и откройте «Сохранённое» снова.'
          : saved
          ? 'Образ убран из сохранённого'
          : 'Образ сохранён';
      final messenger = ScaffoldMessenger.of(context);
      messenger.hideCurrentSnackBar();
      messenger.showSnackBar(SnackBar(content: Text(message)));
      if (saved) {
        Navigator.pop(context);
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  void _openProduct(BuildContext context, Map<String, dynamic> m) {
    final product = prod.Product.fromApi(m);
    Navigator.push(
      context,
      MaterialPageRoute(
        builder: (_) => ProductDetailScreen(
          controller: controller,
          card: prod.FeedCard(product: product, reason: ''),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => OutfitShoeBuilder(
    controller: controller,
    outfit: outfit,
    builder: (pair) => _content(context, pair),
  );

  Widget _content(BuildContext context, prod.Product? pair) {
    final scenario = '${outfit['style_direction'] ?? 'Образ'}';
    final reason = pair == null
        ? cleanOutfitReason((outfit['reason'] ?? '').toString())
        : '';
    final total = formatPriceAmount(ShoeSelection.total(outfit, pair));
    final saved =
        _saved ||
        controller.savedOutfits.any((row) => row['id'] == outfit['id']);
    final pmap = outfit['products'] is Map
        ? Map<String, dynamic>.from(outfit['products'] as Map)
        : <String, dynamic>{};

    return Scaffold(
      backgroundColor: AppColors.bg,
      appBar: AppBar(
        backgroundColor: AppColors.bg,
        elevation: 0,
        leading: IconButton(
          icon: const Icon(Icons.arrow_back),
          onPressed: () => Navigator.pop(context),
        ),
        actions: [
          IconButton(
            icon: Icon(saved ? Icons.bookmark : Icons.bookmark_border),
            tooltip: saved ? 'Убрать из сохранённого' : 'Сохранить образ',
            onPressed: _saving || controller.isLoading
                ? null
                : () => _toggleSaved(context),
          ),
        ],
      ),
      body: SafeArea(
        top: false,
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                outfit['title']?.toString() ?? outfitScenarioLabel(scenario),
                style: AppTextStyles.displaySm,
              ),
              if (reason.isNotEmpty) ...[
                const SizedBox(height: 6),
                Text(reason, style: AppTextStyles.bodyMuted),
              ],
              if (isClothingBaseOutfit(outfit)) ...[
                const SizedBox(height: 16),
                ClipRRect(
                  borderRadius: BorderRadius.circular(20),
                  child: OutfitCollage(
                    preview: pair,
                    outfit: outfit,
                    maxHeight: 260,
                    onShoeTap: ShoeAction.open(context, controller, outfit),
                  ),
                ),
                const SizedBox(height: 12),
                ShoeAction(outfit: outfit, controller: controller, pair: pair),
              ],
              const SizedBox(height: 16),
              ..._slots.map((slot) {
                final p = pmap[slot.$1];
                if (p is! Map) return const SizedBox.shrink();
                final m = Map<String, dynamic>.from(p);
                return Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: SoftCard(
                    padding: const EdgeInsets.all(12),
                    child: InkWell(
                      borderRadius: BorderRadius.circular(8),
                      onTap: () => _openProduct(context, m),
                      child: Row(
                        children: [
                          SizedBox(
                            width: 76,
                            height: 96,
                            child: ProductFillImage(
                              fit: BoxFit.contain,
                              imageUrl: (m['image_url'] ?? '').toString(),
                              borderRadius: BorderRadius.circular(10),
                            ),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(slot.$2, style: AppTextStyles.caption),
                                Text(
                                  (m['title'] ?? 'Товар').toString(),
                                  maxLines: 2,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                                const SizedBox(height: 4),
                                Text(
                                  '${m['shop_label'] ?? m['brand'] ?? ''} · ${formatPriceAmount((m['price'] as num?) ?? 0)} ₽',
                                  style: AppTextStyles.bodyMuted,
                                ),
                              ],
                            ),
                          ),
                          const Icon(
                            Icons.chevron_right,
                            color: AppColors.muted,
                          ),
                        ],
                      ),
                    ),
                  ),
                );
              }),
              Text('Итого: $total ₽', style: AppTextStyles.price),
              const Text('Без учёта доставки', style: AppTextStyles.caption),
              const SizedBox(height: 16),
              PrimaryButton(
                label: 'Открыть вещи в магазинах',
                icon: Icons.shopping_bag_outlined,
                onPressed: () => _buyAll(context, pair),
              ),
              const SizedBox(height: 10),
              SecondaryButton(
                label: saved ? 'Убрать из сохранённого' : 'Сохранить образ',
                onPressed: _saving || controller.isLoading
                    ? null
                    : () => _toggleSaved(context),
              ),
              if (controller.supportsStylist &&
                  (pmap['shoes'] is Map ||
                      (controller.supportsIntentClothingBase &&
                          isClothingBaseOutfit(outfit)))) ...[
                const SizedBox(height: 12),
                OutlinedButton.icon(
                  onPressed:
                      controller.isLoading || controller.shoppingTask.busy
                      ? null
                      : () {
                          final task = controller.shoppingTask;
                          task.clear();
                          unawaited(
                            task.submit(
                              'Образ ${outfitScenarioLabel(scenario).toLowerCase()}',
                              sourceOutfitId: '${outfit['id']}',
                            ),
                          );
                          Navigator.of(context).push(
                            MaterialPageRoute(
                              builder: (_) =>
                                  ShoppingTaskScreen(controller: controller),
                            ),
                          );
                        },
                  icon: const Icon(Icons.swap_horiz_rounded),
                  label: const Text('Заменить вещи в образе'),
                ),
              ],
              if (controller.supportsStylist && pmap['shoes'] is Map) ...[
                const SizedBox(height: 18),
                const Text(
                  'Как вам сочетание?',
                  style: AppTextStyles.sectionTitle,
                ),
                const Text(
                  'Оценка относится ко всему образу. Повторное нажатие отменит её.',
                  style: AppTextStyles.caption,
                ),
                Wrap(
                  spacing: 8,
                  children: [
                    for (final value in [1, -1])
                      ChoiceChip(
                        selected: (_reaction ?? outfit['reaction']) == value,
                        label: Text(value > 0 ? 'Нравится' : 'Не моё'),
                        onSelected: _rating || controller.isLoading
                            ? null
                            : (_) => _rate(value),
                      ),
                  ],
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }

  Future<void> _buyAll(BuildContext context, prod.Product? pair) async {
    final pmap = outfit['products'] is Map
        ? Map<String, dynamic>.from(outfit['products'] as Map)
        : <String, dynamic>{};
    if (pair != null) pmap['shoes'] = {'id': pair.id, 'price': pair.price};
    var opened = 0;
    var changed = false;
    final session = controller.api.sessionEpoch;
    for (final slot in _slots) {
      if (!context.mounted || controller.api.sessionEpoch != session) return;
      final p = pmap[slot.$1];
      if (p is! Map) continue;
      final id = (p['id'] ?? '').toString();
      if (id.isEmpty) continue;
      try {
        if (await openMerchantLink(
          controller.api,
          id,
          surface: pair != null && slot.$1 == 'shoes'
              ? 'catalogue_discovery'
              : 'outfit_detail',
          recordRecommendationEvent: pair == null || slot.$1 != 'shoes',
          expectedPrice: p['price'] is num ? p['price'] as num : null,
        )) {
          opened++;
        }
      } on DioException catch (error) {
        if ({404, 409}.contains(error.response?.statusCode)) {
          changed = true;
          break;
        }
      } catch (_) {
        // Preserve the existing generic message for launch failures.
      }
    }
    if (context.mounted && controller.api.sessionEpoch == session) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            changed
                ? 'Цена или наличие изменились. Обновите подборку.'
                : opened > 0
                ? 'Открыто ссылок: $opened'
                : 'Не удалось открыть магазины. Попробуйте ещё раз или откройте вещи по отдельности.',
          ),
        ),
      );
    }
  }
}
