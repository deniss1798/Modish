import 'package:flutter/material.dart';
import '../../core/widgets/product_image.dart';
import '../../core/theme/app_text_styles.dart';
import '../products/models.dart';
import 'outfit_presentation.dart';
import 'shoe_sketch.dart';
import 'shoe_styling.dart';

/// The optional catalogue preview is transient and never mutates the outfit.
class OutfitCollage extends StatelessWidget {
  const OutfitCollage({
    super.key,
    required this.outfit,
    this.preview,
    this.previewStyle,
    this.onShoeTap,
    this.maxHeight = 344,
  });
  final Map<String, dynamic> outfit;
  final Product? preview;
  final ShoeStyle? previewStyle;
  final VoidCallback? onShoeTap;
  final double maxHeight;

  @override
  Widget build(BuildContext context) {
    final products = outfit['products'] as Map? ?? {};
    final idea = isClothingBaseOutfit(outfit);
    final items = outfitSlots(
      Map<String, dynamic>.from(products),
      includeMissingShoes: false,
    ).where((slot) => products[slot.$1] is Map).toList();
    Widget photo((String, IconData, String) slot) {
      final item = products[slot.$1] as Map;
      final url = '${item['image_url'] ?? ''}';
      return Semantics(
        label: '${item['title'] ?? ''}',
        image: true,
        child: ColoredBox(
          color: const Color(0xffefeae4),
          child: Stack(
            fit: StackFit.expand,
            children: [
              url.isEmpty
                  ? Center(
                      child: Icon(
                        slot.$2,
                        color: const Color(0xff826e58),
                        size: 32,
                      ),
                    )
                  : ProductFillImage(
                      imageUrl: url,
                      showRetry: false,
                      fallbackImageUrls: (item['image_urls'] as List? ?? [])
                          .whereType<String>()
                          .toList(),
                    ),
              Positioned(
                bottom: 8,
                left: 8,
                right: 8,
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: DecoratedBox(
                    decoration: BoxDecoration(
                      color: const Color(0xc61e1915),
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Padding(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 9,
                        vertical: 4,
                      ),
                      child: Text(
                        slot.$3,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: AppTextStyles.caption.copyWith(
                          color: const Color(0xfffff5e4),
                          fontWeight: FontWeight.w500,
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),
      );
    }

    final tiles = items.map(photo).toList();
    if (idea) {
      final pair = preview;
      final style = previewStyle ?? ShoeSelection.stylesFor(outfit).first;
      final tile = pair == null
          ? Stack(
              fit: StackFit.expand,
              children: [
                ShoeSketch(style: style),
                Positioned(
                  bottom: 6,
                  left: 6,
                  right: 6,
                  child: FittedBox(
                    fit: BoxFit.scaleDown,
                    child: Text(
                      'ЭСКИЗ  ·  ${style.label.toUpperCase()}',
                      style: AppTextStyles.chip.copyWith(
                        fontSize: 10,
                        letterSpacing: 1,
                        color: const Color(0xff513927),
                      ),
                    ),
                  ),
                ),
              ],
            )
          : ColoredBox(
              color: const Color(0xfff6f3ef),
              child: ProductFillImage(
                key: ValueKey('preview-${pair.id}'),
                imageUrl: pair.galleryUrls.first,
                fallbackImageUrls: pair.galleryUrls,
                showRetry: false,
              ),
            );
      tiles.add(
        GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTap: onShoeTap,
          child: Semantics(
            button: onShoeTap != null,
            label: pair == null
                ? '${style.label}. Идея для образа'
                : '${pair.title}. Размер не проверен',
            child: tile,
          ),
        ),
      );
    }
    if (tiles.isEmpty) return const SizedBox.shrink();
    return LayoutBuilder(
      builder: (context, bounds) => SizedBox(
        height: (bounds.maxWidth * .88).clamp(150.0, maxHeight),
        child: ColoredBox(
          color: const Color(0xfffcf8f2),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(flex: 59, child: tiles.first),
              if (tiles.length > 1) ...[
                const SizedBox(width: 2),
                Expanded(
                  flex: 41,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      for (var i = 1; i < tiles.length; i++) ...[
                        if (i > 1) const SizedBox(height: 2),
                        Expanded(flex: i == 1 ? 56 : 44, child: tiles[i]),
                      ],
                    ],
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
