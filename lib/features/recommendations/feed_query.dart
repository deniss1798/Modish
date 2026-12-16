import '../../core/network/api_client.dart';
import '../products/models.dart';

/// Only known response codes produce copy. Never display arbitrary headers.
String? feedEmptyMessage(String? reason) => switch (reason) {
  'price_conflict' => 'Выбранные цены выходят за пределы бюджета подборки.',
  'size_unconfirmed' =>
    'Для подходящих вещей не удалось подтвердить ваш размер в наличии.',
  'filters' => 'Нет вещей вашего размера, которые подходят под все фильтры.',
  'occasion' => 'Среди подходящих вещей нет вариантов для этого случая.',
  'no_new_items' =>
    'Новых вариантов пока нет. Повторы и скрытые вещи не показываем.',
  'constraints' =>
    'Сейчас нет новых вещей, которые подходят по размеру, цене и условиям подборки.',
  _ => null,
};

/// A request owns its selections; later edits in a filter sheet cannot change it.
class FeedQuery {
  FeedQuery({
    this.scenario = 'daily',
    this.minPrice,
    this.maxPrice,
    List<String> categories = const [],
    List<String> sizes = const [],
    List<String> colors = const [],
  }) : categories = List.unmodifiable(categories),
       sizes = List.unmodifiable(sizes),
       colors = List.unmodifiable(colors);

  final String scenario;
  final int? minPrice;
  final int? maxPrice;
  final List<String> categories;
  final List<String> sizes;
  final List<String> colors;

  Future<List<FeedCard>> fetch(
    ApiClient api, {
    required Iterable<String> excludeIds,
    void Function(String reason)? onEmpty,
  }) async {
    final rows = await api.productFeed(
      limit: 30,
      scenario: scenario,
      minPrice: minPrice,
      maxPrice: maxPrice,
      categories: categories,
      sizes: sizes,
      colors: colors,
      excludeIds: excludeIds.toSet().toList(),
      onEmpty: onEmpty,
    );
    return rows.map(FeedCard.fromApi).toList();
  }
}

/// Call at response time with the latest queue/history, so a slow refill or
/// rerank never restores a card dismissed while the request was in flight.
List<FeedCard> mergeFeedCards(
  Iterable<FeedCard> cards, {
  required Set<String> dismissedKeys,
}) {
  final seen = {...dismissedKeys};
  return cards.where((card) {
    final keys = card.product.identityKeys;
    if (keys.any(seen.contains)) return false;
    seen.addAll(keys);
    return true;
  }).toList();
}
