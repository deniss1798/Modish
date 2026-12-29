import 'package:flutter/material.dart';
import '../../core/theme/app_text_styles.dart';

/// Retain raw text across navigation. Only send fields the user changed.
class MeasurementDraft {
  MeasurementDraft(Map profile)
    : enabled = profile['measurement_sizing'] == true {
    final stored = profile['body_measurements'];
    if (enabled && stored is Map) {
      for (final key in fields.keys) {
        final v = stored[key];
        if (v is num && v.isFinite) {
          initial[key] = v.toDouble();
          text[key] = v
              .toString()
              .replaceFirst(RegExp(r'\.0$'), '')
              .replaceAll('.', ',');
        }
      }
    }
  }

  static const fields = {
    'chest_cm': 'Обхват груди',
    'waist_cm': 'Обхват талии',
    'hips_cm': 'Обхват бёдер',
    'foot_length_cm': 'Длина стопы',
  };
  final bool enabled;
  final initial = <String, double>{};
  final text = <String, String>{};

  double? value(String key) {
    final raw = (text[key] ?? '').trim().replaceAll(',', '.');
    if (!RegExp(r'^\d{1,3}(?:\.\d+)?$').hasMatch(raw)) return null;
    final v = double.tryParse(raw);
    final foot = key == 'foot_length_cm';
    if (v == null || v < (foot ? 15 : 30) || v > (foot ? 40 : 250)) return null;
    return v;
  }

  bool invalid(String key) =>
      (text[key] ?? '').trim().isNotEmpty && value(key) == null;
  bool get valid => !fields.keys.any(invalid);
  bool get clothing => fields.keys.take(3).every((key) => value(key) != null);
  bool get footwear => value('foot_length_cm') != null;
  Map<String, double?>? get changes {
    final result = <String, double?>{
      for (final k in fields.keys)
        if (!invalid(k) && initial[k] != value(k)) k: value(k),
    };
    return result.isEmpty ? null : result;
  }
}

class MeasurementFields extends StatelessWidget {
  const MeasurementFields({
    super.key,
    required this.draft,
    required this.onChanged,
    required this.enabled,
  });
  final MeasurementDraft draft;
  final VoidCallback onChanged;
  final bool enabled;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      const Text('Подбор по меркам', style: AppTextStyles.sectionTitle),
      const SizedBox(height: 6),
      const Text(
        'Введите мерки в сантиметрах. Учтём обмеры модели или сетку бренда. Подбор по общей сетке отметим отдельно.',
        style: AppTextStyles.bodyMuted,
      ),
      const SizedBox(height: 12),
      LayoutBuilder(
        builder: (context, bounds) {
          final narrow =
              bounds.maxWidth < 310 ||
              MediaQuery.textScalerOf(context).scale(14) > 16;
          return Wrap(
            spacing: 10,
            runSpacing: 12,
            children: [
              for (final entry in MeasurementDraft.fields.entries)
                SizedBox(
                  width: narrow ? bounds.maxWidth : (bounds.maxWidth - 10) / 2,
                  child: TextFormField(
                    key: ValueKey('measure-${entry.key}'),
                    enabled: enabled,
                    initialValue: draft.text[entry.key] ?? '',
                    keyboardType: const TextInputType.numberWithOptions(
                      decimal: true,
                    ),
                    decoration: InputDecoration(
                      labelText: entry.value,
                      suffixText: 'см',
                      errorText: !draft.invalid(entry.key)
                          ? null
                          : entry.key == 'foot_length_cm'
                          ? 'От 15 до 40 см'
                          : 'От 30 до 250 см',
                    ),
                    onChanged: (v) {
                      draft.text[entry.key] = v;
                      onChanged();
                    },
                  ),
                ),
            ],
          );
        },
      ),
      ExpansionTile(
        tilePadding: EdgeInsets.zero,
        title: const Text('Как снять мерки'),
        children: const [
          Text(
            'Держите ленту горизонтально. Измерьте грудь и бёдра по самым выступающим точкам, талию по самому узкому месту. Стоя измерьте обе стопы от пятки до самого длинного пальца. Укажите большее значение без запаса.',
            style: AppTextStyles.bodyMuted,
          ),
          SizedBox(height: 12),
        ],
      ),
      const Text(
        'Привычные размеры пригодятся, если мерок или таблицы бренда нет.',
        style: AppTextStyles.bodyMuted,
      ),
    ],
  );
}
