import 'dart:convert';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import '../outfits/shoe_styling.dart';

/// Store only merchant product identifiers and the style. Price, image and
/// availability must be fetched again, with consent, before showing the pair.
class ShoeBookmarks {
  static const _storage = FlutterSecureStorage(
    aOptions: AndroidOptions(encryptedSharedPreferences: true),
  );

  static String? keyFor(String account, ShoeSelection selection) =>
      _key(account, selection, null);

  static String? outfitKey(String account, ShoeSelection selection) {
    final id = selection.outfit['id'];
    if (id is! String || id.trim().isEmpty) return null;
    return _key(account, selection, id);
  }

  static String? _key(
    String account,
    ShoeSelection selection,
    String? outfitId,
  ) {
    final products = selection.outfit['products'] as Map? ?? {};
    final ids =
        products.values.whereType<Map>().map((p) => '${p['id'] ?? ''}').toList()
          ..sort();
    if (account.trim().isEmpty || ids.isEmpty || ids.contains('')) return null;
    final identity = [
      account.trim().toLowerCase(),
      if (outfitId != null) outfitId else selection.outfit['style_direction'],
      ...ids,
    ];
    final version = outfitId == null ? 1 : 2;
    return 'modish_shoe_v${version}_${base64Url.encode(utf8.encode(jsonEncode(identity)))}';
  }

  static Future<(ShoeStyle, String)?> read(
    String key,
    ShoeSelection selection,
  ) async {
    try {
      final raw = await _storage.read(key: key);
      if (raw == null) return null;
      final data = jsonDecode(raw) as Map;
      final style = selection.styles
          .where((s) => s.name == data['style'])
          .firstOrNull;
      final id = data['id'];
      if (style == null ||
          id is! String ||
          !RegExp(r'^[a-zA-Z0-9_-]{1,128}$').hasMatch(id)) {
        return null;
      }
      return (style, id);
    } catch (_) {
      return null;
    }
  }

  static Future<void> put(String key, ShoeStyle style, String? id) => id == null
      ? _storage.delete(key: key)
      : _storage.write(
          key: key,
          value: jsonEncode({'style': style.name, 'id': id}),
        );
}
