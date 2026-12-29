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
  final reactions = <String>[];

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
  }) async {
    if (eventType == 'like' || eventType == 'skip') {
      reactions.add('$eventType:$productId');
    }
    return {'undo_id': 'undo-price'};
  }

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
    'Swipes on the photo advance the feed even with multiple images',
    (t) async {
      final api = _JourneyApi();
      final c = _controller(api)
        ..productFeed = [
          for (var i = 0; i < 12; i++)
            FeedCard.fromApi({
              'product': {
                ...product('p$i'),
                if (i == 0) 'image_urls': ['https://placehold.co/second.png'],
              },
            }),
        ];
      await _show(t, HomeScreen(controller: c));
      final photo = find.byKey(const ValueKey('feed-product-photo'));
      expect(find.text('1 / 2'), findsOneWidget);
      await _tap(t, find.byTooltip('Следующее фото'));
      expect(find.text('2 / 2'), findsOneWidget);
      expect(api.reactions, isEmpty);
      await t.timedDrag(
        photo,
        const Offset(150, 0),
        const Duration(milliseconds: 220),
      );
      await t.pump(const Duration(milliseconds: 220));
      await t.pumpAndSettle();
      expect(api.reactions, ['like:p0']);
      expect(c.currentProduct?.product.id, 'p1');
      await t.timedDrag(
        photo,
        const Offset(-150, 0),
        const Duration(milliseconds: 220),
      );
      await t.pump(const Duration(milliseconds: 220));
      await t.pumpAndSettle();
      expect(api.reactions, ['like:p0', 'skip:p1']);
      expect(c.currentProduct?.product.id, 'p2');
      await _tap(t, find.byTooltip('Отменить свайп'));
      expect(c.currentProduct?.product.id, 'p1');
      expect(api.created, isEmpty);
    },
  );

  testWidgets('Build18 generates missing office looks in the outfits tab', (
    t,
  ) async {
    final api = _JourneyApi();
    final c = _controller(api)
      ..activationStatus = {
        'recommendation_features': ['stylist_v2', 'shopping_intent_v1'],
      };
    c.setTab(1);
    await _show(t, OutfitsScreen(controller: c));
    await _tap(t, find.text('В офис'));
    expect(api.scenarios, ['office']);
    expect(api.created, isEmpty);
    expect(find.byType(OutfitCard), findsOneWidget);
    expect(find.text('Пока нет образов'), findsNothing);
  });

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

  testWidgets('Feed search opens the catalogue without clearing the stylist', (
    t,
  ) async {
    final api = _JourneyApi();
    final c = _controller(api);
    final previous = response();
    c.shoppingTask.result = previous;
    await _show(t, FeedScreen(controller: c));
    expect(find.byKey(const ValueKey('open-shopping-intent')), findsNothing);
    await _tap(t, find.byTooltip('Поиск'));
    expect(find.byType(SearchScreen), findsOneWidget);
    expect(find.byType(ShoppingTaskScreen), findsNothing);
    expect(c.shoppingTask.result, same(previous));
    expect(api.closures, isEmpty);
  });

  testWidgets(
    'Stylist in outfits starts clean with history and catalogue access',
    (t) async {
      final api = _JourneyApi();
      final c = _controller(api)..setTab(1);
      c.shoppingTask.result = response();
      await _show(t, OutfitsScreen(controller: c));
      await _tap(t, find.text('Подобрать со стилистом'));
      expect(find.byType(ShoppingTaskScreen), findsOneWidget);
      expect(c.shoppingTask.result, isNull);
      expect(find.byTooltip('История запросов'), findsOneWidget);
      expect(api.closures, isEmpty);
      await _tap(t, find.text('Поиск по каталогу'));
      expect(find.byType(SearchScreen), findsOneWidget);
    },
  );

  testWidgets(
    'Office from the stylist labels the base and deducts clothing from the request cap',
    (t) async {
      final api = _JourneyApi();
      final c = _controller(api);
      c.setTab(1);
      await _show(t, OutfitsScreen(controller: c));
      await _tap(t, find.text('Подобрать со стилистом'));
      await _tap(t, find.widgetWithText(ActionChip, 'В офис'));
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
