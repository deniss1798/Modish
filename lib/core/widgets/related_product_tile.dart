import 'package:flutter/material.dart';

import '../presentation/price_format.dart';
import '../theme/app_text_styles.dart';
import 'product_image.dart';

/// A complement stays identifiable even when its photo cannot be loaded.
class RelatedProductTile extends StatelessWidget {
  const RelatedProductTile({
    super.key,
    required this.title,
    required this.imageUrl,
    required this.price,
    required this.currency,
    required this.onTap,
  });

  final String title;
  final String imageUrl;
  final num price;
  final String currency;
  final VoidCallback onTap;

  static double widthFor(BuildContext context) =>
      120 + MediaQuery.textScalerOf(context).scale(88);

  static double heightFor(BuildContext context) =>
      26 +
      (MediaQuery.textScalerOf(context).scale(13) * 2.6).ceilToDouble() +
      (MediaQuery.textScalerOf(context).scale(12) * 1.3).ceilToDouble();

  @override
  Widget build(BuildContext context) {
    final name = title.trim().isEmpty ? 'Товар' : title;
    final symbol = {'RUB', 'RUR'}.contains(currency) ? '₽' : currency;
    final priceLabel = '${formatPriceAmount(price)} $symbol';
    return Semantics(
      button: true,
      label: 'Открыть $name, $priceLabel',
      onTap: onTap,
      child: ExcludeSemantics(
        child: InkWell(
          onTap: onTap,
          borderRadius: BorderRadius.circular(12),
          child: Container(
            width: widthFor(context),
            padding: const EdgeInsets.all(5),
            decoration: BoxDecoration(
              color: const Color(0xff1e1b19),
              border: Border.all(color: const Color(0xff36302a)),
              borderRadius: BorderRadius.circular(15),
            ),
            child: Row(
              children: [
                ClipRRect(
                  borderRadius: BorderRadius.circular(10),
                  child: SizedBox(
                    width: MediaQuery.textScalerOf(
                      context,
                    ).scale(45).clamp(46, 70),
                    height: double.infinity,
                    child: ColoredBox(
                      color: const Color(0xffece6de),
                      child: ProductFillImage(
                        imageUrl: imageUrl,
                        showRetry: false,
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        name,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: AppTextStyles.body.copyWith(
                          fontSize: 13,
                          height: 1.3,
                          fontWeight: FontWeight.w500,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        priceLabel,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: AppTextStyles.price.copyWith(
                          fontSize: 12,
                          height: 1.3,
                          color: const Color(0xffe6c9a7),
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 4),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
