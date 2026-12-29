import 'dart:async';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import '../../app.dart';
import '../../core/presentation/price_format.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/widgets/modish_widgets.dart';
import '../../core/widgets/product_image.dart';
import '../products/models.dart';
import '../products/product_detail_screen.dart';
import 'catalogue_widgets.dart';
import '../outfits/shoe_styling.dart';
import 'shoe_preview.dart';
import 'shoe_bookmarks.dart';

class DiscoveryScreen extends StatefulWidget {
  const DiscoveryScreen({
    super.key,
    required this.controller,
    this.initialCategory = '',
    this.initialQuery = '',
    this.minPrice,
    this.maxPrice,
    this.shoeSelection,
  });
  final AppController controller;
  final String initialCategory;
  final String initialQuery;
  final int? minPrice;
  final int? maxPrice;
  final ShoeSelection? shoeSelection;

  @override
  State<DiscoveryScreen> createState() => _DiscoveryScreenState();
}

class _DiscoveryScreenState extends State<DiscoveryScreen> {
  late final TextEditingController _query;
  late String _category;
  bool _supportsLabels = false;
  String? _merchantSize;
  String? _source;
  static const _shops = {
    'shoppinglive': 'Shopping Live',
    'serginnetti': 'Serginnetti',
    'baon': 'BAON',
    'postmeridiem': 'Post Meridiem',
  };
  late ShoeStyle _style;
  String? _bookmarkedId;
  String? _legacyId;
  ShoeStyle? _bookmarkedStyle;
  String? _bookmarkKey;
  bool _savingPair = false;
  bool _pairMissing = false;
  late int _sessionEpoch;
  Timer? _debounce;
  int _request = 0;
  List<Product> _products = [];
  String? _cursor;
  bool _hasMore = false;
  bool _loading = false;
  bool _retryMore = false;
  bool _consented = false;
  bool _rememberConsent = false;
  bool _sessionChanged = false;
  bool _cursorExpired = false;
  String? _error;
  static const _categories = {
    '': 'Все',
    'shoes': 'Обувь',
    'outerwear': 'Верхняя одежда',
    'tops': 'Топы',
    'bottoms': 'Низ',
    'dresses': 'Платья',
  };

  String get _priceNotice => switch ((widget.minPrice, widget.maxPrice)) {
    (final int low, final int high) =>
      'От ${formatPriceAmount(low)} до ${formatPriceAmount(high)} ₽ за вещь',
    (final int low, null) => 'От ${formatPriceAmount(low)} ₽ за вещь',
    (null, final int high) => 'До ${formatPriceAmount(high)} ₽ за вещь',
    _ => '',
  };

  @override
  void initState() {
    super.initState();
    _style = widget.shoeSelection?.styles.first ?? ShoeStyle.loafer;
    _query = TextEditingController(text: widget.initialQuery.trim());
    _category = _categories.containsKey(widget.initialCategory)
        ? widget.initialCategory
        : '';
    _sessionEpoch = widget.controller.navigationSessionEpoch;
    widget.controller.addListener(_onControllerChanged);
    if (widget.controller.catalogueAccepted) {
      WidgetsBinding.instance.addPostFrameCallback((_) => _acceptConsent());
    }
  }

  @override
  void didUpdateWidget(covariant DiscoveryScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.controller, widget.controller) ||
        oldWidget.shoeSelection != widget.shoeSelection) {
      oldWidget.controller.removeListener(_onControllerChanged);
      widget.controller.addListener(_onControllerChanged);
      _invalidateConsent();
    }
  }

  @override
  void dispose() {
    _request++;
    _debounce?.cancel();
    widget.controller.removeListener(_onControllerChanged);
    _query.dispose();
    super.dispose();
  }

  void _onControllerChanged() {
    if (!mounted || _sessionEpoch == widget.controller.navigationSessionEpoch) {
      return;
    }
    _invalidateConsent();
  }

  bool get _hasCurrentConsent =>
      _consented &&
      !_sessionChanged &&
      _sessionEpoch == widget.controller.navigationSessionEpoch;

  void _invalidateConsent() {
    _request++;
    _debounce?.cancel();
    setState(() {
      _sessionEpoch = widget.controller.navigationSessionEpoch;
      _consented = false;
      _sessionChanged = true;
      _products = [];
      _cursor = null;
      _hasMore = false;
      _loading = false;
      _retryMore = false;
      _cursorExpired = false;
      _error = 'Вы сменили аккаунт. Откройте каталог заново.';
    });
  }

  Future<void> _acceptConsent() async {
    if (!mounted || _sessionChanged || _consented) return;
    if (_sessionEpoch != widget.controller.navigationSessionEpoch) {
      _invalidateConsent();
      return;
    }
    if (_rememberConsent) widget.controller.acceptCatalogue();
    final selection = widget.shoeSelection;
    setState(() {
      _consented = true;
      _loading = true;
    });
    if (selection != null) {
      final key = ShoeBookmarks.outfitKey(widget.controller.email, selection);
      _bookmarkKey = key;
      if (key != null) {
        final generation = _request;
        final attached = await ShoeBookmarks.read(key, selection);
        final saved =
            attached ??
            await ShoeBookmarks.read(
              ShoeBookmarks.keyFor(widget.controller.email, selection)!,
              selection,
            );
        if (!mounted || !_hasCurrentConsent || generation != _request) return;
        if (saved != null) {
          _style = saved.$1;
          _bookmarkedStyle = _style;
          _bookmarkedId = attached?.$2;
          _legacyId = attached == null ? saved.$2 : null;
        }
      }
    }
    await _load();
  }

  Future<void> _togglePair(Product pair) async {
    final key = _bookmarkKey;
    if (!mounted ||
        !_hasCurrentConsent ||
        _savingPair ||
        key == null ||
        !_products.contains(pair)) {
      return;
    }
    final removing = pair.id == _bookmarkedId;
    final selection = widget.shoeSelection!;
    final controller = widget.controller;
    final style = _style;
    setState(() => _savingPair = true);
    try {
      if (!removing &&
          (!selection.accepts(pair, style) ||
              !await controller.ensureOutfitSaved(selection.outfit))) {
        throw StateError('Outfit not saved');
      }
      if (!mounted || !_hasCurrentConsent) return;
      await controller.outfitShoes.setPair(key, style, removing ? null : pair);
      if (mounted &&
          _hasCurrentConsent &&
          ModalRoute.of(context)?.isCurrent == true) {
        Navigator.of(context).pop();
      }
    } catch (_) {
      if (mounted && _hasCurrentConsent) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              'Не удалось обновить обувь в образе. Повторите ещё раз.',
            ),
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _savingPair = false);
    }
  }

  void _reset() {
    if (!mounted || !_hasCurrentConsent) return;
    _request++;
    setState(() {
      _products = [];
      _cursor = null;
      _hasMore = false;
      _error = null;
      _loading = true;
    });
  }

  void _queryChanged(String value) {
    _debounce?.cancel();
    if (!mounted || !_hasCurrentConsent) return;
    _reset();
    _debounce = Timer(const Duration(milliseconds: 450), _load);
  }

  Future<void> _filters() async {
    final session = _sessionEpoch;
    final form = GlobalKey<FormState>();
    String? size = _merchantSize;
    String? source = _source;
    final accepted = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Фильтры каталога'),
        scrollable: true,
        content: Form(
          key: form,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              DropdownButtonFormField<String>(
                initialValue: source ?? '',
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Магазин'),
                items: [
                  const DropdownMenuItem(
                    value: '',
                    child: Text('Все магазины'),
                  ),
                  for (final shop in _shops.entries)
                    DropdownMenuItem(value: shop.key, child: Text(shop.value)),
                ],
                onChanged: (value) => source = value == '' ? null : value,
              ),
              if (_supportsLabels) ...[
                const SizedBox(height: 16),
                TextFormField(
                  key: const ValueKey('merchant-size'),
                  initialValue: size?.replaceAll('.', ','),
                  decoration: const InputDecoration(
                    labelText: 'Размер магазина',
                    hintText: '48, 38,5 или XL',
                  ),
                  validator: (value) {
                    final label = (value ?? '').trim().toUpperCase().replaceAll(
                      ',',
                      '.',
                    );
                    if (label.isNotEmpty &&
                        !RegExp(
                          r'^([0-9]{1,2}(\.5)?|XXXS|XXS|XS|S|M|L|XL|XXL|XXXL|[2-6]XL)$',
                        ).hasMatch(label)) {
                      return 'Например, 48, 38,5 или XL';
                    }
                    size = label.isEmpty ? null : label;
                    return null;
                  },
                ),
                const SizedBox(height: 8),
                const Text(
                  'Ищем по маркировке на товаре. Сверьте её с таблицей магазина.',
                  style: AppTextStyles.bodyMuted,
                ),
              ],
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () {
              size = null;
              source = null;
              Navigator.pop(context, true);
            },
            child: const Text('Сбросить'),
          ),
          FilledButton(
            onPressed: () {
              if (form.currentState!.validate()) Navigator.pop(context, true);
            },
            child: const Text('Применить'),
          ),
        ],
      ),
    );
    if (!mounted ||
        accepted != true ||
        !_hasCurrentConsent ||
        session != _sessionEpoch) {
      return;
    }
    _debounce?.cancel();
    _source = source;
    _merchantSize = size;
    _load();
  }

  void _categoryChanged(String category) {
    if (!mounted || !_hasCurrentConsent || _category == category) return;
    _debounce?.cancel();
    _category = category;
    _load();
  }

  Future<void> _load({bool more = false}) async {
    // Consent is local to this route and account. Guard every fetch path,
    // including refresh, debounce and pagination, rather than just initState.
    if (!mounted || !_hasCurrentConsent) return;
    if (more && (_loading || !_hasMore || _cursor == null)) return;
    _debounce?.cancel();
    final request = ++_request;
    final session = widget.controller.navigationSessionEpoch;
    final cursor = more ? _cursor : null;
    setState(() {
      _loading = true;
      _error = null;
      _retryMore = more;
      _cursorExpired = false;
      if (!more) {
        _products = [];
        _cursor = null;
        _hasMore = false;
      }
    });
    try {
      if (!widget.controller.supportsCatalogueDiscovery) {
        throw StateError('Catalogue discovery unavailable');
      }
      final selection = widget.shoeSelection;
      final style = _style;
      final data = await widget.controller.api.catalogueDiscovery(
        merchantSize: selection == null ? _merchantSize : null,
        source: selection == null ? _source : null,
        category: selection == null ? _category : 'shoes',
        query: selection == null
            ? _query.text.trim()
            : style.label.toLowerCase(),
        minPrice: widget.minPrice,
        maxPrice: selection?.maxPrice ?? widget.maxPrice,
        limit: selection == null ? 20 : 40,
        cursor: cursor,
      );
      if (!mounted ||
          !_hasCurrentConsent ||
          request != _request ||
          session != widget.controller.navigationSessionEpoch) {
        return;
      }
      if (_merchantSize != null && data['merchant_size'] != _merchantSize) {
        throw const FormatException('Unsupported size filter');
      }
      if (data['mode'] != 'catalogue_discovery' ||
          data['personalized'] != false ||
          data['size_verification'] != 'not_verified' ||
          data['products'] is! List) {
        throw const FormatException('Invalid catalogue response');
      }
      final rows = (data['products'] as List).map((row) {
        if (row is! Map) {
          throw const FormatException('Invalid catalogue product');
        }
        final product = Product.fromApi(Map<String, dynamic>.from(row));
        if (!product.catalogueDiscovery ||
            product.sizeVerification != 'not_verified') {
          throw const FormatException('Missing catalogue product metadata');
        }
        return product;
      }).toList();
      final hasMore = data['has_more'] == true;
      final nextCursor = data['next_cursor'] as String?;
      if (hasMore &&
          (nextCursor == null || nextCursor.isEmpty || nextCursor == cursor)) {
        throw const FormatException('Invalid catalogue cursor');
      }
      final merged = [..._products];
      final savedId = _bookmarkedId ?? _legacyId;
      var missing = false;
      if (!more &&
          selection != null &&
          savedId != null &&
          style == _bookmarkedStyle) {
        var saved = rows.where((p) => p.id == savedId).firstOrNull;
        if (saved == null) {
          try {
            final raw = await widget.controller.api.catalogueDiscoveryProduct(
              savedId,
            );
            saved = Product.fromApi(raw);
          } catch (_) {
            // A stale local bookmark should never block browsing fresh offers.
          }
          if (!mounted || !_hasCurrentConsent || request != _request) return;
        }
        if (_bookmarkedId == savedId) {
          widget.controller.outfitShoes.rechecked(
            _bookmarkKey!,
            savedId,
            saved,
          );
        }
        if (saved != null &&
            saved.id == savedId &&
            selection.accepts(saved, style)) {
          merged.add(saved);
        } else {
          missing = true;
        }
      }
      final identities = merged
          .expand((product) => product.identityKeys)
          .toSet();
      for (final product in selection?.arrange(rows, style) ?? rows) {
        if (identities.intersection(product.identityKeys).isEmpty) {
          merged.add(product);
          identities.addAll(product.identityKeys);
        }
      }
      setState(() {
        _supportsLabels = data.containsKey('merchant_size');
        if (!more) _pairMissing = missing;
        _products = merged;
        _cursor = hasMore ? nextCursor : null;
        _hasMore = hasMore;
        _loading = false;
      });
    } catch (error) {
      if (!mounted ||
          !_hasCurrentConsent ||
          request != _request ||
          session != widget.controller.navigationSessionEpoch) {
        return;
      }
      setState(() {
        _loading = false;
        _cursorExpired =
            cursor != null &&
            error is DioException &&
            error.response?.statusCode == 422;
        if (_cursorExpired) {
          _cursor = null;
          _hasMore = false;
          _retryMore = false;
        }
        _error = _cursorExpired
            ? 'Каталог изменился. Обновите список товаров.'
            : widget.controller.supportsCatalogueDiscovery
            ? 'Не удалось загрузить каталог. Проверьте интернет и попробуйте снова.'
            : 'Каталог пока недоступен. Попробуйте открыть его позже.';
      });
    }
  }

  void _openProduct(Product product) {
    if (!mounted || !_hasCurrentConsent) return;
    FocusScope.of(context).unfocus();
    final selection = widget.shoeSelection;
    final request = _request;
    final index = _products.indexOf(product);
    final wasMissing = _pairMissing;
    void updatePair(Product? latest) {
      if (!mounted ||
          !_hasCurrentConsent ||
          request != _request ||
          selection == null ||
          index < 0) {
        return;
      }
      if (product.id == _bookmarkedId) {
        widget.controller.outfitShoes.rechecked(
          _bookmarkKey!,
          product.id,
          latest,
        );
      }
      final valid = latest != null && selection.accepts(latest, _style);
      setState(() {
        _products.removeWhere((item) => item.id == product.id);
        if (valid) _products.insert(index, latest);
        _pairMissing = !valid || (wasMissing && product.id != _bookmarkedId);
      });
    }

    // Discovery deliberately does not emit recommendation/Taste events.
    Navigator.push(
      context,
      MaterialPageRoute(
        builder: (_) => ProductDetailScreen(
          controller: widget.controller,
          card: FeedCard(product: product, reason: ''),
          onCatalogueChecked: selection == null ? null : updatePair,
          eventMeta: const {'surface': 'catalogue_discovery'},
        ),
      ),
    );
  }

  Widget _consentNotice() => ListView(
    padding: const EdgeInsets.fromLTRB(16, 20, 16, 24),
    children: [
      SoftCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Icon(
              Icons.straighten_outlined,
              color: AppColors.accent,
              size: 32,
            ),
            const SizedBox(height: 16),
            const Text('Размер не проверен', style: AppTextStyles.sectionTitle),
            if (widget.minPrice != null || widget.maxPrice != null) ...[
              const SizedBox(height: 12),
              Text(_priceNotice, style: AppTextStyles.body),
            ],
            const SizedBox(height: 12),
            Text(
              widget.shoeSelection == null
                  ? 'В этом каталоге размер нужно сверить на сайте магазина.'
                  : 'Здесь можно сравнить пары с одеждой. Размер обуви нужно сверить на сайте магазина.',
              style: AppTextStyles.bodyMuted,
            ),
            CheckboxListTile(
              key: const ValueKey('catalogue-remember-consent'),
              controlAffinity: ListTileControlAffinity.leading,
              contentPadding: EdgeInsets.zero,
              value: _rememberConsent,
              title: const Text(
                'Не напоминать до выхода из аккаунта',
                style: AppTextStyles.body,
              ),
              onChanged: (value) =>
                  setState(() => _rememberConsent = value == true),
            ),
            const SizedBox(height: 12),
            SizedBox(
              width: double.infinity,
              child: FilledButton(
                key: const ValueKey('catalogue-consent-accept'),
                onPressed: _acceptConsent,
                style: FilledButton.styleFrom(
                  backgroundColor: AppColors.accent,
                  foregroundColor: AppColors.onAccent,
                  minimumSize: const Size(0, 54),
                  padding: const EdgeInsets.symmetric(
                    horizontal: 16,
                    vertical: 14,
                  ),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(16),
                  ),
                ),
                child: const Text(
                  'Понимаю, показать каталог',
                  textAlign: TextAlign.center,
                  style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700),
                ),
              ),
            ),
            const SizedBox(height: 12),
            SecondaryButton(
              key: const ValueKey('catalogue-consent-cancel'),
              label: 'Вернуться',
              onPressed: () => Navigator.maybePop(context),
            ),
          ],
        ),
      ),
    ],
  );

  Widget _changedSessionNotice() => ListView(
    padding: const EdgeInsets.all(16),
    children: [SoftCard(child: Text(_error!, style: AppTextStyles.bodyMuted))],
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: AppColors.bg,
    appBar: AppBar(
      title: Text(
        widget.shoeSelection == null ? 'Каталог магазинов' : 'Обувь к образу',
      ),
    ),
    body: SafeArea(
      top: false,
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 680),
          child: _sessionChanged
              ? _changedSessionNotice()
              : !_consented
              ? _consentNotice()
              : RefreshIndicator(
                  onRefresh: _load,
                  child: CustomScrollView(
                    keyboardDismissBehavior:
                        ScrollViewKeyboardDismissBehavior.onDrag,
                    physics: const AlwaysScrollableScrollPhysics(),
                    slivers: [
                      if (widget.shoeSelection case final selection?)
                        SliverToBoxAdapter(
                          child: ShoePreview(
                            selection: selection,
                            style: _style,
                            products: _products,
                            bookmarkedId: _bookmarkedId,
                            missing:
                                _pairMissing && !_loading && _error == null,
                            saving: _savingPair,
                            onBookmark: _bookmarkKey == null
                                ? null
                                : _togglePair,
                            onOpen: _openProduct,
                            onStyle: (style) {
                              if (!_hasCurrentConsent) return;
                              _style = style;
                              _load();
                            },
                          ),
                        )
                      else ...[
                        SliverPadding(
                          padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
                          sliver: SliverToBoxAdapter(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                const CatalogueSizeNotice(),
                                if (widget.minPrice != null ||
                                    widget.maxPrice != null) ...[
                                  const SizedBox(height: 12),
                                  Text(_priceNotice, style: AppTextStyles.body),
                                ],
                                const SizedBox(height: 16),
                                TextField(
                                  key: const ValueKey('catalogue-query'),
                                  controller: _query,
                                  enabled: !_sessionChanged,
                                  maxLength: 160,
                                  textInputAction: TextInputAction.search,
                                  decoration: InputDecoration(
                                    hintText: 'Название, категория или бренд',
                                    counterText: '',
                                    prefixIcon: const Icon(Icons.search),
                                    suffixIcon: _query.text.isEmpty
                                        ? null
                                        : IconButton(
                                            tooltip: 'Очистить поиск',
                                            icon: const Icon(Icons.close),
                                            onPressed: () {
                                              _query.clear();
                                              _queryChanged('');
                                            },
                                          ),
                                  ),
                                  onChanged: _queryChanged,
                                  onSubmitted: (_) {
                                    FocusScope.of(context).unfocus();
                                    _load();
                                  },
                                ),
                                const SizedBox(height: 12),
                                Wrap(
                                  spacing: 8,
                                  runSpacing: 8,
                                  children: [
                                    ActionChip(
                                      key: const ValueKey('catalogue-filters'),
                                      avatar: const Icon(Icons.tune, size: 18),
                                      label: Text(
                                        [
                                          _shops[_source] ?? 'Все магазины',
                                          if (_merchantSize != null)
                                            _merchantSize!.replaceAll('.', ',')
                                          else if (_supportsLabels)
                                            'Размер',
                                        ].join(' · '),
                                      ),
                                      onPressed: _sessionChanged
                                          ? null
                                          : _filters,
                                    ),
                                    ..._categories.entries.map(
                                      (entry) => ChoiceChip(
                                        key: ValueKey(
                                          'catalogue-category-${entry.key}',
                                        ),
                                        label: Text(entry.value),
                                        selected: _category == entry.key,
                                        onSelected: _sessionChanged
                                            ? null
                                            : (_) =>
                                                  _categoryChanged(entry.key),
                                      ),
                                    ),
                                  ],
                                ),
                              ],
                            ),
                          ),
                        ),
                        SliverPadding(
                          padding: const EdgeInsets.symmetric(horizontal: 16),
                          sliver: SliverLayoutBuilder(
                            builder: (context, constraints) {
                              final width =
                                  (constraints.crossAxisExtent - 12) / 2;
                              final scale = MediaQuery.textScalerOf(
                                context,
                              ).scale(1).clamp(1.0, double.infinity);
                              return SliverGrid.builder(
                                itemCount: _products.length,
                                gridDelegate:
                                    SliverGridDelegateWithFixedCrossAxisCount(
                                      crossAxisCount: 2,
                                      crossAxisSpacing: 12,
                                      mainAxisSpacing: 12,
                                      mainAxisExtent:
                                          (width - 24) * 1.25 +
                                          24 +
                                          180 * scale,
                                    ),
                                itemBuilder: (context, index) {
                                  final product = _products[index];
                                  return Semantics(
                                    button: true,
                                    label:
                                        'Открыть ${product.title}. Размер нужно уточнить у магазина.',
                                    child: SoftCard(
                                      padding: const EdgeInsets.all(12),
                                      child: InkWell(
                                        key: ValueKey(
                                          'catalogue-product-${product.id}',
                                        ),
                                        onTap: () => _openProduct(product),
                                        borderRadius: BorderRadius.circular(12),
                                        child: Column(
                                          crossAxisAlignment:
                                              CrossAxisAlignment.start,
                                          children: [
                                            AspectRatio(
                                              aspectRatio: 0.8,
                                              child: ProductFillImage(
                                                imageUrl: product.imageUrl,
                                                showRetry: false,
                                                borderRadius:
                                                    BorderRadius.circular(12),
                                              ),
                                            ),
                                            const SizedBox(height: 10),
                                            Text(
                                              product.brand,
                                              maxLines: 1,
                                              overflow: TextOverflow.ellipsis,
                                              style: AppTextStyles.caption,
                                            ),
                                            const SizedBox(height: 4),
                                            Text(
                                              product.title,
                                              maxLines: 2,
                                              overflow: TextOverflow.ellipsis,
                                              style: AppTextStyles.body
                                                  .copyWith(
                                                    fontWeight: FontWeight.w600,
                                                  ),
                                            ),
                                            const SizedBox(height: 8),
                                            Text(
                                              formatProductPrice(
                                                product.price,
                                                product.currency,
                                              ),
                                              style: AppTextStyles.price
                                                  .copyWith(fontSize: 16),
                                            ),
                                            const SizedBox(height: 6),
                                            MerchantSizeSummary(
                                              product: product,
                                            ),
                                          ],
                                        ),
                                      ),
                                    ),
                                  );
                                },
                              );
                            },
                          ),
                        ),
                      ],
                      SliverPadding(
                        padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
                        sliver: SliverToBoxAdapter(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              if (_loading)
                                const Padding(
                                  padding: EdgeInsets.all(24),
                                  child: Center(
                                    child: CircularProgressIndicator(),
                                  ),
                                ),
                              if (_error != null)
                                SoftCard(
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: [
                                      Text(
                                        _error!,
                                        style: AppTextStyles.bodyMuted,
                                      ),
                                      if (!_sessionChanged) ...[
                                        const SizedBox(height: 12),
                                        SecondaryButton(
                                          label: _cursorExpired
                                              ? 'Обновить каталог'
                                              : 'Повторить',
                                          onPressed: () =>
                                              _load(more: _retryMore),
                                        ),
                                      ],
                                    ],
                                  ),
                                ),
                              if (!_loading &&
                                  _error == null &&
                                  _products.isEmpty)
                                SoftCard(
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: [
                                      const Text(
                                        'Пока ничего не найдено',
                                        style: AppTextStyles.sectionTitle,
                                      ),
                                      const SizedBox(height: 8),
                                      Text(
                                        widget.shoeSelection == null
                                            ? 'Попробуйте другую категорию или более общий запрос.'
                                            : _hasMore
                                            ? 'Посмотрите следующую страницу каталога.'
                                            : widget
                                                      .shoeSelection!
                                                      .styles
                                                      .length >
                                                  1
                                            ? 'Подходящих пар этого фасона пока нет. Попробуйте другой фасон.'
                                            : 'Подходящих пар этого фасона пока нет.',
                                        style: AppTextStyles.bodyMuted,
                                      ),
                                      if (widget.shoeSelection != null &&
                                          !_hasMore)
                                        TextButton.icon(
                                          icon: const Icon(
                                            Icons.storefront_outlined,
                                          ),
                                          label: const Text(
                                            'Вся обувь в этом бюджете',
                                          ),
                                          onPressed: () => Navigator.push(
                                            context,
                                            MaterialPageRoute(
                                              builder: (_) => DiscoveryScreen(
                                                controller: widget.controller,
                                                initialCategory: 'shoes',
                                                maxPrice: widget
                                                    .shoeSelection!
                                                    .maxPrice,
                                              ),
                                            ),
                                          ),
                                        ),
                                    ],
                                  ),
                                ),
                              if (_hasMore && !_loading && _error == null)
                                SecondaryButton(
                                  key: const ValueKey('catalogue-more'),
                                  label: 'Показать ещё',
                                  onPressed: () => _load(more: true),
                                ),
                            ],
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
        ),
      ),
    ),
  );
}
