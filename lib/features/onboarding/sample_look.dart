import 'package:flutter/material.dart';

import '../../core/theme/app_text_styles.dart';
import '../outfits/shoe_sketch.dart';
import '../outfits/shoe_styling.dart';

/// A local illustration, independent of stock, account and size information.
class SampleLook extends StatelessWidget {
  const SampleLook({super.key});

  @override
  Widget build(BuildContext context) => SafeArea(
    top: false,
    child: SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(24, 0, 24, 20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Text('Пример образа', style: AppTextStyles.caption),
          const SizedBox(height: 6),
          const Text('Из офиса на ужин', style: AppTextStyles.screenTitle),
          const SizedBox(height: 16),
          ClipRRect(
            borderRadius: BorderRadius.circular(22),
            child: AspectRatio(
              aspectRatio: 1.35,
              child: Row(
                children: [
                  const Expanded(
                    flex: 6,
                    child: ColoredBox(
                      color: Color(0xfff6ede2),
                      child: SizedBox.expand(
                        child: CustomPaint(painter: _Tailoring()),
                      ),
                    ),
                  ),
                  const SizedBox(width: 2),
                  Expanded(
                    flex: 4,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        const Expanded(
                          child: ShoeSketch(style: ShoeStyle.loafer),
                        ),
                        const SizedBox(height: 2),
                        ColoredBox(
                          color: const Color(0xffeadaca),
                          child: Padding(
                            padding: const EdgeInsets.symmetric(vertical: 16),
                            child: Row(
                              mainAxisAlignment: MainAxisAlignment.center,
                              children: [
                                for (final tone in const [
                                  0xfffdf8f0,
                                  0xff603342,
                                  0xff211917,
                                ])
                                  Padding(
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 3,
                                    ),
                                    child: CircleAvatar(
                                      radius: 9,
                                      backgroundColor: Color(tone),
                                    ),
                                  ),
                              ],
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),
          const Text(
            'Молочная рубашка, бордовые брюки и лоферы',
            style: AppTextStyles.sectionTitle,
          ),
          const SizedBox(height: 8),
          const Text(
            'Заправьте рубашку, чтобы подчеркнуть высокую посадку брюк. '
            'Вечером расстегните верхнюю пуговицу и добавьте серьги.',
            style: AppTextStyles.bodyMuted,
          ),
          const SizedBox(height: 12),
          const Text(
            'Это эскиз. После настройки покажем вещи из магазинов с учётом ваших размеров и бюджета.',
            style: AppTextStyles.caption,
          ),
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Вернуться'),
          ),
        ],
      ),
    ),
  );
}

class _Tailoring extends CustomPainter {
  const _Tailoring();

  @override
  void paint(Canvas canvas, Size size) {
    canvas.save();
    final scale = (size.width / 180).clamp(0.0, size.height / 220);
    canvas.translate(
      (size.width - 180 * scale) / 2,
      (size.height - 220 * scale) / 2,
    );
    canvas.scale(scale);
    final seam = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = .8
      ..color = const Color(0xffc8afa0);
    final shirt = Path()
      ..moveTo(70, 15)
      ..lineTo(48, 26)
      ..lineTo(14, 103)
      ..lineTo(33, 111)
      ..lineTo(54, 65)
      ..lineTo(57, 98)
      ..lineTo(123, 98)
      ..lineTo(126, 65)
      ..lineTo(147, 111)
      ..lineTo(166, 103)
      ..lineTo(132, 26)
      ..lineTo(110, 15)
      ..quadraticBezierTo(90, 25, 70, 15)
      ..close();
    canvas.drawShadow(shirt, const Color(0xff633720), 4, false);
    canvas.drawPath(shirt, Paint()..color = const Color(0xfffffbf6));
    canvas.drawPath(shirt, seam);
    canvas.drawPath(
      Path()
        ..moveTo(64, 18)
        ..lineTo(72, 46)
        ..lineTo(90, 34)
        ..lineTo(108, 46)
        ..lineTo(116, 18)
        ..moveTo(70, 15)
        ..lineTo(90, 34)
        ..lineTo(110, 15)
        ..moveTo(90, 34)
        ..lineTo(90, 93),
      seam,
    );
    for (double y = 45; y < 90; y += 13) {
      canvas.drawCircle(
        Offset(90, y),
        1.35,
        Paint()..color = const Color(0xffab885c),
      );
    }
    final trousers = Path()
      ..moveTo(57, 90)
      ..quadraticBezierTo(90, 94, 123, 90)
      ..quadraticBezierTo(134, 119, 139, 207)
      ..lineTo(98, 207)
      ..lineTo(90, 131)
      ..lineTo(82, 207)
      ..lineTo(41, 207)
      ..quadraticBezierTo(46, 119, 57, 90)
      ..close();
    canvas.drawShadow(trousers, const Color(0xff633720), 4, false);
    canvas.drawPath(
      trousers,
      Paint()
        ..shader = const LinearGradient(
          colors: [Color(0xff492335), Color(0xff75404e), Color(0xff492335)],
        ).createShader(trousers.getBounds()),
    );
    seam.color = const Color(0xffa56c77);
    canvas.drawPath(
      Path()
        ..moveTo(55, 98)
        ..quadraticBezierTo(90, 102, 125, 98)
        ..moveTo(71, 101)
        ..lineTo(61, 205)
        ..moveTo(109, 101)
        ..lineTo(119, 205),
      seam,
    );
    canvas.restore();
  }

  @override
  bool shouldRepaint(_Tailoring oldDelegate) => false;
}
