import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../lib/data/game_data_repository.dart';
import '../lib/data/production_planner.dart';
import '../lib/providers/game_data_provider.dart';
import '../lib/providers/item_browser_provider.dart';
import '../lib/ui/screens/settings_screen.dart';
import '../lib/ui/widgets/item_card.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late GameDataRepository repository;

  setUpAll(() async {
    repository = GameDataRepository();
    await repository.load();
  });

  test('bundled data loads with the recorded counts and new content', () {
    final outputs = repository.manifest['outputs'] as Map<String, dynamic>;
    expect(repository.recipes.length, outputs['recipes.json']['count']);
    expect(
      repository.items.length,
      outputs['items.json']['count'] + outputs['buildings.json']['count'],
    );
    expect(repository.getItem('Desc_FluidTruck_C'), isNotNull);
    expect(repository.getItem('Desc_XmasDataCartridge1_C'), isNotNull);
    expect(repository.manifest['gameVersion'], isNull);
  });

  test('all recipe inputs and outputs resolve to catalog records', () {
    for (final recipe in repository.recipes) {
      for (final item in [...recipe.ingredients, ...recipe.products]) {
        expect(item.itemData, isNotNull, reason: recipe.className);
      }
    }
    expect(repository.manifest['knownReferenceGaps'], 0);
  });

  test('supplements preserve provenance without inventing technical properties', () async {
    final buildings = jsonDecode(
      await rootBundle.loadString('assets/data/buildings.json'),
    ) as Map<String, dynamic>;
    final supplements = repository.items.values.where((item) => item.isSupplemental);
    expect(supplements.length, 61);
    expect(supplements.length, repository.manifest['supplementalBuildings']);
    for (final item in supplements) {
      final record = (buildings[item.className] as List).single as Map<String, dynamic>;
      final source = record['supplementalSource'] as Map<String, dynamic>;
      final recipe = repository.recipes.singleWhere(
        (recipe) => recipe.className == source['recipe'],
      );
      expect(item.name, recipe.name);
      expect(recipe.isBuildRecipe, isTrue);
      expect(recipe.productFor(item.className), isNotNull);
      expect(item.wikiUrl, 'https://satisfactory.wiki.gg/wiki/Foundations');
      expect(recipe.productFor(item.className)!.wikiUrl, item.wikiUrl);
      for (final property in ['stackSize', 'energy', 'sinkPoints', 'form', 'powerUsage']) {
        expect(record.containsKey(property), isFalse, reason: item.className);
      }
    }
  });

  test('supplemental construction records are excluded from the solid inventory filter', () {
    final container = ProviderContainer(
      overrides: [gameDataRepositoryProvider.overrideWithValue(repository)],
    );
    addTearDown(container.dispose);
    container.read(itemFilterProvider.notifier).state = ItemFilter.solid;
    expect(
      container.read(filteredItemsProvider).any((item) => item.isSupplemental),
      isFalse,
    );
  });

  test('every catalog item and building has a bundled icon', () async {
    final paths = repository.items.values.map((item) => item.imagePath).toSet();
    for (final path in paths) {
      final image = await rootBundle.load(path);
      expect(image.lengthInBytes, greaterThan(0), reason: path);
    }
  });

  test('Nitro Rocket Fuel retains its cycle time and production rates', () {
    final recipe = repository.recipes.singleWhere(
      (recipe) => recipe.className == 'Recipe_Alternate_RocketFuel_Nitro_C',
    );
    expect(recipe.duration, 2.4);
    expect(recipe.outputPerMinuteFor('Desc_RocketFuel_C'), 150);
    final plan = ProductionPlanner(repository.recipes).buildPlan(
      recipe: recipe,
      targetClassName: 'Desc_RocketFuel_C',
      targetRatePerMinute: 150,
      maxDepth: 1,
    );
    expect(plan.machines, 1);
    expect(
      plan.inputs.singleWhere(
        (input) => input.item.className == 'Desc_LiquidFuel_C',
      ).ratePerMinute,
      100,
    );
  });

  test('Battery retains fractional fluid quantities', () {
    final recipe = repository.recipes.singleWhere(
      (recipe) => recipe.className == 'Recipe_Battery_C',
    );
    final acid = recipe.ingredients.singleWhere(
      (item) => item.className == 'Desc_SulfuricAcid_C',
    );
    expect(acid.amount, 2.5);
    expect(acid.displayAmount, '2.5m³');
    expect(recipe.outputPerMinuteFor('Desc_Water_C'), 30);
    final plan = ProductionPlanner(repository.recipes).buildPlan(
      recipe: recipe,
      targetClassName: 'Desc_Battery_C',
      targetRatePerMinute: 20,
      maxDepth: 1,
    );
    expect(
      plan.inputs.singleWhere(
        (input) => input.item.className == 'Desc_SulfuricAcid_C',
      ).ratePerMinute,
      50,
    );
  });

  testWidgets('Settings identifies the wiki snapshot without a game version', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [gameDataRepositoryProvider.overrideWithValue(repository)],
        child: const MaterialApp(home: SettingsScreen()),
      ),
    );
    await tester.pumpAndSettle();
    final pages = repository.manifest['pages'] as Map<String, dynamic>;
    expect(find.text('Loading data revision…'), findsNothing);
    expect(find.textContaining('Wiki data snapshot'), findsOneWidget);
    expect(
      find.textContaining('recipes: r${pages['recipes']['revision']}'),
      findsOneWidget,
    );
    expect(find.textContaining('Game version: unverified'), findsOneWidget);
  });

  testWidgets('supplemental item cards do not claim an inventory form', (tester) async {
    final item = repository.getItem('Desc_QuarterPipeMiddle_Ficsit_4x1_C')!;
    await tester.pumpWidget(
      MaterialApp(home: Scaffold(body: ItemListCard(item: item))),
    );
    await tester.pumpAndSettle();
    expect(find.text(item.name), findsOneWidget);
    expect(find.text('Solid'), findsNothing);
  });
}
