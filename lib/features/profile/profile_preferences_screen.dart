import 'package:flutter/material.dart';
import '../../app.dart';
import '../../core/presentation/catalog_labels.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/widgets/modish_widgets.dart';

/// Read-only, sourced preferences. Analysis summaries are not evidence of taste.
class ProfilePreferencesData {
  const ProfilePreferencesData({
    required this.chosenStyles,
    required this.styles,
    required this.colors,
    required this.scenarios,
  });
  final List<String> chosenStyles;
  final List<String> styles;
  final List<String> colors;
  final List<String> scenarios;
  bool get hasLearned => styles.isNotEmpty || colors.isNotEmpty;
  bool get hasAny =>
      hasLearned || chosenStyles.isNotEmpty || scenarios.isNotEmpty;

  factory ProfilePreferencesData.fromController(AppController controller) {
    final weights = controller.tasteProfile['weights'];
    return ProfilePreferencesData(
      chosenStyles: _displayValues(
        controller.activationStatus['style_preferences'],
        _styleLabels,
      ),
      styles: _displayValues(
        _positiveWeights(weights is Map ? weights['styles'] : null),
        _styleLabels,
      ),
      colors: _displayValues(
        _positiveWeights(weights is Map ? weights['colors'] : null),
        catalogColorLabels,
      ),
      scenarios: _displayValues(
        controller.fitProfile['style_scenarios'],
        _styleLabels,
      ),
    );
  }
}

class ProfilePreferencesScreen extends StatefulWidget {
  const ProfilePreferencesScreen({super.key, required this.controller});
  final AppController controller;
  @override
  State<ProfilePreferencesScreen> createState() =>
      _ProfilePreferencesScreenState();
}

class _ProfilePreferencesScreenState extends State<ProfilePreferencesScreen> {
  late final AppController _owner = widget.controller;
  late final int _session = _owner.navigationSessionEpoch;

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: AppColors.bg,
    appBar: AppBar(
      title: const Text('Ваши предпочтения', style: AppTextStyles.sectionTitle),
    ),
    body: SafeArea(
      top: false,
      child: ListenableBuilder(
        listenable: widget.controller,
        builder: (context, _) {
          final changed =
              widget.controller != _owner ||
              _session != _owner.navigationSessionEpoch;
          final preferences = ProfilePreferencesData.fromController(
            widget.controller,
          );
          return Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 640),
              child: ListView(
                padding: const EdgeInsets.all(20),
                children: changed
                    ? const [
                        Text(
                          'Аккаунт изменился. Вернитесь в профиль и откройте предпочтения заново.',
                          style: AppTextStyles.bodyMuted,
                        ),
                      ]
                    : [
                        const Text(
                          'Ваш выбор и оценки вещей помогают уточнять подборку.',
                          style: AppTextStyles.bodyMuted,
                        ),
                        const SizedBox(height: 20),
                        if (_owner.supportsStylist) ...[
                          SoftCard(
                            child: ListTile(
                              contentPadding: EdgeInsets.zero,
                              leading: const Icon(
                                Icons.tune,
                                color: AppColors.accent,
                              ),
                              title: const Text('Мои бренды и стили'),
                              subtitle: const Text(
                                'Что показывать чаще или реже',
                              ),
                              trailing: const Icon(Icons.chevron_right),
                              onTap: () => Navigator.of(context).push(
                                MaterialPageRoute(
                                  builder: (_) =>
                                      _PreferenceEditor(controller: _owner),
                                ),
                              ),
                            ),
                          ),
                          const SizedBox(height: 20),
                        ],
                        if (!preferences.hasAny &&
                            !(_owner.tasteProfile['manual_preferences']
                                    is Map &&
                                (_owner.tasteProfile['manual_preferences']
                                        as Map)
                                    .values
                                    .any(
                                      (list) => list is List && list.isNotEmpty,
                                    )))
                          const SoftCard(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Icon(
                                  Icons.favorite_border,
                                  color: AppColors.accent,
                                ),
                                SizedBox(height: 14),
                                Text(
                                  'Пока мало данных',
                                  style: AppTextStyles.sectionTitle,
                                ),
                                SizedBox(height: 8),
                                Text(
                                  'Оценивайте вещи — здесь появятся ваши предпочтения.',
                                  style: AppTextStyles.bodyMuted,
                                ),
                              ],
                            ),
                          ),
                        if (preferences.chosenStyles.isNotEmpty)
                          _PreferenceSection(
                            title: 'Вы выбрали при знакомстве',
                            values: preferences.chosenStyles,
                          ),
                        if (preferences.styles.isNotEmpty)
                          _PreferenceSection(
                            title: 'Стили по вашим оценкам',
                            values: preferences.styles,
                          ),
                        if (preferences.colors.isNotEmpty)
                          _PreferenceSection(
                            title: 'Цвета по вашим оценкам',
                            values: preferences.colors,
                          ),
                        if (preferences.scenarios.isNotEmpty)
                          _PreferenceSection(
                            title: 'В параметрах подборки',
                            values: preferences.scenarios,
                          ),
                      ],
              ),
            ),
          );
        },
      ),
    ),
  );
}

class _PreferenceSection extends StatelessWidget {
  const _PreferenceSection({required this.title, required this.values});
  final String title;
  final List<String> values;
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 12),
    child: SoftCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title, style: AppTextStyles.caption),
          const SizedBox(height: 12),
          for (var index = 0; index < values.length; index++)
            Padding(
              padding: EdgeInsets.only(top: index == 0 ? 0 : 10),
              child: Text(values[index], style: AppTextStyles.body),
            ),
        ],
      ),
    ),
  );
}

const _styleLabels = {
  'daily': 'Каждый день',
  'office': 'В офис',
  'evening': 'Вечер',
  'casual': 'Повседневный',
  'smart_casual': 'Smart casual',
  'minimal': 'Минимализм',
  'minimalism': 'Минимализм',
  'romantic': 'Романтичный',
  'elegant': 'Элегантный',
  'streetwear': 'Городской',
  'classic': 'Классический',
  'sport': 'Спортивный',
  'sporty': 'Спортивный',
  'boho': 'Бохо',
};

List<String> _displayValues(dynamic raw, Map<String, String> labels) =>
    (raw is List ? raw : const [])
        .map((value) {
          final text = '$value'.trim();
          return labels[text.toLowerCase()] ??
              (labels.containsValue(text) ? text : '');
        })
        .where((value) => value.isNotEmpty)
        .toSet()
        .take(5)
        .toList();

List<String> _positiveWeights(dynamic raw) {
  if (raw is! Map) return const [];
  final entries =
      raw.entries.where((entry) {
        final weight = num.tryParse('${entry.value}');
        return weight != null && weight.isFinite && weight > 0;
      }).toList()..sort(
        (a, b) => num.parse('${b.value}').compareTo(num.parse('${a.value}')),
      );
  return entries.map((entry) => '${entry.key}').toList();
}

class _PreferenceEditor extends StatefulWidget {
  const _PreferenceEditor({required this.controller});
  final AppController controller;
  @override
  State<_PreferenceEditor> createState() => _PreferenceEditorState();
}

class _PreferenceEditorState extends State<_PreferenceEditor> {
  late final int _epoch = widget.controller.navigationSessionEpoch;
  final _brands = <String, TextEditingController>{};
  final _styles = <String, Set<String>>{};
  bool _busy = false;
  String? _error;
  @override
  void initState() {
    super.initState();
    final preferences =
        widget.controller.tasteProfile['manual_preferences'] as Map? ?? {};
    for (final kind in ['favorite', 'avoid']) {
      _brands[kind] = TextEditingController(
        text: (preferences['${kind}_brands'] as List? ?? []).join(', '),
      );
      _styles[kind] = (preferences['${kind}_styles'] as List? ?? [])
          .whereType<String>()
          .toSet();
    }
  }

  @override
  void dispose() {
    for (final field in _brands.values) {
      field.dispose();
    }
    super.dispose();
  }

  Future<void> _save() async {
    if (_busy || widget.controller.navigationSessionEpoch != _epoch) return;
    final values = <String, List<String>>{};
    for (final kind in _brands.keys) {
      values['${kind}_brands'] = _brands[kind]!.text
          .split(',')
          .map((v) => v.trim().toLowerCase().replaceAll(RegExp(r'\s+'), ' '))
          .where((v) => v.isNotEmpty)
          .toSet()
          .toList();
      values['${kind}_styles'] = _styles[kind]!.toList();
    }
    if (values.values.any(
      (list) => list.length > 30 || list.any((v) => v.length > 100),
    )) {
      setState(
        () => _error =
            'Укажите до 30 брендов в списке, до 100 символов в названии.',
      );
      return;
    }
    if (values['favorite_brands']!.any(values['avoid_brands']!.contains)) {
      setState(() => _error = 'Один и тот же бренд есть в обоих списках.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final ok = await widget.controller.updateManualPreferences(values);
    if (!mounted) return;
    if (ok) {
      Navigator.pop(context);
      return;
    }
    setState(() {
      _busy = false;
      _error = widget.controller.error ?? 'Не удалось сохранить выбор.';
    });
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Мои бренды и стили')),
    body: SafeArea(
      child: ListenableBuilder(
        listenable: widget.controller,
        builder: (context, _) {
          if (_epoch != widget.controller.navigationSessionEpoch) {
            return const Center(child: Text('Аккаунт изменился'));
          }
          return ListView(
            padding: const EdgeInsets.all(20),
            children: [
              const Text(
                'Можно указать даже бренды, которых пока нет в магазинах. Эти настройки влияют на порядок рекомендаций.',
                style: AppTextStyles.bodyMuted,
              ),
              for (final kind in _brands.keys) ...[
                const SizedBox(height: 24),
                Text(
                  kind == 'favorite' ? 'Показывать чаще' : 'Показывать реже',
                  style: AppTextStyles.sectionTitle,
                ),
                const SizedBox(height: 14),
                TextField(
                  controller: _brands[kind],
                  enabled: !_busy,
                  maxLines: 3,
                  minLines: 1,
                  decoration: InputDecoration(
                    labelText: kind == 'favorite'
                        ? 'Любимые бренды'
                        : 'Нежелательные бренды',
                    helperText: 'Названия через запятую',
                  ),
                ),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 8,
                  children: [
                    for (final style in [
                      'casual',
                      'smart_casual',
                      'minimalism',
                      'elegant',
                      'romantic',
                      'streetwear',
                    ])
                      FilterChip(
                        label: Text(_styleLabels[style]!),
                        selected: _styles[kind]!.contains(style),
                        onSelected: _busy
                            ? null
                            : (selected) => setState(() {
                                for (final list in _styles.values) {
                                  list.remove(style);
                                }
                                if (selected) _styles[kind]!.add(style);
                              }),
                      ),
                  ],
                ),
              ],
              const SizedBox(height: 20),
              if (_error != null)
                Text(_error!, style: const TextStyle(color: AppColors.error)),
              PrimaryButton(
                label: _busy ? 'Сохраняем…' : 'Сохранить',
                onPressed: _busy ? null : _save,
              ),
            ],
          );
        },
      ),
    ),
  );
}
