import 'dart:async';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:modish/app.dart';
import 'package:modish/features/onboarding/onboarding_v2_screen.dart';
import 'package:modish/features/recommendations/feed_screen.dart';
import 'app_regressions_test.dart' show FakeApi, product;
import 'support/fixture_http.dart';

class ActivationApi extends FakeApi {
  Map<String, double?>? submittedMeasurements;
  int rated = 0;
  bool expensiveFirst = false;
  int deckCalls = 0;
  int completeCalls = 0;
  int swipeCalls = 0;
  bool feedbackFails = false;
  bool hasLikes = true;
  List<String>? completionFeatures;
  Completer<void>? swipeGate;
  final views = <String>[];
  @override
  Future<void> activationPreferences({
    required String genderTarget,
    required String ageGroup,
    required String clothingSize,
    required String shoeSize,
    required List<String> styles,
    required String priceSegment,
    Map<String, double?>? bodyMeasurements,
    int? height,
  }) async {
    submittedMeasurements = bodyMeasurements;
  }

  @override
  Future<Map<String, dynamic>> styleSwipeDeck() async {
    deckCalls++;
    return {
      'products': [
        for (var i = rated; i < 20; i++)
          {
            ...product('swipe-$i'),
            if (expensiveFirst)
              'image_url': 'https://ui-fixture.invalid/swipe-$i.jpg',
            if (expensiveFirst && i == 0) 'above_budget': true,
          },
      ],
      'rated': rated,
      'minimum': 15,
      'target': 20,
      'can_continue': rated >= 15 && hasLikes,
    };
  }

  @override
  Future<Map<String, dynamic>> styleSwipeFeedback(
    String id,
    String reaction,
  ) async {
    swipeCalls++;
    await swipeGate?.future;
    if (feedbackFails) throw Exception('network unavailable');
    if (reaction != 'unavailable') rated++;
    if (reaction == 'like') hasLikes = true;
    return {
      'rated': rated,
      'can_continue': rated >= 15 && hasLikes,
      'undo_id': 'vote-$rated',
    };
  }

  @override
  Future<void> undoSwipe(String id) async {
    expect(id, 'vote-$rated');
    rated--;
  }

  @override
  Future<Map<String, dynamic>> onboardingComplete({int count = 4}) async {
    completeCalls++;
    return {
      'completed': true,
      'outfits': [],
      if (completionFeatures != null)
        'recommendation_features': completionFeatures,
    };
  }

  @override
  Future<Map<String, dynamic>> recordRecommendationEvent({
    required String eventType,
    String? productId,
    String? outfitId,
    Map<String, dynamic>? meta,
  }) async {
    if (eventType == 'view') {
      views.add(productId!);
      expect(meta?['surface'], 'feed');
    }
    return {};
  }
}

void main() {
  testWidgets(
    'Measurements alone start swipes and survive returning to preferences',
    (tester) async {
      final api = ActivationApi();
      final c = AppController(apiClient: api)
        ..activationStatus = {
          'measurement_sizing': true,
          'height': 170,
          'age_group': '25-34',
          'style_preferences': ['casual', 'minimalism'],
        };
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: OnboardingV2Screen(controller: c)),
        ),
      );
      for (final entry in {
        'chest_cm': '92',
        'waist_cm': '72',
        'hips_cm': '100',
        'foot_length_cm': '24,1',
      }.entries) {
        final field = find.byKey(ValueKey('measure-${entry.key}'));
        await tester.ensureVisible(field);
        await tester.enterText(field, entry.value);
        await tester.pump();
      }
      await tester.drag(find.byType(ListView).first, const Offset(0, -1800));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Подобрать женские образы'));
      await tester.pumpAndSettle();
      expect(api.submittedMeasurements, {
        'chest_cm': 92,
        'waist_cm': 72,
        'hips_cm': 100,
        'foot_length_cm': 24.1,
      });
      expect(api.deckCalls, 1);
      c.editActivationPreferences();
      await tester.pumpAndSettle();
      expect(find.text('24,1'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
      c.dispose();
    },
  );

  test('Undo on calibration restores server progress and card', () async {
    final api = ActivationApi();
    final controller = AppController(apiClient: api)..onboardingV2SubStep = 1;
    await controller.loadStyleSwipe();
    final first = controller.styleSwipeCards.first.id;
    await controller.rateStyleSwipe('like');
    expect(controller.canUndoStyle, isTrue);
    await controller.undoSwipe(onboarding: true);
    expect(controller.styleSwipeCards.first.id, first);
    expect(controller.styleSwipeRated, 0);
    expect(controller.canUndoStyle, isFalse);
    controller.dispose();
  });
  test(
    'Preferences preserve capabilities until the server updates them',
    () async {
      final api = ActivationApi()
        ..completionFeatures = ['catalogue_discovery_v1'];
      final c = AppController(apiClient: api)
        ..activationStatus = {
          'recommendation_features': [
            'shopping_intent_v1',
            'catalogue_discovery_v1',
          ],
          'completed': true,
          'rated': 20,
        };
      await c.startStyleSwipe(
        genderTarget: 'womenswear',
        height: 170,
        ageGroup: '25-34',
        clothingSize: 'M',
        shoeSize: '38',
        styles: ['casual', 'minimalism'],
        priceSegment: 'mass',
      );
      expect(c.supportsShoppingIntent, isTrue);
      expect(c.supportsCatalogueDiscovery, isTrue);
      expect(c.activationStatus['completed'], isNull);
      expect(c.activationStatus['rated'], isNull);
      for (var i = 0; i < 15; i++) {
        await c.rateStyleSwipe('like');
      }
      await c.onboardingV2CompleteWow();
      expect(c.supportsCatalogueDiscovery, isTrue);
      expect(c.supportsShoppingIntent, isFalse);
      c.dispose();
    },
  );

  testWidgets('An above-budget swipe is clearly marked as taste only', (
    tester,
  ) async {
    final previous = HttpOverrides.current;
    addTearDown(() => HttpOverrides.global = previous);
    await tester.runAsync(() async {
      HttpOverrides.global = FixtureHttpOverrides(
        await File('test/fixtures/build12-blouse.jpg').readAsBytes(),
      );
    });
    final api = ActivationApi()..expensiveFirst = true;
    final c = AppController(apiClient: api)..onboardingV2SubStep = 1;
    await c.loadStyleSwipe();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: OnboardingV2Screen(controller: c)),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Выше бюджета · оцените стиль'), findsOneWidget);
    await tester.tap(find.text('Нравится'));
    await tester.pumpAndSettle();
    expect(find.text('Выше бюджета · оцените стиль'), findsNothing);
    expect(api.swipeCalls, 1);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    c.dispose();
  });

  testWidgets('Failed swipe offers a deck refresh without replaying the vote', (
    tester,
  ) async {
    final api = ActivationApi()..feedbackFails = true;
    final c = AppController(apiClient: api)..onboardingV2SubStep = 1;
    await c.loadStyleSwipe();
    await c.rateStyleSwipe('like');
    expect(c.error, isNotNull);
    expect(api.swipeCalls, 1);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: OnboardingV2Screen(controller: c)),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('refresh-style-swipe')));
    await tester.pumpAndSettle();
    expect(api.deckCalls, 2);
    expect(api.swipeCalls, 1);
    expect(c.styleSwipeRated, 0);
    expect(c.error, isNull);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    c.dispose();
  });

  test(
    'Only dislikes keep the user in Style Swipe until a positive signal',
    () async {
      final api = ActivationApi()
        ..rated = 19
        ..hasLikes = false;
      final c = AppController(apiClient: api);
      await c.loadStyleSwipe();
      await c.onboardingV2CompleteWow();
      expect(api.completeCalls, 0);
      await c.rateStyleSwipe('dislike');
      expect(api.deckCalls, 2);
      expect(c.styleSwipeCanContinue, isFalse);
      // A refreshed catalogue card can supply the missing positive signal.
      api.rated = 19;
      await c.loadStyleSwipe();
      await c.rateStyleSwipe('like');
      expect(c.styleSwipeCanContinue, isTrue);
      c.dispose();
    },
  );

  test('Cold user cannot skip straight into the feed or Wow', () async {
    final api = ActivationApi();
    final c = AppController(apiClient: api)..stage = AppStage.onboardingV2;
    await c.finishOnboardingV2ToHome();
    await c.onboardingV2CompleteWow();
    expect(c.stage, AppStage.onboardingV2);
    expect(api.feedCalls, 0);
    expect(api.completeCalls, 0);
    c.dispose();
  });

  test(
    'Style Swipe waits for durable response, ignores double tap and keeps failed card',
    () async {
      final api = ActivationApi()..swipeGate = Completer<void>();
      final c = AppController(apiClient: api);
      await c.startStyleSwipe(
        genderTarget: 'womenswear',
        height: 170,
        ageGroup: '25-34',
        clothingSize: 'M',
        shoeSize: '38',
        styles: ['casual', 'minimalism'],
        priceSegment: 'mass',
      );
      final first = c.styleSwipeCards.first.id;
      final pending = c.rateStyleSwipe('like');
      await c.rateStyleSwipe('dislike');
      expect(c.styleSwipeCards.first.id, first);
      expect(api.swipeCalls, 1);
      api.swipeGate!.complete();
      await pending;
      expect(c.styleSwipeRated, 1);
      expect(c.styleSwipeCards.first.id, isNot(first));
      final second = c.styleSwipeCards.first.id;
      api.feedbackFails = true;
      await c.rateStyleSwipe('like');
      expect(c.styleSwipeCards.first.id, second);
      expect(c.styleSwipeRated, 1);
      expect(c.error, isNotNull);
      expect(api.feedCalls, 0);
      c.dispose();
    },
  );

  test(
    'Restart resumes server progress; Wow comes before any feed prefetch',
    () async {
      final api = ActivationApi()..rated = 14;
      final c = AppController(apiClient: api)..stage = AppStage.onboardingV2;
      await c.loadStyleSwipe();
      expect(c.styleSwipeRated, 14);
      await c.onboardingV2CompleteWow();
      expect(api.completeCalls, 0);
      await c.rateStyleSwipe('like');
      await c.onboardingV2CompleteWow();
      expect(api.completeCalls, 1);
      expect(c.onboardingV2SubStep, 5);
      expect(api.feedCalls, 0);
      await c.finishOnboardingV2ToHome();
      expect(c.stage, AppStage.home);
      expect(api.feedCalls, 1);
      await Future<void>.delayed(Duration.zero); // let secondary refresh settle
      c.dispose();
    },
  );

  testWidgets('Hidden feed does not record first-session views', (
    tester,
  ) async {
    final api = ActivationApi()
      ..rows = [
        {'product': product('visible')},
      ];
    final c = AppController(apiClient: api)..tab = 1;
    await c.refreshFeedFromUser();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: FeedScreen(controller: c)),
      ),
    );
    await tester.pumpAndSettle();
    expect(api.views, isEmpty);
    c.setTab(0);
    await tester.pumpAndSettle();
    expect(api.views, ['visible']);
    c.setTab(1);
    c.setTab(0);
    await tester.pumpAndSettle();
    expect(api.views, ['visible']);
    await tester.pumpWidget(const SizedBox());
    c.dispose();
  });

  testWidgets(
    'Tenth feedback reranks without replacing current card or restoring swipes',
    (tester) async {
      final api = ActivationApi()
        ..rows = [
          for (var i = 0; i < 35; i++) {'product': product('p$i')},
        ];
      final c = AppController(apiClient: api);
      late BuildContext context;
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (ctx) {
              context = ctx;
              return const SizedBox();
            },
          ),
        ),
      );
      await c.refreshFeedFromUser();
      expect(api.feedCalls, 1);
      for (var i = 0; i < 9; i++) {
        await c.sendProductEvent(context, 'p$i', 'like');
      }
      expect(api.feedCalls, 1);
      api.rows = [
        {'product': product('p0')},
        {'product': product('new-favourite')},
      ];
      await c.sendProductEvent(context, 'p9', 'like');
      await tester.pump();
      expect(api.feedCalls, 2);
      expect(c.currentProduct!.product.id, 'p10');
      expect(c.productFeed.map((r) => r.product.id), ['p10', 'new-favourite']);
      c.dispose();
    },
  );

  testWidgets('Why for you opens two factual reasons', (tester) async {
    final api = ActivationApi()
      ..rows = [
        {
          'product': product('explain'),
          'reasons': [
            'Похоже на ваши лайки',
            'Есть размер M · в бюджете до 10000 ₽',
          ],
        },
      ];
    final c = AppController(apiClient: api)..tab = 1;
    await c.refreshFeedFromUser();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: FeedScreen(controller: c)),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Почему это вам'));
    await tester.pumpAndSettle();
    expect(find.text('Похоже на ваши лайки'), findsOneWidget);
    expect(find.text('Есть размер M · в бюджете до 10000 ₽'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    c.dispose();
  });

  testWidgets(
    'Onboarding hides continue before fifteen and offers replacement for missing photo',
    (tester) async {
      final api = ActivationApi()..rated = 14;
      final c = AppController(apiClient: api)..onboardingV2SubStep = 1;
      await c.loadStyleSwipe();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: OnboardingV2Screen(controller: c)),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Показать мои образы'), findsNothing);
      expect(find.text('Показать другую вещь'), findsOneWidget);
      expect(find.text('Нравится'), findsNothing);
      await tester.tap(find.text('Показать другую вещь'));
      await tester.pumpAndSettle();
      expect(c.styleSwipeRated, 14);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
      c.dispose();
    },
  );
}
