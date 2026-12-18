import 'package:flutter/material.dart';
import '../../app.dart';
import '../../core/presentation/outfit_recommendations.dart';
import '../../core/presentation/price_format.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/widgets/modish_widgets.dart';
import 'outfit_collage.dart';
import 'shoe_action.dart';
import 'shoe_styling.dart';
import '../products/models.dart' as prod;
import 'outfit_detail_screen.dart';
import 'outfit_presentation.dart';

enum _OutfitScenario { all, daily, office, evening }

class OutfitsScreen extends StatefulWidget {
  const OutfitsScreen({
    super.key,
    required this.controller,
    this.initialScenario,
  });
  final AppController controller;
  final String? initialScenario;

  // Older servers can only compose a verified clothing base via /outfits.
  static void openScenario(
    BuildContext context,
    AppController controller,
    String scenario,
  ) {
    Navigator.of(context).push(
      MaterialPageRoute(
        builder: (_) => Scaffold(
          appBar: AppBar(
            title: const Text('Для вас', style: AppTextStyles.sectionTitle),
          ),
          body: SafeArea(
            child: OutfitsScreen(
              controller: controller,
              initialScenario: scenario,
            ),
          ),
        ),
      ),
    );
  }

  @override
  State<OutfitsScreen> createState() => _OutfitsScreenState();
}

class _OutfitsScreenState extends State<OutfitsScreen> {
  _OutfitScenario _scenario = _OutfitScenario.all;

  @override
  void initState() {
    super.initState();
    widget.controller.addListener(_onCtrl);
    final scenario = widget.initialScenario;
    if (scenario != null) {
      _scenario = _OutfitScenario.values.byName(scenario);
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted ||
            widget.controller.isLoading ||
            widget.controller.outfits.any(_matches)) {
          return;
        }
        _generate();
      });
    }
  }

  @override
  void dispose() {
    widget.controller.removeListener(_onCtrl);
    super.dispose();
  }

  void _onCtrl() => setState(() {});

  String? get _apiScenario => switch (_scenario) {
    _OutfitScenario.all => null,
    _OutfitScenario.daily => 'daily',
    _OutfitScenario.office => 'office',
    _OutfitScenario.evening => 'evening',
  };

  bool _matches(Map<String, dynamic> o) {
    if (_scenario == _OutfitScenario.all) return true;
    final dir = '${o['style_direction'] ?? ''}'.toLowerCase();
    return dir == _apiScenario;
  }

  Future<void> _generate() async {
    final scenario = _apiScenario ?? 'all';
    final n = await widget.controller.generateOutfitsV2(
      count: 3,
      scenario: scenario,
    );
    if (!mounted || ModalRoute.of(context)?.isCurrent == false) return;
    final err = widget.controller.error?.trim();
    if (err != null && err.isNotEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
      return;
    }
    // The empty card already explains the result; repeating it over the
    // bottom navigation obscures actions without adding any information.
    if (widget.initialScenario != null ||
        (n == 0 && widget.controller.outfits.where(_matches).isEmpty)) {
      return;
    }
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          n > 0
              ? 'Подобрано: $n ${_pluralOutfits(n)}'
              : widget.controller.outfits.where(_matches).isNotEmpty
              ? 'Новых сочетаний пока нет. Текущие образы сохранены.'
              : widget.controller.catalogAvailability.message ??
                    noOutfitRecommendationsMessage,
        ),
      ),
    );
  }

  String _pluralOutfits(int n) {
    if (n % 10 == 1 && n % 100 != 11) return 'образ';
    if (n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20)) {
      return 'образа';
    }
    return 'образов';
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.controller;
    final outfits = limitOutfitRecommendations(c.outfits.where(_matches));
    final busy = c.isLoading;

    return ListView(
      padding: const EdgeInsets.only(bottom: 24),
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 12, 14, 14),
          child: Wrap(
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text('Образы', style: AppTextStyles.display),
              if (outfits.isNotEmpty)
                TextButton.icon(
                  onPressed: busy ? null : _generate,
                  icon: const Icon(Icons.refresh_rounded, size: 18),
                  label: Text(busy ? 'Собираем…' : 'Обновить образы'),
                ),
            ],
          ),
        ),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: Row(
            children: [
              for (final chip in [
                ('Все', _OutfitScenario.all),
                ('Каждый день', _OutfitScenario.daily),
                ('В офис', _OutfitScenario.office),
                ('Вечер', _OutfitScenario.evening),
              ])
                ModishChip(
                  label: chip.$1,
                  selected: _scenario == chip.$2,
                  onTap: () => setState(() => _scenario = chip.$2),
                ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        if (outfits.isEmpty && busy)
          const Padding(
            padding: EdgeInsets.all(20),
            child: Column(
              children: [
                LinearProgressIndicator(),
                SizedBox(height: 12),
                Text('Собираем образы…', style: AppTextStyles.bodyMuted),
              ],
            ),
          )
        else if (outfits.isEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 20),
            child: EmptyState(
              icon: Icons.checkroom_outlined,
              title: c.catalogAvailability.title ?? 'Пока нет образов',
              message:
                  c.catalogAvailability.message ??
                  noOutfitRecommendationsMessage,
              actionLabel: 'Собрать образы',
              busy: busy,
              onAction: _generate,
            ),
          )
        else
          for (final o in outfits) OutfitCard(outfit: o, controller: c),
      ],
    );
  }
}

class OutfitCard extends StatelessWidget {
  const OutfitCard({
    super.key,
    required this.outfit,
    required this.controller,
    this.padding = const EdgeInsets.fromLTRB(20, 0, 20, 20),
  });
  final Map<String, dynamic> outfit;
  final AppController controller;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) => OutfitShoeBuilder(
    controller: controller,
    outfit: outfit,
    builder: (pair) => _content(context, pair),
  );

  Widget _content(BuildContext context, prod.Product? pair) {
    final scenario = '${outfit['style_direction'] ?? ''}';
    final title = '${outfit['title'] ?? outfitScenarioLabel(scenario)}';
    final total = formatPriceAmount(ShoeSelection.total(outfit, pair));
    final products = outfit['products'] as Map? ?? {};
    final filled =
        outfitSlots(
          Map<String, dynamic>.from(products),
          includeMissingShoes: false,
        ).where((slot) => products[slot.$1] is Map).length +
        (pair == null ? 0 : 1);
    final noun = switch (filled) {
      1 => 'вещь',
      2 || 3 || 4 => 'вещи',
      _ => 'вещей',
    };
    final base = isClothingBaseOutfit(outfit);
    return Padding(
      padding: padding,
      child: SoftCard(
        padding: EdgeInsets.zero,
        child: Material(
          color: Colors.transparent,
          clipBehavior: Clip.antiAlias,
          borderRadius: BorderRadius.circular(21),
          child: InkWell(
            onTap: () => Navigator.push(
              context,
              MaterialPageRoute(
                builder: (_) =>
                    OutfitDetailScreen(outfit: outfit, controller: controller),
              ),
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                OutfitCollage(
                  preview: pair,
                  outfit: outfit,
                  onShoeTap: ShoeAction.open(context, controller, outfit),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 14, 16, 16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              title,
                              style: AppTextStyles.displaySm.copyWith(
                                fontSize: 24,
                              ),
                            ),
                          ),
                          if (outfit['is_saved'] == true)
                            const Icon(
                              Icons.bookmark,
                              color: AppColors.accent,
                              size: 18,
                            ),
                          const SizedBox(width: 12),
                          const Icon(
                            Icons.arrow_outward_rounded,
                            size: 21,
                            color: AppColors.accentSoft,
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      Text(
                        '$filled $noun · $total ₽',
                        style: AppTextStyles.body.copyWith(
                          color: AppColors.accentSoft,
                        ),
                      ),
                      if (base) ...[
                        const SizedBox(height: 6),
                        ShoeAction(
                          outfit: outfit,
                          controller: controller,
                          pair: pair,
                        ),
                      ],
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
