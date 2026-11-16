import '../logging/app_logger.dart';

enum ItemForm { solid, liquid, gas }

class GameItem {
  final String className;
  final String name;
  final String description;
  final String unlockedBy;
  final int stackSize;
  final int energy;
  final double radioactive;
  final bool canBeDiscarded;
  final int sinkPoints;
  final String? abbreviation;
  final ItemForm form;
  final String fluidColor;
  final bool alienItem;
  final String? assetPath;
  final bool isSupplemental;
  final String? wikiPage;

  const GameItem({
    required this.className,
    required this.name,
    required this.description,
    required this.unlockedBy,
    required this.stackSize,
    required this.energy,
    required this.radioactive,
    required this.canBeDiscarded,
    required this.sinkPoints,
    this.abbreviation,
    required this.form,
    required this.fluidColor,
    required this.alienItem,
    this.assetPath,
    this.isSupplemental = false,
    this.wikiPage,
  });

  String get wikiUrl {
    final slug = (wikiPage ?? name).replaceAll(' ', '_');
    return 'https://satisfactory.wiki.gg/wiki/$slug';
  }

  String get imagePath =>
      assetPath ?? 'assets/images/${name.replaceAll(' ', '_')}.webp';

  bool get isFluid => form == ItemForm.liquid || form == ItemForm.gas;
  bool get isRadioactive => radioactive > 0;

  factory GameItem.fromJson(Map<String, dynamic> json) {
    final assetPath = json['assetPath'] as String?;
    if (assetPath == null || assetPath.isEmpty) {
      final name = json['name'] as String?;
      final className = json['className'] as String?;
      appLogger.w(
        'Missing assetPath for item: ${name ?? 'Unknown'} '
        '(class: ${className ?? 'Unknown'})',
      );
    }
    return GameItem(
      className: json['className'] as String,
      name: json['name'] as String,
      description: (json['description'] as String? ?? '')
          .replaceAll('<br>', '\n')
          .replaceAll(RegExp(r'<[^>]*>'), ''),
      unlockedBy: json['unlockedBy'] as String? ?? '',
      stackSize: (json['stackSize'] as num?)?.toInt() ?? 0,
      energy: (json['energy'] as num?)?.toInt() ?? 0,
      radioactive: (json['radioactive'] as num?)?.toDouble() ?? 0,
      canBeDiscarded: json['canBeDiscarded'] as bool? ?? false,
      sinkPoints: (json['sinkPoints'] as num?)?.toInt() ?? 0,
      abbreviation: json['abbreviation'] as String?,
      form: _parseForm(json['form'] as String?),
      fluidColor: json['fluidColor'] as String? ?? '#ffffff',
      alienItem: json['alienItem'] as bool? ?? false,
      assetPath: assetPath,
      isSupplemental: json['supplemental'] as bool? ?? false,
      wikiPage: json['wikiPage'] as String?,
    );
  }

  static ItemForm _parseForm(String? form) {
    switch (form) {
      case 'liquid':
        return ItemForm.liquid;
      case 'gas':
        return ItemForm.gas;
      default:
        return ItemForm.solid;
    }
  }
}

class RecipeItem {
  final String className;
  final String name;
  final num amount;
  final GameItem? itemData;

  const RecipeItem({
    required this.className,
    required this.name,
    required this.amount,
    this.itemData,
  });

  String get wikiUrl {
    if (itemData != null) return itemData!.wikiUrl;
    final slug = name.replaceAll(' ', '_');
    return 'https://satisfactory.wiki.gg/wiki/$slug';
  }

  String get imagePath =>
      itemData?.imagePath ?? 'assets/images/${name.replaceAll(' ', '_')}.webp';

  bool get isFluid => itemData?.isFluid ?? false;

  String get displayAmount {
    if (isFluid) {
      return '${amount}m³';
    }
    return amount.toString();
  }
}
