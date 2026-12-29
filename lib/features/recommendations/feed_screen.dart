import 'dart:async';

import 'package:flutter/material.dart';
import '../../app.dart';
import '../../core/presentation/price_format.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/widgets/modish_widgets.dart';
import '../../core/widgets/product_image.dart';
import '../catalog/filters_screen.dart';
import '../catalog/search_screen.dart';
import '../catalog/discovery_screen.dart';
import '../products/models.dart' as prod;
import '../products/product_detail_screen.dart';

class FeedScreen extends StatefulWidget {
  const FeedScreen({super.key, required this.controller});
  final AppController controller;

  @override
  State<FeedScreen> createState() => _FeedScreenState();
}

class _FeedScreenState extends State<FeedScreen> {
  @override
  void initState() {
    super.initState();
    widget.controller.addListener(_rebuild);
  }

  @override
  void dispose() {
    widget.controller.removeListener(_rebuild);
    super.dispose();
  }

  void _rebuild() {
    if (mounted) setState(() {});
  }

  Future<void> _onRefresh() async {
    final msg = await widget.controller.refreshFeedFromUser();
    if (!mounted) return;
    if (msg != null) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg)));
    } else {
      final n = widget.controller.filteredProductFeed.length;
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text('Обновлено: $n вещей')));
    }
  }

  @override
  Widget build(BuildContext context) {
    final controller = widget.controller;
    final card = controller.currentProduct;
    final id = card?.product.id;
    if (id != null && controller.tab == 0) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted &&
            controller.tab == 0 &&
            controller.currentProduct?.product.id == id &&
            (ModalRoute.of(context)?.isCurrent ?? true)) {
          // The controller deduplicates in-flight and successful views. A
          // failed request stays retryable when this card becomes visible again.
          unawaited(controller.recordProductViewIfNeeded(id));
        }
      });
    }
    final viewport = MediaQuery.sizeOf(context);
    final compact = viewport.height < 700 && viewport.shortestSide < 600;
    return Column(
      children: [
        Padding(
          padding: EdgeInsets.fromLTRB(20, compact ? 8 : 16, 12, 8),
          child: Row(
            children: [
              if (controller.canUndoFeed)
                Expanded(
                  child: Align(
                    alignment: Alignment.centerLeft,
                    child: IconButton(
                      tooltip: 'Отменить свайп',
                      onPressed: controller.isLoading
                          ? null
                          : () => controller.undoSwipe(),
                      icon: const Icon(Icons.undo_rounded),
                    ),
                  ),
                )
              else
                const Expanded(child: EditorialHeading('Лента')),
              IconButton(
                tooltip: 'Поиск',
                icon: const Icon(Icons.search, size: 22),
                onPressed: () => Navigator.push(
                  context,
                  MaterialPageRoute(
                    builder: (_) => SearchScreen(controller: controller),
                  ),
                ),
              ),
              IconButton(
                tooltip: 'Фильтры',
                icon: Badge(
                  isLabelVisible: _hasActiveFilters(controller),
                  smallSize: 8,
                  child: const Icon(Icons.tune, size: 22),
                ),
                onPressed: () => Navigator.push(
                  context,
                  MaterialPageRoute(
                    builder: (_) => FiltersScreen(controller: controller),
                  ),
                ),
              ),
            ],
          ),
        ),
        Expanded(
          child: RefreshIndicator(
            color: AppColors.accent,
            onRefresh: _onRefresh,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 20),
              child: card == null
                  ? LayoutBuilder(
                      builder: (context, bounds) => ListView(
                        physics: const AlwaysScrollableScrollPhysics(),
                        children: [
                          ConstrainedBox(
                            constraints: BoxConstraints(
                              minHeight: bounds.maxHeight,
                            ),
                            child: Padding(
                              padding: const EdgeInsets.symmetric(vertical: 16),
                              child: _EmptyFeed(
                                controller: controller,
                                onRefresh: _onRefresh,
                              ),
                            ),
                          ),
                        ],
                      ),
                    )
                  : AnimatedSwitcher(
                      duration: MediaQuery.disableAnimationsOf(context)
                          ? Duration.zero
                          : const Duration(milliseconds: 220),
                      switchInCurve: Curves.easeOutCubic,
                      transitionBuilder: (child, animation) => FadeTransition(
                        opacity: animation,
                        child: ScaleTransition(
                          scale: Tween<double>(
                            begin: 0.97,
                            end: 1,
                          ).animate(animation),
                          child: child,
                        ),
                      ),
                      child: _SwipeProductCard(
                        key: ValueKey(card.product.id),
                        controller: controller,
                        card: card,
                      ),
                    ),
            ),
          ),
        ),
        if (card != null)
          FeedActionBar(
            compact: compact,
            onSkip: () =>
                controller.sendProductEvent(context, card.product.id, 'skip'),
            onDislike: () =>
                _showDislikeReasonSheet(context, controller, card.product.id),
            onSave: () =>
                controller.sendProductEvent(context, card.product.id, 'save'),
            onOpen: () => _openProduct(context, card, controller),
            onLike: () =>
                controller.sendProductEvent(context, card.product.id, 'like'),
          ),
      ],
    );
  }
}

bool _hasActiveFilters(AppController c) {
  return c.feedScenario != 'daily' ||
      c.feedFilterCategories.isNotEmpty ||
      c.feedMinPrice != null ||
      c.feedMaxPrice != null ||
      c.feedFilterSizes.isNotEmpty ||
      c.feedFilterColors.isNotEmpty;
}

class _EmptyFeed extends StatelessWidget {
  const _EmptyFeed({required this.controller, required this.onRefresh});
  final AppController controller;
  final Future<void> Function() onRefresh;

  @override
  Widget build(BuildContext context) {
    final err = controller.productFeedError?.trim();
    final hasError = err != null && err.isNotEmpty;
    final busy = controller.feedRefreshing;
    final availability = controller.catalogAvailability;
    final canReset =
        !hasError &&
        !availability.blocksSelection &&
        _hasActiveFilters(controller);
    if (busy) {
      return const Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            CircularProgressIndicator(color: AppColors.accent, strokeWidth: 2),
            SizedBox(height: 24),
            Text(
              'Ищем следующие вещи',
              style: TextStyle(fontSize: 19, fontWeight: FontWeight.w600),
            ),
            SizedBox(height: 8),
            Text(
              'Подбираем варианты под ваш стиль',
              style: TextStyle(color: AppColors.muted),
            ),
          ],
        ),
      );
    }
    return Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          EmptyState(
            icon: hasError ? Icons.cloud_off_outlined : Icons.style_outlined,
            title: hasError
                ? 'Не удалось загрузить'
                : availability.title ?? 'Подходящих вещей пока нет',
            message: hasError
                ? err
                : availability.message ??
                      controller.personalFeedEmptyMessage ??
                      (canReset
                          ? 'Попробуйте убрать часть условий или сбросить фильтры.'
                          : 'Сейчас нет вариантов под ваши параметры. Проверьте подборку позже.'),
            actionLabel: canReset
                ? 'Сбросить фильтры'
                : hasError
                ? 'Повторить'
                : 'Обновить',
            busy: busy,
            onAction: busy
                ? null
                : (canReset ? () => controller.applyFeedFilters() : onRefresh),
          ),
          if (controller.supportsCatalogueDiscovery &&
              !availability.blocksSelection &&
              controller.token?.isNotEmpty == true) ...[
            const SizedBox(height: 12),
            TextButton.icon(
              key: const ValueKey('empty-feed-open-catalogue'),
              icon: const Icon(Icons.storefront_outlined),
              label: const Text('Посмотреть каталог'),
              onPressed: () => Navigator.push(
                context,
                MaterialPageRoute(
                  builder: (_) => DiscoveryScreen(
                    controller: controller,
                    minPrice: controller.feedMinPrice,
                    maxPrice: controller.feedMaxPrice,
                    initialCategory: controller.feedFilterCategories.length == 1
                        ? switch (controller.feedFilterCategories.first) {
                            'Обувь' || 'обувь' || 'shoes' => 'shoes',
                            'Верхняя одежда' ||
                            'верхняя одежда' ||
                            'outerwear' => 'outerwear',
                            'tops' => 'tops',
                            'bottoms' => 'bottoms',
                            'dresses' => 'dresses',
                            _ => '',
                          }
                        : '',
                  ),
                ),
              ),
            ),
            const Text(
              'Размеры в каталоге нужно уточнять у магазина.',
              textAlign: TextAlign.center,
              style: AppTextStyles.bodyMuted,
            ),
          ],
        ],
      ),
    );
  }
}

class _SwipeProductCard extends StatefulWidget {
  const _SwipeProductCard({
    super.key,
    required this.controller,
    required this.card,
  });
  final AppController controller;
  final prod.FeedCard card;

  @override
  State<_SwipeProductCard> createState() => _SwipeProductCardState();
}

class _SwipeProductCardState extends State<_SwipeProductCard>
    with SingleTickerProviderStateMixin {
  double _dx = 0;
  bool _animating = false;

  Future<void> _flyOut(String event) async {
    if (_animating) return;
    final productId = widget.card.product.id;
    setState(() => _animating = true);
    final target = event == 'like' ? 420.0 : -420.0;
    final start = _dx;
    final steps = MediaQuery.disableAnimationsOf(context) ? 1 : 12;
    for (var i = 1; i <= steps; i++) {
      if (steps > 1) {
        await Future<void>.delayed(const Duration(milliseconds: 16));
      }
      if (!mounted) return;
      setState(() => _dx = start + (target - start) * (i / steps));
    }
    if (!mounted) return;
    await widget.controller.sendProductEvent(context, productId, event);
    if (mounted) {
      setState(() {
        _dx = 0;
        _animating = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final angle = (_dx / 1000).clamp(-0.12, 0.12);
    final likeOpacity = (_dx / 120).clamp(0.0, 1.0);
    final skipOpacity = (-_dx / 120).clamp(0.0, 1.0);
    return GestureDetector(
      onHorizontalDragUpdate: _animating
          ? null
          : (d) => setState(() => _dx += d.delta.dx),
      onHorizontalDragEnd: _animating
          ? null
          : (d) {
              if (_dx > 90 || (d.primaryVelocity ?? 0) > 500) {
                _flyOut('like');
              } else if (_dx < -90 || (d.primaryVelocity ?? 0) < -500) {
                _flyOut('skip');
              } else {
                setState(() => _dx = 0);
              }
            },
      onTap: () => _openProduct(context, widget.card, widget.controller),
      onLongPress: () => _showDislikeReasonSheet(
        context,
        widget.controller,
        widget.card.product.id,
      ),
      child: Stack(
        alignment: Alignment.center,
        children: [
          Transform.translate(
            offset: Offset(_dx, 0),
            child: Transform.rotate(
              angle: angle,
              child: _ProductCardView(
                controller: widget.controller,
                card: widget.card,
              ),
            ),
          ),
          if (likeOpacity > 0.05)
            Positioned(
              left: 24,
              top: 40,
              child: Opacity(
                opacity: likeOpacity,
                child: const _SwipeStamp(
                  label: 'НРАВИТСЯ',
                  color: AppColors.success,
                ),
              ),
            ),
          if (skipOpacity > 0.05)
            Positioned(
              right: 24,
              top: 40,
              child: Opacity(
                opacity: skipOpacity,
                child: const _SwipeStamp(
                  label: 'ПРОПУСК',
                  color: AppColors.muted,
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class _SwipeStamp extends StatelessWidget {
  const _SwipeStamp({required this.label, required this.color});
  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      decoration: BoxDecoration(
        border: Border.all(color: color, width: 2),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Text(
        label,
        style: TextStyle(
          color: color,
          fontWeight: FontWeight.w800,
          fontSize: 13,
        ),
      ),
    );
  }
}

class _FeedImageCarousel extends StatefulWidget {
  const _FeedImageCarousel({required this.urls});
  final List<String> urls;

  @override
  State<_FeedImageCarousel> createState() => _FeedImageCarouselState();
}

class _FeedImageCarouselState extends State<_FeedImageCarousel> {
  int _page = 0;

  @override
  Widget build(BuildContext context) {
    final urls = widget.urls;
    final index = _page < urls.length ? _page : 0;
    final photo = ProductFillImage(
      imageUrl: urls.isEmpty ? '' : urls[index],
      fallbackImageUrls: urls,
      ambientBackdrop: true,
    );
    if (urls.length < 2) return photo;

    // Horizontal drags anywhere on the photo belong to the swipe card.
    return Stack(
      fit: StackFit.expand,
      children: [
        photo,
        Positioned(
          left: 10,
          bottom: 4,
          child: Tooltip(
            message: 'Следующее фото',
            child: TextButton(
              onPressed: () =>
                  setState(() => _page = (index + 1) % urls.length),
              style: TextButton.styleFrom(
                foregroundColor: AppColors.accentSoft,
                backgroundColor: AppColors.bg.withValues(alpha: 0.82),
                padding: const EdgeInsets.only(left: 12, right: 6),
                minimumSize: const Size(64, 32),
                textStyle: const TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                ),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text('${index + 1} / ${urls.length}'),
                  const Icon(Icons.chevron_right_rounded, size: 18),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }
}

class _ProductCardView extends StatelessWidget {
  const _ProductCardView({required this.controller, required this.card});
  final AppController controller;
  final prod.FeedCard card;

  @override
  Widget build(BuildContext context) {
    final p = card.product;
    return Container(
      clipBehavior: Clip.antiAlias,
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [Color(0xff3d302a), Color(0xff211d1a), Color(0xff191715)],
        ),
        borderRadius: BorderRadius.circular(26),
        border: Border.all(color: const Color(0xFF39332B)),
      ),
      child: LayoutBuilder(
        builder: (context, bounds) {
          final compact = bounds.maxHeight < 350;
          final sideBySide = bounds.maxHeight < 240;
          return Flex(
            direction: sideBySide ? Axis.horizontal : Axis.vertical,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(
                child: Stack(
                  children: [
                    Positioned.fill(
                      child: ColoredBox(
                        key: const ValueKey('feed-product-photo'),
                        color: const Color(0xFFEDEAE4),
                        child: _FeedImageCarousel(urls: p.galleryUrls),
                      ),
                    ),
                    if ((p.discountPercent ?? 0) > 0)
                      Positioned(
                        top: 10,
                        right: 10,
                        child: Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 10,
                            vertical: 6,
                          ),
                          decoration: BoxDecoration(
                            color: AppColors.bg.withValues(alpha: 0.88),
                            borderRadius: BorderRadius.circular(20),
                          ),
                          child: Text(
                            '−${p.discountPercent}%',
                            style: const TextStyle(
                              color: AppColors.accentSoft,
                              fontSize: 12,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
              if (sideBySide)
                Expanded(
                  child: SingleChildScrollView(child: _info(context, compact)),
                )
              else
                _info(context, compact),
            ],
          );
        },
      ),
    );
  }

  Widget _info(BuildContext context, bool compact) {
    final p = card.product;
    return Padding(
      padding: EdgeInsets.fromLTRB(16, compact ? 8 : 13, 16, 9),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  p.brand.toUpperCase(),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    color: AppColors.accentSoft,
                    fontSize: 10,
                    letterSpacing: 1.8,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
              if (p.shopLabel.toLowerCase() != p.brand.toLowerCase()) ...[
                const SizedBox(width: 8),
                Flexible(
                  child: Text(
                    p.shopLabel,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: AppTextStyles.caption,
                  ),
                ),
              ],
            ],
          ),
          const SizedBox(height: 6),
          Text(
            p.title.isEmpty ? 'Товар' : p.title,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: AppTextStyles.screenTitle.copyWith(
              fontSize: compact ? 17 : 20,
              height: 1.15,
            ),
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              Flexible(
                flex: 3,
                child: FittedBox(
                  fit: BoxFit.scaleDown,
                  alignment: Alignment.centerLeft,
                  child: Text(
                    formatProductPrice(p.price, p.currency),
                    style: AppTextStyles.price.copyWith(
                      fontSize: 18,
                      color: AppColors.accentSoft,
                    ),
                  ),
                ),
              ),
              if (p.oldPrice != null && p.oldPrice! > p.price) ...[
                const SizedBox(width: 10),
                Flexible(
                  flex: 2,
                  child: Text(
                    formatProductPrice(p.oldPrice!, p.currency),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 12,
                      color: AppColors.muted,
                      decoration: TextDecoration.lineThrough,
                    ),
                  ),
                ),
              ],
              const Spacer(),
              if (p.availableSizes.isNotEmpty && !compact)
                Flexible(
                  child: Text(
                    p.estimatedSize.isEmpty
                        ? p.availableSizes.take(3).join(' · ')
                        : '≈ ${p.estimatedSize}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: AppTextStyles.caption,
                  ),
                ),
            ],
          ),
          if (card.reasons.isNotEmpty) ...[
            const SizedBox(height: 5),
            InkWell(
              onTap: () => showModalBottomSheet<void>(
                context: context,
                showDragHandle: true,
                builder: (context) => SafeArea(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(24, 0, 24, 28),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          'Почему это вам',
                          style: AppTextStyles.sectionTitle,
                        ),
                        const SizedBox(height: 16),
                        for (final reason in card.reasons.take(2))
                          Padding(
                            padding: const EdgeInsets.only(bottom: 12),
                            child: Text(reason, style: AppTextStyles.body),
                          ),
                      ],
                    ),
                  ),
                ),
              ),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 5),
                child: Row(
                  children: [
                    const Icon(
                      Icons.auto_awesome_outlined,
                      size: 13,
                      color: AppColors.accent,
                    ),
                    const SizedBox(width: 6),
                    Expanded(
                      child: Text(
                        'Почему это вам',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: AppTextStyles.caption.copyWith(
                          color: AppColors.accentSoft,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

void _openProduct(
  BuildContext context,
  prod.FeedCard card,
  AppController controller,
) {
  controller.sendProductEvent(context, card.product.id, 'open_product');
  Navigator.of(context).push(
    MaterialPageRoute(
      builder: (_) => ProductDetailScreen(
        controller: controller,
        card: card,
        eventMeta: {
          if (card.impressionId != null) ...{
            'surface': 'feed',
            'scenario': controller.feedScenario,
            'impression_id': card.impressionId,
          },
        },
      ),
    ),
  );
}

Future<void> _showDislikeReasonSheet(
  BuildContext context,
  AppController controller,
  String productId,
) async {
  final current = controller.currentProduct?.product;
  final epoch = controller.navigationSessionEpoch;
  final reasons = [
    ('not_my_style', 'Не мой стиль'),
    ('dont_like_color', 'Не нравится цвет'),
    ('dont_like_fit', 'Не нравится посадка'),
    ('dont_like_category', 'Не нужна категория'),
    ('dont_like_brand', 'Не мой бренд'),
    ('too_expensive', 'Слишком дорого'),
    ('already_have_similar', 'Похожее уже есть'),
    ('dont_like_design', 'Не нравится дизайн'),
    if (controller.supportsShoppingContext)
      ('not_for_context', 'Не подходит для случая'),
    ('other', 'Другая причина'),
  ];
  final reason = await showModalBottomSheet<String>(
    context: context,
    backgroundColor: AppColors.card,
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(16)),
    ),
    builder: (sheetContext) {
      return SafeArea(
        child: SingleChildScrollView(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(20, 16, 20, 20),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Что не подошло?',
                  style: AppTextStyles.sectionTitle.copyWith(fontSize: 18),
                ),
                const SizedBox(height: 10),
                const Text(
                  'Причина необязательна.',
                  style: AppTextStyles.caption,
                ),
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  dense: true,
                  title: const Text('Без уточнения'),
                  onTap: () => Navigator.pop(sheetContext),
                ),
                ...reasons.map(
                  (r) => ListTile(
                    contentPadding: EdgeInsets.zero,
                    dense: true,
                    title: Text(r.$2),
                    onTap: () => Navigator.pop(sheetContext, r.$1),
                  ),
                ),
              ],
            ),
          ),
        ),
      );
    },
  );
  if (!context.mounted) return;
  await controller.sendProductEvent(
    context,
    productId,
    'dislike',
    meta: reason == null ? null : {'reason': reason},
  );
  if (!context.mounted ||
      reason != 'too_expensive' ||
      current == null ||
      current.id != productId ||
      epoch != controller.navigationSessionEpoch ||
      controller.error != null ||
      controller.tab != 0) {
    return;
  }
  final limit = current.price.ceil() - 1;
  if (limit < (controller.feedMinPrice ?? 1)) return;
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(
      SnackBar(
        content: const Text('Уточнить цену в ленте?'),
        action: SnackBarAction(
          label: 'Показать дешевле ${formatPriceAmount(current.price)} ₽',
          onPressed: () {
            if (epoch == controller.navigationSessionEpoch &&
                controller.tab == 0) {
              controller.limitFeedPrice(limit);
            }
          },
        ),
      ),
    );
}
