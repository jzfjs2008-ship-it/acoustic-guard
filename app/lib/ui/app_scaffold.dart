library;

import 'package:flutter/material.dart';
import '../core/app_theme.dart';
import 'detect_page.dart';
import 'migration_page.dart';
import 'recognition_page.dart';
import 'spectrum_page.dart';

/// 应用根：持有主题状态，包裹 MaterialApp。
class AppScaffold extends StatefulWidget {
  const AppScaffold({super.key});

  @override
  State<AppScaffold> createState() => _AppScaffoldState();
}

class _AppScaffoldState extends State<AppScaffold> {
  bool _dark = true;

  void _toggleTheme() => setState(() => _dark = !_dark);

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: '声纹巡检',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light(),
      darkTheme: AppTheme.dark(),
      themeMode: _dark ? ThemeMode.dark : ThemeMode.light,
      home: AppHome(dark: _dark, onToggleTheme: _toggleTheme),
    );
  }
}

/// 主界面：底部导航 + 页面。
class AppHome extends StatefulWidget {
  final bool dark;
  final VoidCallback onToggleTheme;
  const AppHome({required this.dark, required this.onToggleTheme, super.key});

  @override
  State<AppHome> createState() => _AppHomeState();
}

class _AppHomeState extends State<AppHome> {
  int _index = 0;

  static const _titles = ['巡检', '识别', '实时', '数据'];
  static const _pages = [
    DetectPage(),
    RecognitionPage(),
    SpectrumPage(),
    MigrationPage(),
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        leading: const Padding(
          padding: EdgeInsets.only(left: 12),
          child: Icon(Icons.graphic_eq, size: 26),
        ),
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('声纹巡检',
                style: TextStyle(fontWeight: FontWeight.w700, fontSize: 18)),
            Text('工厂设备声纹检测 · ${_titles[_index]}',
                style: Theme.of(context)
                    .textTheme
                    .bodySmall
                    ?.copyWith(color: Theme.of(context).disabledColor)),
          ],
        ),
        actions: [
          IconButton(
            tooltip: widget.dark ? '切换浅色' : '切换深色',
            icon: Icon(widget.dark
                ? Icons.light_mode_outlined
                : Icons.dark_mode_outlined),
            onPressed: widget.onToggleTheme,
          ),
          const SizedBox(width: 4),
        ],
      ),
      body: IndexedStack(index: _index, children: _pages),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (i) => setState(() => _index = i),
        destinations: const [
          NavigationDestination(
              icon: Icon(Icons.radar_outlined),
              selectedIcon: Icon(Icons.radar),
              label: '巡检'),
          NavigationDestination(
              icon: Icon(Icons.fingerprint_outlined),
              selectedIcon: Icon(Icons.fingerprint),
              label: '识别'),
          NavigationDestination(
              icon: Icon(Icons.show_chart),
              selectedIcon: Icon(Icons.query_stats),
              label: '实时'),
          NavigationDestination(
              icon: Icon(Icons.folder_open_outlined),
              selectedIcon: Icon(Icons.folder_open),
              label: '数据'),
        ],
      ),
    );
  }
}
