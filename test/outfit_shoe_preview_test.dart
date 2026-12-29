import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:modish/app.dart';
import 'package:modish/core/theme/app_theme.dart';
import 'package:modish/features/catalog/discovery_screen.dart';
import 'package:modish/features/catalog/shoe_bookmarks.dart';
import 'package:modish/features/outfits/shoe_styling.dart';
import 'package:modish/features/outfits/outfits_screen.dart';
import 'package:modish/features/products/models.dart';
import 'package:modish/features/products/product_detail_screen.dart';
import 'app_regressions_test.dart' show FakeApi;
import 'outfit_clothing_base_test.dart' show clothingBase;

Map<String, dynamic> _pair(
  String id, {
  String title = 'Лоферы',
  num price = 3200,
  String color = 'black',
}) => {
  'id': id,
  'title': title,
  'brand': 'Shop',
  'price': price,
  'currency': 'RUB',
  'image_url': 'https://placehold.co/$id.jpg',
  'category': 'обувь',
  'outfit_slot': 'shoes',
  'colors': [color],
  'catalogue_discovery': true,
  'size_verification': 'not_verified',
  'merchant_sizes': [
    {'raw_size': '38', 'availability': 'available', 'size_system': 'UNKNOWN'},
  ],
};

Map<String, dynamic> _page(List<Map<String, dynamic>> items) => {
  'mode': 'catalogue_discovery',
  'personalized': false,
  'size_verification': 'not_verified',
  'products': items,
  'has_more': false,
};

class _Api extends FakeApi {
  Completer<Map<String, dynamic>>? delayedDetail;
  final calls = <(String?, String?, int?)>[];
  final details = <String>[];
  bool unavailable = false;
  final saved = <String>[];
  @override
  Future<void> outfitsSave(String outfitId) async => saved.add(outfitId);

  @override
  Future<List<Map<String, dynamic>>> outfitsList({
    String? scenario,
    bool savedOnly = false,
  }) async => [
    for (final id in saved) {...clothingBase(), 'id': id, 'is_saved': true},
  ];
  Completer<Map<String, dynamic>>? deferred;
  @override
  Future<Map<String, dynamic>> catalogueDiscovery({
    int limit = 20,
    String? category,
    String? query,
    String? source,
    String? merchantSize,
    int? minPrice,
    int? maxPrice,
    String? cursor,
  }) async {
    calls.add((category, query, maxPrice));
    if (deferred != null) return deferred!.future;
    if (query == 'кеды') return _page([_pair('trainer', title: 'Кеды')]);
    if (query == 'туфли') return _page([]);
    return _page([
      _pair('a'),
      _pair('a'),
      if (!unavailable) _pair('b', price: 3450.50),
      _pair('budget', price: 5900),
      _pair('wrong', title: 'Сандалии'),
    ]);
  }

  @override
  Future<Map<String, dynamic>> catalogueDiscoveryProduct(String id) async {
    details.add(id);
    if (delayedDetail != null) return delayedDetail!.future;
    return _pair(id, price: unavailable ? 8900 : 3450.50);
  }
}

AppController _controller(_Api api) {
  final c = AppController(apiClient: api)
    ..activationStatus = {
      'recommendation_features': ['catalogue_discovery_v1'],
    }
    ..email = 'test@example.invalid'
    ..fitProfile = {'budget_max': 10000};
  addTearDown(api.dispose);
  addTearDown(c.dispose);
  return c;
}

const accept = ValueKey('catalogue-consent-accept');
Future<void> _tap(WidgetTester t, Finder f) async {
  await t.ensureVisible(f);
  await t.pump();
  await t.tap(f);
  await t.pumpAndSettle();
}

void main() {
  setUp(() {
    const channel = MethodChannel(
      'plugins.it_nomads.com/flutter_secure_storage',
    );
    final storage = <String, String>{};
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(channel, (call) async {
          final key = call.arguments['key'] as String;
          if (call.method == 'write') storage[key] = call.arguments['value'];
          if (call.method == 'delete') storage.remove(key);
          if (call.method == 'read') return storage[key];
          return null;
        });
  });
  testWidgets('Late shoe details cannot undo replacement, removal or logout', (
    t,
  ) async {
    final api = _Api();
    final c = _controller(api);
    final shoes = c.outfitShoes;
    final selection = ShoeSelection(clothingBase(), budget: 10000);
    final key = ShoeBookmarks.outfitKey(c.email, selection)!;
    for (final action in ['replace', 'remove', 'logout']) {
      await shoes.setPair(key, ShoeStyle.loafer, Product.fromApi(_pair('a')));
      api.details.clear();
      final gate = api.delayedDetail = Completer<Map<String, dynamic>>();
      final pending = shoes.restore(key, selection);
      await t.pump();
      expect(api.details, ['a']);
      if (action == 'replace') {
        await shoes.setPair(
          key,
          ShoeStyle.loafer,
          Product.fromApi(_pair('b', price: 3100.15)),
        );
      } else if (action == 'remove') {
        await shoes.remove(key);
      } else {
        await c.logout();
      }
      gate.complete(_pair('a'));
      await pending;
      final pair = shoes.pairFor(key, selection);
      expect(pair?.id, action == 'replace' ? 'b' : null);
      expect(
        ShoeSelection.total(selection.outfit, pair),
        action == 'replace' ? 7300.15 : 4200,
      );
      expect(shoes.hasChoice(key), action == 'replace');
    }
  });

  test('Style, weather, budget, identity and colour are outfit-specific', () {
    final look = clothingBase();
    final top = look['products']['top'];
    top['title'] = 'Куртка зимняя';
    expect(ShoeSelection.stylesFor(look), [ShoeStyle.boot]);
    top['title'] = 'Футболка';
    expect(ShoeSelection.stylesFor(look).first, ShoeStyle.sneaker);
    look['style_direction'] = 'evening';
    expect(ShoeSelection.stylesFor(look).first, ShoeStyle.pump);
    top['title'] = 'Пальто';
    expect(ShoeSelection.stylesFor(look).first, ShoeStyle.ankle);
    top['title'] = 'Блуза';
    top['colors'] = ['red'];
    look['style_direction'] = 'office';
    final selection = ShoeSelection(look, budget: 10000);
    expect(selection.styles.first, ShoeStyle.loafer);
    expect(selection.maxPrice, 5800);
    expect(
      ShoeBookmarks.keyFor('a', selection),
      isNot(ShoeBookmarks.keyFor('b', selection)),
    );
    expect(ShoeBookmarks.keyFor('', selection), isNull);
    expect(
      ShoeSelection.remainingBudget({...look, 'total_price': 4200.25}, 10000),
      5799,
    );
    final pairs = [
      _pair('a', color: 'pink'),
      _pair('b'),
      _pair('c', color: 'red'),
      _pair('d', title: 'Мужские лоферы'),
      _pair('e', title: 'Сандалии'),
      _pair('f', price: 5800.01),
      {..._pair('g'), 'availability_state': 'unavailable'},
      {..._pair('h'), 'outfit_slot': 'top'},
      {..._pair('i'), 'catalogue_discovery': false},
      {
        ..._pair('j'),
        'merchant_sizes': [
          {'raw_size': '39', 'availability': 'unavailable'},
        ],
      },
    ];
    expect(
      selection
          .arrange(pairs.map(Product.fromApi).toList(), ShoeStyle.loafer)
          .map((p) => p.id),
      ['c', 'b', 'a'],
    );
  });

  testWidgets(
    'Adding a pair saves the outfit, updates the total and preserves verified slots',
    (t) async {
      final api = _Api();
      final c = _controller(api);
      final look = clothingBase();
      await t.pumpWidget(
        MaterialApp(
          theme: AppTheme.dark,
          home: Scaffold(
            body: SingleChildScrollView(
              child: OutfitCard(controller: c, outfit: look),
            ),
          ),
        ),
      );
      await _tap(t, find.textContaining('Подобрать обувь'));
      expect(api.calls, isEmpty);
      expect(find.text('Размер не проверен'), findsOneWidget);
      await _tap(t, find.byKey(const ValueKey('catalogue-remember-consent')));
      expect(api.calls, isEmpty);
      await _tap(t, find.byKey(accept));
      expect(api.calls.single, ('shoes', 'лоферы', 5800));
      expect(find.byKey(const ValueKey('pair-a')), findsOneWidget);
      expect(find.byKey(const ValueKey('pair-wrong')), findsNothing);
      expect(find.byKey(const ValueKey('pair-budget')), findsNothing);
      await _tap(t, find.byKey(const ValueKey('pair-b')));
      expect(find.byKey(const ValueKey('preview-b')), findsOneWidget);
      expect(find.text('Вместе с одеждой  7650,50 ₽'), findsOneWidget);
      expect(find.text('Система размеров не указана'), findsOneWidget);
      await _tap(t, find.text('Добавить в образ'));
      expect(api.saved, [look['id']]);
      expect(find.text('3 вещи · 7650,50 ₽'), findsOneWidget);
      expect(find.byKey(const ValueKey('preview-b')), findsOneWidget);
      expect(find.textContaining('ЭСКИЗ'), findsNothing);
      await _tap(t, find.text('Размер уточните у магазина'));
      expect(find.byType(ProductDetailScreen), findsOneWidget);
      expect(api.details, ['b']);
      await _tap(t, find.byIcon(Icons.arrow_back));
      expect(look['products'].containsKey('shoes'), isFalse);
      expect(look['total_price'], 4200);
      api.unavailable = true;
      await _tap(t, find.text('Заменить пару'));
      expect(find.byKey(accept), findsNothing);
      expect(api.details, ['b', 'b']);
      expect(find.byKey(const ValueKey('preview-b')), findsNothing);
      expect(
        find.textContaining('Не удалось подтвердить наличие'),
        findsOneWidget,
      );
      await _tap(t, find.text('Кеды'));
      expect(find.byKey(const ValueKey('preview-trainer')), findsOneWidget);
      await _tap(t, find.text('Туфли'));
      expect(find.text('Пока ничего не найдено'), findsOneWidget);
      await t.pageBack();
      await t.pumpAndSettle();
      expect(find.text('2 вещи · 4200 ₽'), findsOneWidget);
      expect(find.byKey(const ValueKey('preview-b')), findsNothing);
      expect(t.takeException(), isNull);
    },
  );

  testWidgets('Product checks update the preview and the attached pair', (
    t,
  ) async {
    final api = _Api();
    final c = _controller(api)..acceptCatalogue();
    final look = clothingBase();
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: OutfitCard(controller: c, outfit: look),
          ),
        ),
      ),
    );
    await _tap(t, find.textContaining('Подобрать обувь'));
    expect(find.text('Вместе с одеждой  7400 ₽'), findsOneWidget);
    await _tap(t, find.text('Открыть пару'));
    await _tap(t, find.byIcon(Icons.arrow_back));
    expect(find.text('Вместе с одеждой  7650,50 ₽'), findsOneWidget);
    await _tap(t, find.text('Добавить в образ'));
    expect(find.text('3 вещи · 7650,50 ₽'), findsOneWidget);
    api.unavailable = true;
    await _tap(t, find.text('Размер уточните у магазина'));
    await _tap(t, find.byIcon(Icons.arrow_back));
    expect(find.text('2 вещи · 4200 ₽'), findsOneWidget);
    expect(find.textContaining('Не удалось подтвердить'), findsOneWidget);
    expect(api.details, ['a', 'a']);
  });

  testWidgets(
    'Restore by account and outfit, replace once, remove and reopen',
    (t) async {
      final api = _Api();
      final look = {...clothingBase(), 'is_saved': true};
      final selection = ShoeSelection(look, budget: 10000);
      final c = _controller(api);
      await ShoeBookmarks.put(
        ShoeBookmarks.outfitKey(c.email, selection)!,
        ShoeStyle.loafer,
        'b',
      );
      Future<void> show(
        AppController owner,
        Map<String, dynamic> outfit,
      ) async {
        await t.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: SingleChildScrollView(
                child: OutfitCard(controller: owner, outfit: outfit),
              ),
            ),
          ),
        );
        await t.pumpAndSettle();
      }

      await show(c, {...look, 'id': 'different'});
      await show(_controller(api)..email = 'other@example.invalid', look);
      expect(api.details, isEmpty);
      await show(c, look);
      expect(api.details, ['b']);
      expect(find.text('3 вещи · 7650,50 ₽'), findsOneWidget);
      await _tap(t, find.text('Заменить пару'));
      await _tap(t, find.byKey(accept));
      await _tap(t, find.byKey(const ValueKey('pair-a')));
      await _tap(t, find.byKey(const ValueKey('bookmark-pair')));
      expect(find.text('3 вещи · 7400 ₽'), findsOneWidget);
      expect(find.byKey(const ValueKey('preview-a')), findsOneWidget);
      expect(api.saved, isEmpty);
      await _tap(t, find.text('Каждый день'));
      expect(find.text('Итого: 7650,50 ₽'), findsOneWidget);
      expect(find.textContaining('ЭСКИЗ'), findsNothing);
      await _tap(t, find.text('Убрать обувь'));
      expect(find.text('Итого: 4200 ₽'), findsOneWidget);
      await _tap(t, find.byIcon(Icons.arrow_back));
      expect(find.text('2 вещи · 4200 ₽'), findsOneWidget);
      await ShoeBookmarks.put(
        ShoeBookmarks.outfitKey(c.email, selection)!,
        ShoeStyle.loafer,
        'a',
      );
      api.unavailable = true;
      await show(_controller(api), look);
      expect(api.details.last, 'a');
      expect(find.text('2 вещи · 4200 ₽'), findsOneWidget);
      expect(find.textContaining('Не удалось подтвердить'), findsOneWidget);
      await _tap(t, find.text('Убрать обувь'));
      api.unavailable = false;
      await show(_controller(api), look);
      expect(find.text('2 вещи · 4200 ₽'), findsOneWidget);
      expect(find.textContaining('ЭСКИЗ'), findsOneWidget);
      expect(find.text('Заменить пару'), findsNothing);
    },
  );

  testWidgets(
    'A legacy bookmark requires explicit addition and survives a restart',
    (t) async {
      final api = _Api();
      final c = _controller(api);
      final look = clothingBase();
      final selection = ShoeSelection(look, budget: 10000);
      await ShoeBookmarks.put(
        ShoeBookmarks.keyFor(c.email, selection)!,
        ShoeStyle.loafer,
        'b',
      );
      Widget page(AppController owner) => MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: OutfitCard(controller: owner, outfit: look),
          ),
        ),
      );
      await t.pumpWidget(page(c));
      await t.pumpAndSettle();
      expect(api.details, isEmpty);
      expect(find.textContaining('ЭСКИЗ'), findsOneWidget);
      await _tap(t, find.textContaining('Подобрать обувь'));
      await _tap(t, find.byKey(accept));
      expect(find.byKey(const ValueKey('preview-b')), findsOneWidget);
      await _tap(t, find.text('Добавить в образ'));
      await t.pumpWidget(const SizedBox.shrink());
      await t.pumpWidget(page(_controller(api)));
      await t.pumpAndSettle();
      expect(find.byKey(const ValueKey('preview-b')), findsOneWidget);
      expect(find.text('3 вещи · 7650,50 ₽'), findsOneWidget);
    },
  );

  testWidgets(
    'A late result cannot replace a different style, or survive logout',
    (t) async {
      final api = _Api();
      final c = _controller(api);
      final gate = Completer<Map<String, dynamic>>();
      api.deferred = gate;
      await t.pumpWidget(
        MaterialApp(
          home: DiscoveryScreen(
            controller: c,
            shoeSelection: ShoeSelection(clothingBase(), budget: 10000),
          ),
        ),
      );
      await t.tap(find.byKey(accept));
      await t.pump();
      await t.pump();
      expect(api.calls.length, 1);
      api.deferred = null;
      await _tap(t, find.text('Кеды'));
      gate.complete(_page([_pair('stale')]));
      await t.pumpAndSettle();
      expect(find.byKey(const ValueKey('preview-trainer')), findsOneWidget);
      expect(find.byKey(const ValueKey('pair-stale')), findsNothing);
      await c.logout();
      await t.pumpAndSettle();
      expect(find.byKey(const ValueKey('preview-trainer')), findsNothing);
      expect(find.textContaining('сменили аккаунт'), findsOneWidget);
    },
  );

  testWidgets(
    'Confirmed footwear is never replaced and exhausted budget cannot open the picker',
    (t) async {
      final api = _Api();
      final c = _controller(api);
      final look = clothingBase();
      look['products']['shoes'] = {'id': 'verified', 'title': 'Ботинки'};
      Widget card() => MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: OutfitCard(controller: c, outfit: look),
          ),
        ),
      );
      await t.pumpWidget(card());
      expect(find.textContaining('Подобрать обувь'), findsNothing);
      expect(find.textContaining('ЭСКИЗ'), findsNothing);
      look['products'].remove('shoes');
      c.fitProfile['budget_max'] = 4400;
      await t.pumpWidget(card());
      expect(find.textContaining('Подобрать обувь'), findsNothing);
      expect(find.text('На обувь осталось меньше 300 ₽.'), findsOneWidget);
      expect(api.calls, isEmpty);
    },
  );
}
