import 'package:flutter/material.dart';
import 'shoe_styling.dart';

/// Small editorial silhouettes for the idea panel. Never used as SKU imagery.
class ShoeSketch extends StatelessWidget {
  const ShoeSketch({super.key, required this.style});
  final ShoeStyle style;

  @override
  Widget build(BuildContext context) => Semantics(
    label: 'Эскиз. ${style.label}',
    image: true,
    child: DecoratedBox(
      decoration: const BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [Color(0xFFFFF8EE), Color(0xFFE6D2B9)],
        ),
      ),
      child: Center(
        child: FractionallySizedBox(
          widthFactor: .93,
          heightFactor: .84,
          child: FittedBox(
            child: CustomPaint(
              size: const Size(200, 125),
              painter: _ShoePainter(style),
            ),
          ),
        ),
      ),
    ),
  );
}

class _ShoePainter extends CustomPainter {
  const _ShoePainter(this.style);
  final ShoeStyle style;

  @override
  void paint(Canvas canvas, Size size) {
    final sole = Paint()..color = const Color(0xff211917);
    final gold = Paint()
      ..color = const Color(0xffbb8949)
      ..strokeWidth = 2.8;
    final seam = Paint()
      ..color = const Color(0xffb49c83)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.15;
    final leather = Paint()
      ..shader = LinearGradient(
        begin: Alignment.topLeft,
        end: Alignment.bottomRight,
        colors: style == ShoeStyle.sneaker
            ? const [
                Color(0xffa28d7e),
                Color(0xfffffefc),
                Color(0xfff1e7db),
                Color(0xffb6a496),
              ]
            : const [
                Color(0xff201c1a),
                Color(0xff624440),
                Color(0xff281c1a),
                Color(0xff100c0c),
              ],
        stops: const [0, .39, .62, 1],
      ).createShader(const Rect.fromLTWH(42, 12, 120, 88));
    final flat = style == ShoeStyle.loafer || style == ShoeStyle.sneaker;
    if (flat) canvas.translate(0, -13);
    canvas.drawOval(
      const Rect.fromLTWH(10, 99, 180, 7),
      Paint()
        ..color = const Color(0x502e1a0a)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 4),
    );
    if (flat) {
      final trainer = style == ShoeStyle.sneaker;
      final upper = Path()
        ..moveTo(13, 86)
        ..cubicTo(16, 71, 44, 74, 60, 67)
        ..lineTo(98, trainer ? 40 : 48)
        ..quadraticBezierTo(106, 39, 112, 54)
        ..quadraticBezierTo(136, 68, 164, 45)
        ..quadraticBezierTo(182, 38, 182, 83)
        ..quadraticBezierTo(56, 102, 13, 86)
        ..close();
      canvas.drawPath(upper, leather);
      canvas.drawPath(
        Path()
          ..moveTo(20, 77)
          ..quadraticBezierTo(45, 86, 78, 68)
          ..lineTo(100, 53),
        seam,
      );
      canvas.drawPath(
        Path()
          ..moveTo(164, 48)
          ..quadraticBezierTo(145, 60, 144, 86),
        seam,
      );
      if (trainer) {
        canvas.drawPath(
          Path()
            ..moveTo(113, 64)
            ..lineTo(142, 56)
            ..lineTo(125, 77)
            ..lineTo(96, 83)
            ..close(),
          gold,
        );
        for (var i = 0; i < 5; i++) {
          final start = Offset(59 + i * 8, 65 - i * 5);
          canvas.drawLine(
            start,
            start + const Offset(11, 7),
            seam..strokeWidth = 2.6,
          );
        }
        canvas.drawPath(
          Path()
            ..moveTo(11, 84)
            ..quadraticBezierTo(61, 95, 183, 80)
            ..lineTo(183, 98)
            ..quadraticBezierTo(44, 110, 11, 94)
            ..close(),
          Paint()..color = const Color(0xfffffff9),
        );
        canvas.drawPath(
          Path()
            ..moveTo(12, 94)
            ..quadraticBezierTo(44, 108, 183, 98),
          gold..style = PaintingStyle.stroke,
        );
      } else {
        canvas.drawPath(
          Path()
            ..moveTo(12, 85)
            ..quadraticBezierTo(65, 97, 183, 81)
            ..lineTo(182, 103)
            ..lineTo(137, 103)
            ..lineTo(137, 94)
            ..cubicTo(105, 90, 67, 114, 12, 95)
            ..close(),
          sole,
        );
        canvas.drawPath(
          Path()
            ..moveTo(70, 62)
            ..lineTo(82, 55)
            ..lineTo(103, 77)
            ..lineTo(88, 80)
            ..close(),
          sole,
        );
        canvas.drawLine(const Offset(65, 65), const Offset(99, 60), gold);
        for (final x in [65.0, 99.0]) {
          canvas.drawCircle(
            Offset(x, x == 65 ? 65 : 60),
            4,
            gold..style = PaintingStyle.stroke,
          );
        }
      }
      return;
    }
    if (style == ShoeStyle.pump) {
      canvas.drawPath(
        Path()
          ..moveTo(9, 97)
          ..cubicTo(84, 123, 128, 26, 162, 52)
          ..lineTo(171, 104)
          ..lineTo(177, 104)
          ..lineTo(179, 39)
          ..cubicTo(130, 20, 81, 91, 9, 97),
        sole,
      );
      canvas.drawPath(
        Path()
          ..moveTo(9, 97)
          ..quadraticBezierTo(24, 85, 62, 70)
          ..cubicTo(110, 97, 137, 19, 173, 14)
          ..quadraticBezierTo(188, 24, 179, 46)
          ..cubicTo(150, 33, 119, 70, 91, 88)
          ..quadraticBezierTo(56, 108, 9, 97),
        leather,
      );
      canvas.drawPath(
        Path()
          ..moveTo(62, 70)
          ..cubicTo(110, 97, 137, 19, 173, 14),
        seam,
      );
      canvas.drawLine(const Offset(170, 99), const Offset(177, 99), gold);
      return;
    }
    final high = style == ShoeStyle.ankle;
    canvas.drawPath(
      Path()
        ..moveTo(17, 89)
        ..quadraticBezierTo(88, 92, 177, high ? 55 : 80)
        ..lineTo(175, 104)
        ..lineTo(139, 104)
        ..lineTo(134, high ? 77 : 95)
        ..cubicTo(112, 78, 76, 114, 17, 100)
        ..close(),
      sole,
    );
    final boot = Path()
      ..moveTo(15, 92)
      ..cubicTo(14, 72, 56, 85, 94, 49)
      ..quadraticBezierTo(103, 40, 101, 12)
      ..lineTo(169, 9)
      ..quadraticBezierTo(165, 33, 177, high ? 59 : 82)
      ..cubicTo(119, high ? 52 : 78, 88, 107, 15, 92)
      ..close();
    canvas.drawPath(boot, leather);
    canvas.drawPath(
      Path()
        ..moveTo(143, 11)
        ..quadraticBezierTo(135, 41, 151, high ? 58 : 82),
      seam,
    );
    canvas.drawLine(const Offset(142, 24), const Offset(142, 37), gold);
    if (!high) {
      for (var i = 0; i < 5; i++) {
        final pos = Offset(100 - i * i * 1.1, 26 + i * 7);
        canvas.drawLine(
          pos,
          pos + const Offset(18, 3),
          seam..strokeWidth = 2.1,
        );
      }
    }
  }

  @override
  bool shouldRepaint(_ShoePainter oldDelegate) => oldDelegate.style != style;
}
