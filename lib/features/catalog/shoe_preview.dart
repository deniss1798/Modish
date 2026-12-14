import 'package:flutter/material.dart';
import '../../core/presentation/price_format.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/widgets/modish_widgets.dart';
import '../../core/widgets/product_image.dart';
import '../outfits/outfit_collage.dart';
import '../outfits/shoe_styling.dart';
import '../products/models.dart';
import 'catalogue_widgets.dart';

/// Route-local comparison. The preview has no write path to saved looks,
/// the taste profile, or the personalized feed.
class ShoePreview extends StatefulWidget {
  const ShoePreview({
    super.key,
    required this.selection,
    required this.style,
    required this.products,
    required this.onStyle,
    required this.onOpen,
    required this.bookmarkedId,
    required this.saving,
    required this.missing,
    required this.onBookmark,
  });
  final String? bookmarkedId;
  final bool saving;
  final bool missing;
  final ValueChanged<Product>? onBookmark;
  final ShoeSelection selection;
  final ShoeStyle style;
  final List<Product> products;
  final ValueChanged<ShoeStyle> onStyle;
  final ValueChanged<Product> onOpen;

  @override
  State<ShoePreview> createState() => _ShoePreviewState();
}

class _ShoePreviewState extends State<ShoePreview> {
  String? _selected;

  @override
  void didUpdateWidget(covariant ShoePreview oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.style != oldWidget.style) _selected = null;
  }

  @override
  Widget build(BuildContext context) {
    final selection = widget.selection;
    final pair =
        widget.products
            .where((p) => p.id == (_selected ?? widget.bookmarkedId))
            .firstOrNull ??
        widget.products.firstOrNull;
    final max = selection.maxPrice;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const SizedBox(height: 8),
          Text(
            max == null
                ? 'Размер нужно уточнить у магазина'
                : 'Пары до ${formatPriceAmount(max)} ₽ · размер не проверен',
            style: AppTextStyles.body.copyWith(color: AppColors.accentSoft),
          ),
          const SizedBox(height: 12),
          ClipRRect(
            borderRadius: BorderRadius.circular(20),
            child: OutfitCollage(
              outfit: selection.outfit,
              preview: pair,
              previewStyle: widget.style,
              maxHeight: 300,
              onShoeTap: pair == null ? null : () => widget.onOpen(pair),
            ),
          ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 6,
            runSpacing: 4,
            children: [
              for (final style in selection.styles)
                ChoiceChip(
                  label: Text(style.label),
                  selected: widget.style == style,
                  onSelected: (_) {
                    if (style != widget.style) widget.onStyle(style);
                  },
                ),
            ],
          ),
          const SizedBox(height: 6),
          Text(widget.style.note, style: AppTextStyles.bodyMuted),
          if (widget.missing)
            const Padding(
              padding: EdgeInsets.only(top: 10),
              child: Text(
                'Не удалось подтвердить наличие или цену выбранной пары. Попробуйте обновить каталог.',
                style: AppTextStyles.body,
              ),
            ),
          if (pair != null) ...[
            const SizedBox(height: 14),
            SizedBox(
              height: 78,
              child: ListView.separated(
                key: ValueKey(widget.style),
                scrollDirection: Axis.horizontal,
                itemCount: widget.products.length,
                separatorBuilder: (_, _) => const SizedBox(width: 8),
                itemBuilder: (context, index) {
                  final product = widget.products[index];
                  final selected = pair.id == product.id;
                  return Semantics(
                    selected: selected,
                    button: true,
                    label:
                        '${product.title}, ${formatPriceAmount(product.price)} ₽',
                    child: InkWell(
                      key: ValueKey('pair-${product.id}'),
                      onTap: () => setState(() => _selected = product.id),
                      child: AnimatedContainer(
                        width: 86,
                        padding: const EdgeInsets.all(3),
                        duration: MediaQuery.disableAnimationsOf(context)
                            ? Duration.zero
                            : const Duration(milliseconds: 170),
                        decoration: BoxDecoration(
                          border: Border.all(
                            width: 2,
                            color: selected
                                ? AppColors.accent
                                : Colors.transparent,
                          ),
                          borderRadius: BorderRadius.circular(15),
                        ),
                        child: ClipRRect(
                          borderRadius: BorderRadius.circular(10),
                          child: ColoredBox(
                            color: const Color(0xfff6f3ef),
                            child: ProductFillImage(
                              imageUrl: product.galleryUrls.first,
                              fallbackImageUrls: product.galleryUrls,
                              showRetry: false,
                            ),
                          ),
                        ),
                      ),
                    ),
                  );
                },
              ),
            ),
            const SizedBox(height: 16),
            Text(
              [pair.brand, pair.title].where((s) => s.isNotEmpty).join(' · '),
              style: AppTextStyles.sectionTitle,
            ),
            const SizedBox(height: 6),
            Text(
              '${formatPriceAmount(pair.price)} ₽',
              style: AppTextStyles.price,
            ),
            const SizedBox(height: 4),
            Text(
              'Вместе с одеждой  ${formatPriceAmount(selection.clothingPrice + pair.price)} ₽',
              style: AppTextStyles.body,
            ),
            const SizedBox(height: 12),
            MerchantSizeSummary(product: pair),
            const SizedBox(height: 16),
            PrimaryButton(
              label: 'Открыть пару',
              icon: Icons.arrow_outward,
              onPressed: () => widget.onOpen(pair),
            ),
            const SizedBox(height: 8),
            if (widget.onBookmark != null) ...[
              SecondaryButton(
                key: const ValueKey('bookmark-pair'),
                label: widget.saving
                    ? 'Сохраняем…'
                    : pair.id == widget.bookmarkedId
                    ? 'Забыть пару'
                    : widget.bookmarkedId == null
                    ? 'Запомнить пару'
                    : 'Заменить выбранную пару',
                onPressed: widget.saving
                    ? null
                    : () => widget.onBookmark!(pair),
              ),
              const SizedBox(height: 8),
            ],
            Text(
              widget.onBookmark == null
                  ? 'В сохранённый образ входит только одежда.'
                  : 'Выбор хранится на этом телефоне. Откройте «Подобрать обувь» снова, чтобы увидеть пару с этими вещами.',
              style: AppTextStyles.bodyMuted,
            ),
          ],
        ],
      ),
    );
  }
}
