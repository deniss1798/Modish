import 'package:flutter_test/flutter_test.dart';
import 'package:modish/app.dart';
import 'app_regressions_test.dart' show FakeApi;
import 'outfit_clothing_base_test.dart' show clothingBase;

class _TaskApi extends FakeApi {
  final saves = <String>[];
  bool failRefresh = false;
  bool failUnsave = false;

  @override
  Future<void> saveIntentOutfit(
    String intentId,
    String outfitId,
    int version,
  ) async {
    saves.add(outfitId);
  }

  @override
  Future<void> outfitsUnsave(String outfitId) async {
    if (failUnsave) throw StateError('offline');
  }

  @override
  Future<List<Map<String, dynamic>>> outfitsList({
    String? scenario,
    bool savedOnly = false,
  }) async {
    if (failRefresh) throw StateError('offline');
    if (!savedOnly || saves.isEmpty) return [];
    return [
      {...clothingBase(), 'is_saved': true},
    ];
  }
}

void main() {
  late _TaskApi api;
  late AppController controller;
  late Map<String, dynamic> look;
  setUp(() {
    api = _TaskApi();
    controller = AppController(apiClient: api);
    look = {...clothingBase(), 'is_saved': true};
    controller.savedOutfits = [look];
    controller.shoppingTask.result = {
      'id': 'task',
      'version': 2,
      'outfits': [
        look,
        {...look, 'id': 'another'},
      ],
    };
  });
  tearDown(() {
    controller.dispose();
    api.dispose();
  });

  test(
    'Attaching shoes saves a removed task outfit again, exactly once',
    () async {
      expect(await controller.unsaveOutfit(look['id']), isTrue);
      expect(controller.savedOutfits, isEmpty);
      final rows = controller.shoppingTask.result!['outfits'] as List;
      expect(rows.first['is_saved'], isFalse);
      expect(rows.last['is_saved'], isTrue);
      expect(await controller.ensureOutfitSaved(look), isTrue);
      expect(await controller.ensureOutfitSaved(look), isTrue);
      expect(api.saves, [look['id']]);
      expect(controller.savedOutfits.single['id'], look['id']);
    },
  );

  test('Failed removal keeps the task outfit saved', () async {
    api.failUnsave = true;
    expect(await controller.unsaveOutfit(look['id']), isFalse);
    expect(controller.shoppingTask.result!['outfits'][0]['is_saved'], isTrue);
    expect(await controller.ensureOutfitSaved(look), isTrue);
    expect(api.saves, isEmpty);
  });

  test(
    'A confirmed task outfit survives a failed collection refresh',
    () async {
      api.failRefresh = true;
      controller.savedOutfits = [];
      look['is_saved'] = false;
      expect(await controller.ensureOutfitSaved(look), isTrue);
      expect(controller.savedOutfits.single['id'], look['id']);
      expect(controller.savedOutfits.single['is_saved'], isTrue);
      expect(api.saves, [look['id']]);
    },
  );
}
