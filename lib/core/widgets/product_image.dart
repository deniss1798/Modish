import 'dart:async';
import 'dart:ui' show ImageFilter;

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../network/api_client.dart';
import '../theme/app_colors.dart';

String _normalizeImageUrl(String raw) {
  final u = raw.trim();
  if (u.isEmpty) return '';
  if (u.startsWith('//')) return 'https:$u';
  return u;
}

bool _isDemoOrGenericImageUrl(String url) {
  final uri = Uri.tryParse(url);
  if (uri == null) return false;
  final host = uri.host.toLowerCase();
  if (host.contains('picsum.photos')) return true;
  if (host.contains('placehold.co')) return true;
  if (host.contains('dummyimage.com')) return true;
  return false;
}

Map<String, String> _imageRequestHeaders(String url) {
  const ua =
      'Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36';
  final h = <String, String>{
    'User-Agent': ua,
    'Accept': 'image/jpeg,image/png,image/webp,image/apng,image/*,*/*;q=0.8',
    'Accept-Language': 'ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7',
    'Sec-Fetch-Dest': 'image',
    'Sec-Fetch-Mode': 'no-cors',
    'Sec-Fetch-Site': 'cross-site',
  };
  final uri = Uri.tryParse(url);
  if (uri != null && uri.hasScheme && uri.host.isNotEmpty) {
    final host = uri.host.toLowerCase();
    if (host.contains('lmcdn') || host.contains('lamoda')) {
      h['Referer'] = 'https://www.lamoda.ru/';
      h['Origin'] = 'https://www.lamoda.ru';
    } else if (host.contains('befree') ||
        host.contains('mrp.ru') ||
        host.contains('mr-b.ru') ||
        host.contains('mrprice')) {
      h['Referer'] = 'https://befree.ru/';
      h['Origin'] = 'https://befree.ru';
    } else {
      h['Referer'] = '${uri.scheme}://${uri.host}/';
    }
  }
  return h;
}

/// Если эмулятор не ходит в интернет по HTTPS, грузим то же изображение через API-хост.
String _effectiveFetchUrl(String originalHttps) {
  if (!ApiClient.useImageProxyForProductImages()) {
    return originalHttps;
  }
  final base = ApiClient.resolvedBaseUrl().replaceAll(RegExp(r'/+$'), '');
  return '$base/media/proxy-image?url=${Uri.encodeQueryComponent(originalHttps)}';
}

/// Заголовки для прямого запроса к CDN. Для прокси не нужны (сервер сам шлёт Referer).
/// Каскад URL при сбое/таймауте (CDN без Referer, гео-блок и т.д.).
class ProductFillImage extends StatefulWidget {
  const ProductFillImage({
    super.key,
    required this.imageUrl,
    this.borderRadius = BorderRadius.zero,
    this.fit = BoxFit.contain,
    this.fallbackImageUrls = const [],
    this.onUnavailable,
    this.showRetry = true,
    this.ambientBackdrop = false,
  });

  final String imageUrl;
  final BorderRadius borderRadius;
  final BoxFit fit;
  final List<String> fallbackImageUrls;
  final VoidCallback? onUnavailable;

  /// Thumbnails inside an actionable card open its detail instead of retrying.
  final bool showRetry;
  final bool ambientBackdrop;

  @override
  State<ProductFillImage> createState() => _ProductFillImageState();
}

class _ProductFillImageState extends State<ProductFillImage> {
  static final Dio _dio = Dio(
    BaseOptions(
      connectTimeout: const Duration(seconds: 8),
      receiveTimeout: const Duration(seconds: 12),
      followRedirects: true,
      maxRedirects: 8,
      validateStatus: (code) => code != null && code >= 200 && code < 500,
      responseType: ResponseType.bytes,
    ),
  );

  static final Map<String, Uint8List> _cache = {};

  late List<String> _candidates;
  int _index = 0;
  int _requestGen = 0;
  Uint8List? _bytes;
  bool _loading = false;
  bool _decodeAdvanceScheduled = false;
  bool _unavailableNotified = false;
  Timer? _stallTimer;

  @override
  void initState() {
    super.initState();
    _candidates = _buildCandidates(_normalizeImageUrl(widget.imageUrl));
    _kickLoad();
  }

  @override
  void dispose() {
    _stallTimer?.cancel();
    super.dispose();
  }

  @override
  void didUpdateWidget(covariant ProductFillImage oldWidget) {
    super.didUpdateWidget(oldWidget);
    final next = _normalizeImageUrl(widget.imageUrl);
    final prev = _normalizeImageUrl(oldWidget.imageUrl);
    if (next != prev ||
        !listEquals(widget.fallbackImageUrls, oldWidget.fallbackImageUrls)) {
      _stallTimer?.cancel();
      _unavailableNotified = false;
      _requestGen++;
      setState(() {
        _candidates = _buildCandidates(next);
        _index = 0;
        _bytes = null;
        _loading = false;
        _decodeAdvanceScheduled = false;
      });
      _kickLoad();
    }
  }

  void _armStallTimer(String url, int gen) {
    _stallTimer?.cancel();
    if (_candidates.isEmpty || gen != _requestGen) return;
    _stallTimer = Timer(const Duration(seconds: 12), () {
      if (!mounted || gen != _requestGen) return;
      if (_bytes != null) return;
      debugPrint(
        'ProductFillImage: stall (no bytes in 12s) gen=$gen idx=$_index url=$url',
      );
      _advanceAfterFailure();
    });
  }

  List<String> _buildCandidates(String primary) {
    final out = <String>[];
    for (final raw in [primary, ...widget.fallbackImageUrls]) {
      final url = _normalizeImageUrl(raw);
      if (url.isEmpty || _isDemoOrGenericImageUrl(url)) continue;
      final base = ApiClient.resolvedBaseUrl().replaceAll(RegExp(r'/+$'), '');
      final proxy =
          '$base/media/proxy-image?url=${Uri.encodeQueryComponent(url)}';
      for (final candidate
          in ApiClient.useImageProxyForProductImages()
              ? [proxy, url]
              : [url, proxy]) {
        if (!out.contains(candidate)) out.add(candidate);
      }
    }
    return out;
  }

  void _kickLoad() {
    if (_candidates.isEmpty || _index >= _candidates.length) {
      _notifyUnavailable();
      return;
    }
    final url = _candidates[_index];
    final gen = ++_requestGen;
    final cached = _cache[url];
    if (cached != null) {
      setState(() {
        _bytes = cached;
        _loading = false;
        _decodeAdvanceScheduled = false;
      });
      return;
    }
    setState(() {
      _bytes = null;
      _loading = true;
      _decodeAdvanceScheduled = false;
    });
    _armStallTimer(url, gen);

    final headers = !url.contains('/media/proxy-image?')
        ? _imageRequestHeaders(url)
        : const <String, String>{};
    if (kDebugMode) {
      final via = _effectiveFetchUrl(url) == url ? 'direct' : 'proxy';
      debugPrint('ProductFillImage: GET idx=$_index via=$via url=$url');
    }

    _dio
        .get<List<int>>(url, options: Options(headers: headers))
        .then((resp) {
          if (!mounted || gen != _requestGen) return;
          _stallTimer?.cancel();
          final code = resp.statusCode ?? 0;
          final data = resp.data;
          final ct = (resp.headers.value('content-type') ?? '').toLowerCase();

          if (code != 200 || data == null || data.isEmpty) {
            debugPrint(
              'ProductFillImage: bad response code=$code bytes=${data?.length ?? 0} ct=$ct url=$url',
            );
            _advanceAfterFailure();
            return;
          }
          if (ct.contains('text/html') ||
              ct.contains('application/json') ||
              ct.contains('application/xml')) {
            debugPrint(
              'ProductFillImage: rejected content-type="$ct" (likely error page) url=$url',
            );
            _advanceAfterFailure();
            return;
          }
          if (ct.isNotEmpty &&
              !ct.startsWith('image/') &&
              !ct.contains('octet-stream')) {
            debugPrint(
              'ProductFillImage: unexpected content-type="$ct" url=$url (trying decode anyway)',
            );
          }

          setState(() {
            _bytes = Uint8List.fromList(data);
            _loading = false;
          });
          if (_cache.length >= 40) _cache.remove(_cache.keys.first);
          if (data.length <= 2 * 1024 * 1024) _cache[url] = _bytes!;
        })
        .catchError((Object e, StackTrace? st) {
          if (!mounted || gen != _requestGen) return;
          _stallTimer?.cancel();
          debugPrint('ProductFillImage: dio error idx=$_index url=$url → $e');
          if (kDebugMode && st != null) {
            debugPrint('$st');
          }
          _advanceAfterFailure();
        });
  }

  void _advanceAfterFailure() {
    if (!mounted) return;
    _requestGen++;
    _stallTimer?.cancel();
    setState(() {
      _loading = false;
      _bytes = null;
      if (_index + 1 < _candidates.length) {
        _index++;
      } else {
        _index = _candidates.length;
      }
    });
    if (_index < _candidates.length) {
      _kickLoad();
    } else {
      _notifyUnavailable();
    }
  }

  void _notifyUnavailable() {
    if (_unavailableNotified) return;
    _unavailableNotified = true;
    final generation = _requestGen;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && generation == _requestGen) widget.onUnavailable?.call();
    });
  }

  void _onDecodeError(Object error, StackTrace? stack) {
    if (_decodeAdvanceScheduled) return;
    _decodeAdvanceScheduled = true;
    if (_index < _candidates.length) _cache.remove(_candidates[_index]);
    debugPrint(
      'ProductFillImage: Image.memory decode error idx=$_index → $error',
    );
    if (kDebugMode && stack != null) {
      debugPrint('$stack');
    }
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _advanceAfterFailure();
    });
  }

  @override
  Widget build(BuildContext context) {
    final clip = widget.borderRadius != BorderRadius.zero;
    final norm = _normalizeImageUrl(widget.imageUrl);

    if (norm.isEmpty && _candidates.isEmpty) {
      return _wrapClip(_placeholder(Icons.image_not_supported_outlined), clip);
    }

    if (_index >= _candidates.length) {
      return _wrapClip(_placeholder(Icons.broken_image_outlined), clip);
    }

    final img = LayoutBuilder(
      builder: (context, c) {
        if (!c.hasBoundedWidth ||
            !c.hasBoundedHeight ||
            c.maxWidth <= 1 ||
            c.maxHeight <= 1) {
          return DecoratedBox(
            decoration: BoxDecoration(
              color: AppColors.line.withValues(alpha: 0.22),
              borderRadius: widget.borderRadius,
            ),
            child: const Center(
              child: SizedBox(
                width: 28,
                height: 28,
                child: CircularProgressIndicator(
                  strokeWidth: 2.5,
                  color: AppColors.accent,
                ),
              ),
            ),
          );
        }

        if (_bytes != null) {
          final photo = Image.memory(
            _bytes!,
            key: ValueKey<int>(_bytes!.length + _index),
            fit: widget.fit,
            width: c.maxWidth,
            height: c.maxHeight,
            gaplessPlayback: true,
            errorBuilder: (context, error, stackTrace) {
              _onDecodeError(error, stackTrace);
              return DecoratedBox(
                decoration: BoxDecoration(
                  color: AppColors.line.withValues(alpha: 0.22),
                  borderRadius: widget.borderRadius,
                ),
                child: const Center(
                  child: SizedBox(
                    width: 28,
                    height: 28,
                    child: CircularProgressIndicator(
                      strokeWidth: 2.5,
                      color: AppColors.accent,
                    ),
                  ),
                ),
              );
            },
          );
          if (!widget.ambientBackdrop || widget.fit != BoxFit.contain) {
            return photo;
          }
          // Reuse the same decoded image and keep the garment fully in frame.
          return RepaintBoundary(
            child: ClipRect(
              child: Stack(
                fit: StackFit.expand,
                children: [
                  ExcludeSemantics(
                    child: ImageFiltered(
                      imageFilter: ImageFilter.blur(sigmaX: 18, sigmaY: 18),
                      child: Image.memory(
                        _bytes!,
                        fit: BoxFit.cover,
                        errorBuilder: (_, _, _) => const SizedBox.shrink(),
                      ),
                    ),
                  ),
                  const ColoredBox(color: Color(0x72efe7dc)),
                  photo,
                ],
              ),
            ),
          );
        }

        if (_loading) {
          return DecoratedBox(
            decoration: BoxDecoration(
              color: AppColors.line.withValues(alpha: 0.22),
              borderRadius: widget.borderRadius,
            ),
            child: const Center(
              child: SizedBox(
                width: 28,
                height: 28,
                child: CircularProgressIndicator(
                  strokeWidth: 2.5,
                  color: AppColors.accent,
                ),
              ),
            ),
          );
        }

        return DecoratedBox(
          decoration: BoxDecoration(
            color: AppColors.line.withValues(alpha: 0.22),
            borderRadius: widget.borderRadius,
          ),
          child: const Center(
            child: SizedBox(
              width: 28,
              height: 28,
              child: CircularProgressIndicator(
                strokeWidth: 2.5,
                color: AppColors.accent,
              ),
            ),
          ),
        );
      },
    );

    return _wrapClip(img, clip);
  }

  Widget _wrapClip(Widget child, bool clip) {
    if (!clip) return child;
    return ClipRRect(borderRadius: widget.borderRadius, child: child);
  }

  void _retryImage() {
    setState(() {
      _index = 0;
      _bytes = null;
      _decodeAdvanceScheduled = false;
    });
    _kickLoad();
  }

  Widget _placeholder(IconData icon) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final scale = MediaQuery.textScalerOf(context).scale(10) / 10;
        final roomy =
            constraints.hasBoundedWidth &&
            constraints.hasBoundedHeight &&
            constraints.maxWidth >= 160 * scale &&
            constraints.maxHeight >= 160 * scale;
        final canRetry = widget.showRetry && _candidates.isNotEmpty;
        Widget content;
        if (roomy) {
          content = Center(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(icon, size: 32, color: AppColors.muted),
                  const SizedBox(height: 8),
                  const Text(
                    'Фото недоступно',
                    textAlign: TextAlign.center,
                    maxLines: 2,
                    style: TextStyle(fontSize: 10, color: AppColors.muted),
                  ),
                  if (canRetry) ...[
                    const SizedBox(height: 8),
                    TextButton(
                      onPressed: _retryImage,
                      child: const Text('Повторить'),
                    ),
                  ],
                ],
              ),
            ),
          );
        } else {
          // A thumbnail has no room for scaled copy or a second action row.
          // Keep the missing-photo state accessible without overflowing or
          // placing a retry label over the surrounding product information.
          final iconSize = (constraints.biggest.shortestSide * 0.5)
              .clamp(0.0, 28.0)
              .toDouble();
          final symbol = Center(
            child: Icon(icon, size: iconSize, color: AppColors.muted),
          );
          content = Semantics(
            image: !canRetry,
            button: canRetry,
            label: canRetry
                ? 'Фото недоступно. Повторить загрузку фото'
                : 'Фото недоступно',
            onTap: canRetry ? _retryImage : null,
            child: ExcludeSemantics(
              child: canRetry
                  ? Tooltip(
                      message: 'Повторить загрузку фото',
                      excludeFromSemantics: true,
                      child: InkWell(onTap: _retryImage, child: symbol),
                    )
                  : symbol,
            ),
          );
        }
        return DecoratedBox(
          decoration: BoxDecoration(
            color: AppColors.line.withValues(alpha: 0.4),
            borderRadius: widget.borderRadius,
          ),
          child: content,
        );
      },
    );
  }
}
