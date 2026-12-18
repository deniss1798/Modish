import '../products/models.dart';

/// Style suggestions are illustrations. A merchant offer belongs exclusively
/// to the opt-in catalogue, never to the list of verified outfit items.
enum ShoeStyle {
  loafer('Лоферы', 'Чёткая линия лоферов поддержит строгий силуэт.'),
  pump('Туфли', 'Лаконичный мыс и каблук подчеркнут линию ног.'),
  sneaker('Кеды', 'Светлая подошва добавит лёгкости на каждый день.'),
  boot(
    'Ботинки',
    'Закрытая пара на плотной подошве уравновесит объёмный верх.',
  ),
  ankle('Ботильоны', 'Узкое голенище сохранит плавную линию силуэта.');

  const ShoeStyle(this.label, this.note);
  final String label;
  final String note;
}

class ShoeSelection {
  ShoeSelection(this.outfit, {required num? budget})
    : maxPrice = remainingBudget(outfit, budget),
      styles = stylesFor(outfit);

  final Map<String, dynamic> outfit;
  final int? maxPrice;
  final List<ShoeStyle> styles;

  static num total(Map<String, dynamic> outfit, Product? pair) {
    final base = (outfit['total_price'] as num?) ?? 0;
    return ((base * 100).round() + ((pair?.price ?? 0) * 100).round()) / 100;
  }

  static int? remainingBudget(Map<String, dynamic> outfit, num? budget) {
    final total = outfit['total_price'];
    if (budget == null ||
        !budget.isFinite ||
        budget <= 0 ||
        total is! num ||
        !total.isFinite ||
        total <= 0) {
      return null;
    }
    return (budget - total).floor().clamp(0, 25000);
  }

  static List<ShoeStyle> stylesFor(Map<String, dynamic> outfit) {
    final products = outfit['products'] as Map? ?? {};
    final garments = products.values
        .whereType<Map>()
        .map((p) => "${p['title']} ${p['season']} ${p['material']}")
        .join(' ')
        .toLowerCase();
    final occasion = outfit['style_direction'];
    final formal = const {
      'evening',
      'restaurant',
      'date',
      'party',
      'wedding',
    }.contains(occasion);
    if (RegExp('зим|winter|пухов|утепл|шуб|дубл[её]н').hasMatch(garments)) {
      return const [ShoeStyle.boot];
    }
    if (RegExp('пальто|тренч|шерст|осен|autumn|куртк').hasMatch(garments)) {
      return formal || occasion == 'office' || garments.contains('юбк')
          ? const [ShoeStyle.ankle, ShoeStyle.boot]
          : const [ShoeStyle.boot, ShoeStyle.ankle];
    }
    if (formal) return const [ShoeStyle.pump, ShoeStyle.ankle];
    if (occasion == 'office') return const [ShoeStyle.loafer, ShoeStyle.pump];
    if (RegExp('джинс|деним|худи|футболк|шорт').hasMatch(garments) ||
        occasion == 'vacation') {
      return const [ShoeStyle.sneaker, ShoeStyle.loafer];
    }
    return const [ShoeStyle.loafer, ShoeStyle.sneaker, ShoeStyle.pump];
  }

  bool accepts(Product p, ShoeStyle style) {
    final title = p.title.trim().toLowerCase();
    final state = p.recommendationFacts['availability_state'];
    if (state != null && state != 'available') return false;
    if (style != ShoeStyle.boot &&
        style != ShoeStyle.ankle &&
        RegExp('утепл|мехов|зимн').hasMatch(title)) {
      return false;
    }
    if (!styles.contains(style) ||
        p.outfitSlot != 'shoes' ||
        !p.catalogueDiscovery ||
        p.sizeVerification != 'not_verified' ||
        p.id.trim().isEmpty ||
        p.id == 'null' ||
        title.isEmpty ||
        p.galleryUrls.isEmpty ||
        !{'RUB', 'RUR'}.contains(p.currency) ||
        !p.price.isFinite ||
        p.price < 300 ||
        p.price > (maxPrice ?? 25000) ||
        p.merchantSizes.isNotEmpty &&
            p.merchantSizes.every((s) => s.availability == 'unavailable')) {
      return false;
    }
    // Guard against wrong-gender and non-shoe stock mislabelled by the feed.
    if (RegExp(
      'мужск|детск|мальчик|девоч|домашн|тапоч|пляж|дутики|сандал|шл[её]п|сабо|босонож|резинов|стельк|чехол',
    ).hasMatch(title)) {
      return false;
    }
    return switch (style) {
      ShoeStyle.loafer => RegExp('лофер|loafer').hasMatch(title),
      ShoeStyle.pump => RegExp('туфл|лодочк|pump').hasMatch(title),
      ShoeStyle.sneaker => RegExp('кеды|кедов').hasMatch(title),
      ShoeStyle.boot =>
        RegExp('ботинк|boots').hasMatch(title) && !title.contains('полуботин'),
      ShoeStyle.ankle => RegExp('ботильон|ankle[ -]boot').hasMatch(title),
    };
  }

  /// Prefer quiet colours or a repeated garment hue, then preserve API order.
  List<Product> arrange(List<Product> pairs, ShoeStyle style) {
    final products = outfit['products'] as Map? ?? {};
    final palette = products.values
        .whereType<Map>()
        .expand((p) => (p['colors'] as List? ?? []).whereType<String>())
        .map((c) => c.toLowerCase())
        .toSet();
    final matching = <Product>[], neutral = <Product>[], other = <Product>[];
    for (final p in pairs) {
      if (!accepts(p, style)) continue;
      final colors = p.colors.map((c) => c.toLowerCase());
      if (colors.any(palette.contains)) {
        matching.add(p);
      } else if (RegExp(
        'black|white|cream|grey|beige|brown|navy|черн|чёрн|белы|беж|коричнев|серый',
      ).hasMatch(
        '${colors.join(" ")} ${p.colorOriginal ?? ""}'.toLowerCase(),
      )) {
        neutral.add(p);
      } else {
        other.add(p);
      }
    }
    return [...matching, ...neutral, ...other];
  }
}
