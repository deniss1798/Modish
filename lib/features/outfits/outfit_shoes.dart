import 'package:flutter/foundation.dart';
import '../../core/network/api_client.dart';
import '../catalog/shoe_bookmarks.dart';
import '../products/models.dart';
import 'shoe_styling.dart';

/// Explicit choices are kept apart from verified recommendations. A refresh
/// can change a price, but must never undo a newer choice or account change.
class OutfitShoes extends ChangeNotifier {
  OutfitShoes(this.api);
  final ApiClient api;
  final _pairs = <String, (ShoeStyle, String, Product?)>{};
  final _requests = <String, Object>{};
  final _writing = <String>{};

  Product? pairFor(String? key, ShoeSelection selection) {
    final entry = _pairs[key];
    final product = entry?.$3;
    return product != null && selection.accepts(product, entry!.$1)
        ? product
        : null;
  }

  bool hasChoice(String? key) => _pairs.containsKey(key);

  Future<void> restore(String key, ShoeSelection selection) async {
    if (_requests.containsKey(key) || _writing.contains(key)) return;
    final request = _requests[key] = Object();
    try {
      final saved = await ShoeBookmarks.read(key, selection);
      if (saved == null || _requests[key] != request) return;
      Product? pair;
      try {
        final data = await api.catalogueDiscoveryProduct(saved.$2);
        final product = Product.fromApi(data);
        if (product.id == saved.$2) pair = product;
      } catch (_) {
        // Keep the association for retry, never quote an unconfirmed price.
      }
      if (_requests[key] != request) return;
      _pairs[key] = (saved.$1, saved.$2, pair);
      notifyListeners();
    } finally {
      if (_requests[key] == request) _requests.remove(key);
    }
  }

  // A checked result from the picker also refreshes the underlying card.
  void rechecked(String key, String id, Product? product) {
    final entry = _pairs[key];
    if (entry == null || _writing.contains(key) || entry.$2 != id) {
      return;
    }
    _requests.remove(key);
    _pairs[key] = (entry.$1, id, product?.id == id ? product : null);
    notifyListeners();
  }

  Future<void> setPair(String key, ShoeStyle style, Product? pair) async {
    if (!_writing.add(key)) throw StateError('Already saving');
    final request = _requests[key] = Object();
    try {
      await ShoeBookmarks.put(key, style, pair?.id);
      if (_requests[key] != request) return;
      if (pair == null) {
        _pairs.remove(key);
      } else {
        _pairs[key] = (style, pair.id, pair);
      }
      notifyListeners();
    } finally {
      if (_requests[key] == request) _requests.remove(key);
      _writing.remove(key);
    }
  }

  Future<void> remove(String key) => setPair(key, _pairs[key]!.$1, null);

  void clear() {
    _requests.clear();
    _pairs.clear();
  }

  @override
  void dispose() {
    clear();
    super.dispose();
  }
}
