import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:modish/features/profile/body_measurements.dart';
import 'package:modish/features/profile/fit_sizes.dart';

void main() {
  test('Comma decimal and explicit clearing retain the original precision', () {
    expect(sizeChoice('38,5', footwear: true), {
      'value': '38.5',
      'system': 'EU',
    });
    final draft = MeasurementDraft({
      'measurement_sizing': true,
      'body_measurements': {'chest_cm': 96, 'foot_length_cm': 24.5},
    });
    expect(draft.changes, isNull);
    expect(draft.text['foot_length_cm'], '24,5');
    draft.text['chest_cm'] = '';
    expect(draft.changes, {'chest_cm': null});
    draft.text['foot_length_cm'] = '245';
    expect(draft.valid, isFalse);
    draft.text['foot_length_cm'] = '24,3';
    expect(draft.changes, {'chest_cm': null, 'foot_length_cm': 24.3});
  });

  testWidgets('One set of measurements without per-store questions', (
    tester,
  ) async {
    final draft = MeasurementDraft({'measurement_sizing': true});
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: SizedBox(
              width: 312,
              child: StatefulBuilder(
                builder: (context, rebuild) => MeasurementFields(
                  draft: draft,
                  enabled: true,
                  onChanged: () => rebuild(() {}),
                ),
              ),
            ),
          ),
        ),
      ),
    );
    for (final pair in {
      'chest_cm': '94',
      'waist_cm': '76',
      'hips_cm': '102',
      'foot_length_cm': '24,5',
    }.entries) {
      await tester.enterText(
        find.byKey(ValueKey('measure-${pair.key}')),
        pair.value,
      );
      await tester.pump();
    }
    expect(draft.clothing && draft.footwear && draft.valid, isTrue);
    expect(find.text('Размеры в магазинах'), findsNothing);
    expect(draft.changes!['foot_length_cm'], 24.5);
    expect(tester.takeException(), isNull);
  });
}
