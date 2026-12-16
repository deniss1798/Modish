import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:modish/core/theme/app_theme.dart';
import 'package:modish/core/widgets/product_image.dart';

void main() {
  testWidgets('Image failures do not print merchant URLs or query values', (
    tester,
  ) async {
    final previous = debugPrint;
    final logs = <String>[];
    debugPrint = (String? message, {int? wrapWidth}) {
      if (message != null) logs.add(message);
    };
    try {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: ProductFillImage(
              imageUrl:
                  'https://merchant.example.test/photo?signature=test-only-marker',
            ),
          ),
        ),
      );
      await tester.pump(const Duration(seconds: 13));
      await tester.pump(const Duration(seconds: 13));
      await tester.pumpWidget(const SizedBox());
    } finally {
      debugPrint = previous;
    }
    expect(logs.join(), contains('ProductFillImage failure='));
    expect(logs.join(), isNot(contains('merchant.example.test')));
    expect(logs.join(), isNot(contains('test-only-marker')));
    expect(tester.takeException(), isNull);
  });

  for (final size in [
    const Size(76, 96),
    const Size(64, 64),
    const Size(24, 24),
  ]) {
    testWidgets('Missing image fits a $size thumbnail at 200 percent text', (
      tester,
    ) async {
      final semantics = tester.ensureSemantics();
      var opened = 0;
      var unavailable = 0;
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.dark,
          builder: (context, child) => MediaQuery(
            data: MediaQuery.of(
              context,
            ).copyWith(textScaler: const TextScaler.linear(2)),
            child: child!,
          ),
          home: Scaffold(
            body: Center(
              child: InkWell(
                onTap: () => opened++,
                child: SizedBox.fromSize(
                  size: size,
                  child: ProductFillImage(
                    imageUrl: '',
                    showRetry: false,
                    onUnavailable: () => unavailable++,
                  ),
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pump();
      expect(find.bySemanticsLabel('Фото недоступно'), findsOneWidget);
      expect(find.text('Фото недоступно'), findsNothing);
      expect(find.text('Повторить'), findsNothing);
      expect(tester.getSize(find.byType(ProductFillImage)), size);
      await tester.tap(find.byType(ProductFillImage));
      await tester.pump();
      expect(opened, 1);
      expect(unavailable, 1);
      semantics.dispose();
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets(
    'Large missing photo retains its explanation without a useless retry',
    (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.dark,
          builder: (context, child) => MediaQuery(
            data: MediaQuery.of(
              context,
            ).copyWith(textScaler: const TextScaler.linear(2)),
            child: child!,
          ),
          home: const Scaffold(
            body: Center(
              child: SizedBox(
                width: 360,
                height: 400,
                child: ProductFillImage(imageUrl: ''),
              ),
            ),
          ),
        ),
      );
      expect(find.text('Фото недоступно'), findsOneWidget);
      expect(find.text('Повторить'), findsNothing);
      expect(tester.takeException(), isNull);
    },
  );
}
