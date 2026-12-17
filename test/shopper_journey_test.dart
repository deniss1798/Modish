import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:modish/app.dart';
import 'package:modish/core/theme/app_theme.dart';
import 'package:modish/features/catalog/discovery_screen.dart';
import 'package:modish/features/catalog/search_screen.dart';
import 'package:modish/features/onboarding/welcome_screen.dart';
import 'package:modish/features/outfits/outfits_screen.dart';
import 'package:modish/features/recommendations/feed_screen.dart';
import 'package:modish/features/products/models.dart' show FeedCard;
import 'package:modish/features/recommendations/saved_screen.dart';
import 'package:modish/features/recommendations/stylist_home.dart';
import 'package:modish/features/shopping/shopping_task_screen.dart';
import 'app_regressions_test.dart' show product;
import 'feed_history_test.dart' show MemoryHistory;
import 'outfit_clothing_base_test.dart' show clothingBase;
import 'shopping_task_test.dart' show ExtendedStylistApi, response;

class _JourneyApi extends ExtendedStylistApi {
  @override
  Future<Map<String, dynamic>> fitProfileMe() async => {'budget_max': 25000};

  final created = <String>[];
  final scenarios = <String>[];

  @override
  Future<List<Map<String, dynamic>>> outfitsGenerate({
    int count = 3,
    String scenario = 'daily',
  }) async {
    scenarios.add(scenario);
    return outfitsList();
  }

  @override
  Future<List<Map<String, dynamic>>> outfitsList({
    String? scenario,
    bool savedOnly = false,
  }) async => savedOnly || scenarios.isEmpty
      ? []
      : [
          {...clothingBase(), 'style_direction': scenarios.last},
        ];
  final undoIds = <String>[];

  @override
  Future<Map<String, dynamic>> createShoppingIntent(
    String text,
    String requestId,
  ) async {
    created.add(text);
    keys.add(requestId);
    if (text == 'Образ в офис') {
      return {
        'id': 'office',
        'text': text,
        'version': 1,
        'state': 'ready',
        'effective_budget_max': 16000,
        'constraints': {'intent_type': 'outfit', 'occasion': 'office'},
        'outfits': [clothingBase()],
      };
    }
    final data = response();
    data['products'][0]['product']['price'] = 6600;
    return data;
  }

  @override
  Future<Map<String, dynamic>> refineShoppingIntent(
    String id,
    String text,
    int version, {
    String? referenceProductId,
    String? referenceOutfitId,
  }) async {
    expect(referenceProductId, 'p1');
    expect(text, 'Дешевле');
    return response(version: 2, maximum: 5280);
  }

  @override
  Future<Map<String, dynamic>> recordRecommendationEvent({
    required String eventType,
    String? productId,
    String? outfitId,
    Map<String, dynamic>? meta,
  }) async => {'undo_id': 'undo-price'};

  @override
  Future<void> undoSwipe(String id) async => undoIds.add(id);
}

AppController _controller(_JourneyApi api) {
  final c = AppController(apiClient: api, feedHistory: MemoryHistory())
    ..activationStatus = {
      'recommendation_features': [
        'stylist_v2',
        'intent_clothing_base_v1',
        'shopping_intent_v1',
        'catalogue_discovery_v1',
        'context_v1',
      ],
    }
    ..fitProfile = {'budget_max': 25000};
  addTearDown(api.dispose);
  addTearDown(c.dispose);
  return c;
}

Future<void> _show(WidgetTester t, Widget child) async {
  t.view.devicePixelRatio = 1;
  t.view.physicalSize = const Size(360, 720);
  addTearDown(t.view.reset);
  await t.pumpWidget(
    MaterialApp(
      theme: AppTheme.dark,
      home: Scaffold(body: child),
    ),
  );
  await t.pumpAndSettle();
}

Future<void> _tap(WidgetTester t, Finder f) async {
  await t.ensureVisible(f);
  await t.pumpAndSettle();
  await t.tap(f);
  await t.pumpAndSettle();
}

void main() {
  test('Build18 size reasons keep verified units and omit internal names', () {
    final card = FeedCard.fromApi({
      'product': product('old'),
      'reasons': [
        'Похожий вкус вы уже выбирали',
        'Есть размер L LETTER · в бюджете до 25000 ₽',
        'Размер LETTER M указан в наличии',
        'Размер EU 38 указан в наличии',
      ],
    });
    expect(card.reasons, [
      'Ваш размер L · в бюджете до 25000 ₽',
      'Ваш размер M',
      'Размер EU 38 указан в наличии',
    ]);
  });

  testWidgets(
    'Build18 opens the working outfits route and generates office looks',
    (t) async {
      final api = _JourneyApi();
      final c = _controller(api)
        ..activationStatus = {
          'recommendation_features': ['stylist_v2', 'shopping_intent_v1'],
        };
      await _show(t, StylistHome(controller: c));
      await _tap(t, find.text('В офис'));
      expect(api.scenarios, ['office']);
      expect(api.created, isEmpty);
      expect(find.byType(OutfitCard), findsOneWidget);
      expect(find.text('Пока нет образов'), findsNothing);
    },
  );

  testWidgets(
    'A visitor can inspect a sample without an account, including in landscape',
    (t) async {
      final c = _controller(_JourneyApi());
      await _show(t, WelcomeScreen(controller: c));
      await _tap(t, find.text('Посмотреть пример образа'));
      expect(find.text('Из офиса на ужин'), findsOneWidget);
      t.view.physicalSize = const Size(720, 360);
      await t.pumpAndSettle();
      await _tap(t, find.text('Вернуться'));
      expect(find.text('Войти'), findsOneWidget);
      expect(t.takeException(), isNull);
    },
  );

  for (final home in [false, true]) {
    testWidgets(
      'Search starts clean and keeps history and catalogue access, home=$home',
      (t) async {
        final api = _JourneyApi();
        final c = _controller(api);
        c.shoppingTask.result = response();
        await _show(
          t,
          home ? StylistHome(controller: c) : FeedScreen(controller: c),
        );
        await _tap(t, find.byTooltip('Поиск'));
        expect(c.shoppingTask.result, isNull);
        expect(find.byTooltip('История запросов'), findsOneWidget);
        expect(api.closures, isEmpty);
        await _tap(t, find.text('Поиск по каталогу'));
        expect(find.byType(SearchScreen), findsOneWidget);
      },
    );
  }

  testWidgets(
    'Office from home labels the base and deducts clothing from the request cap',
    (t) async {
      final api = _JourneyApi();
      final c = _controller(api);
      await _show(t, StylistHome(controller: c));
      await _tap(t, find.text('В офис'));
      expect(api.created, ['Образ в офис']);
      expect(find.text('Основа образа · без обуви'), findsOneWidget);
      final button = find.text('Подобрать обувь до 11800 ₽');
      await t.scrollUntilVisible(
        button,
        220,
        scrollable: find.byType(Scrollable).first,
      );
      await _tap(t, find.text('Обувь у меня есть'));
      expect(find.byType(DiscoveryScreen), findsNothing);
      await _tap(t, find.text('Со своей обувью · Изменить'));
      await _tap(t, button);
      expect(
        t
            .widget<DiscoveryScreen>(find.byType(DiscoveryScreen))
            .shoeSelection
            ?.maxPrice,
        11800,
      );
      expect(find.text('Размер не проверен'), findsOneWidget);
      expect(t.takeException(), isNull);
    },
  );

  testWidgets(
    'Cheaper explains the limit and restores a fresh original search',
    (t) async {
      final api = _JourneyApi();
      final c = _controller(api);
      await c.shoppingTask.submit('Брюки в офис до 7000');
      await _show(t, ShoppingTaskScreen(controller: c));
      await _tap(t, find.text('Дешевле этой'));
      expect(find.text('До 5280 ₽'), findsOneWidget);
      expect(find.textContaining('20% от цены вещи (6600 ₽)'), findsOneWidget);
      await _tap(t, find.text('Вернуть исходные условия'));
      expect(api.keys.toSet().length, 2);
      expect(find.text('До 7000 ₽'), findsOneWidget);
      await _tap(t, find.text('Новый поиск'));
      expect(c.shoppingTask.result, isNull);
      expect(
        t
            .widget<TextField>(find.byKey(const ValueKey('shopping-request')))
            .controller!
            .text,
        isEmpty,
      );
    },
  );

  testWidgets(
    'Saved follows new bookmarks after mount and can start an anchored look',
    (t) async {
      final api = _JourneyApi();
      final c = _controller(api);
      await _show(t, SavedScreen(controller: c));
      c.savedOutfits = [clothingBase()];
      c.setTab(2);
      await t.pumpAndSettle();
      expect(find.byType(OutfitCard), findsOneWidget);
      await _tap(t, find.text('Вещи · 0'));
      c.setTab(2);
      await t.pumpAndSettle();
      expect(find.text('Здесь будут ваши вещи'), findsOneWidget);
      c.setTab(0);
      c.setTab(2);
      await t.pumpAndSettle();
      expect(find.byType(OutfitCard), findsOneWidget);
      c.savedProductRows = [
        {
          'product': {
            ...product('shirt'),
            'outfit_slot': 'top',
            'image_url': '',
          },
        },
      ];
      c.setTab(2);
      await t.pumpAndSettle();
      await _tap(t, find.text('Собрать образ с этой вещью'));
      expect(api.anchored, ['shirt']);
      expect(t.takeException(), isNull);
    },
  );

  testWidgets(
    'A price dislike prefers a cheaper card and supports undo and a temporary filter',
    (t) async {
      final api = _JourneyApi()
        ..rows = [
          for (final price in [
            6600,
            7200,
            4800,
            8000,
            9000,
            10000,
            12000,
            13000,
            14000,
            15000,
          ])
            {
              'product': {...product('p$price'), 'price': price},
            },
        ];
      final c = _controller(api);
      await _show(t, const SizedBox());
      await c.applyFeedFilters(
        scenario: 'office',
        minPrice: 2000,
        categories: ['tops'],
        colors: ['Белый'],
        sizes: ['L'],
      );
      await c.sendProductEvent(
        t.element(find.byType(Scaffold)),
        'p6600',
        'dislike',
        meta: {'reason': 'too_expensive'},
      );
      expect(c.currentProduct?.product.id, 'p4800');
      await c.undoSwipe();
      expect(c.currentProduct?.product.id, 'p6600');
      expect(api.undoIds, ['undo-price']);
      await c.limitFeedPrice(6599);
      expect(api.lastFilters['max'], 6599);
      expect(api.lastFilters['min'], 2000);
      expect(api.lastFilters['categories'], ['tops']);
      expect(api.lastFilters['colors'], ['Белый']);
      expect(api.lastFilters['sizes'], ['L']);
      expect(api.lastFilters['scenario'], 'office');
      expect(c.fitProfile['budget_max'], 25000);
    },
  );
}
