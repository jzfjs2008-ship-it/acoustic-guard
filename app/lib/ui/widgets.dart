import 'package:flutter/material.dart';
import '../core/app_theme.dart';

/// 判定标签：正常/异常/漂移/待复核/环境噪声，颜色语义化。
class VerdictBadge extends StatelessWidget {
  final String text;
  const VerdictBadge(this.text, {super.key});

  Color get _color {
    switch (text) {
      case '异常':
      case 'fault':
      case '故障':
        return AppTheme.danger;
      case '漂移':
      case '待复核':
      case '环境噪声':
        return AppTheme.warning;
      case '无效':
        return Colors.grey;
      case '正常':
      case 'idle':
      case '空载':
      case 'loaded':
      case '负载':
        return AppTheme.success;
      default:
        return AppTheme.info;
    }
  }

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      decoration: BoxDecoration(
        color: _color.withValues(alpha: 0.14),
        borderRadius: BorderRadius.circular(999),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.circle, size: 8, color: _color),
          const SizedBox(width: 8),
          Text(text,
              style: TextStyle(
                  color: _color, fontWeight: FontWeight.w700, fontSize: 13)),
        ],
      ),
    );
  }
}

/// 区块标题：图标 + 标题 + 可选副标题。
class SectionHeader extends StatelessWidget {
  final IconData icon;
  final String title;
  final String? subtitle;
  const SectionHeader(
      this.icon, this.title, {this.subtitle, super.key});

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Container(
          padding: const EdgeInsets.all(9),
          decoration: BoxDecoration(
            color: Theme.of(context).colorScheme.primary.withValues(alpha: 0.12),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Icon(icon,
              size: 20, color: Theme.of(context).colorScheme.primary),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(title,
                  style: Theme.of(context)
                      .textTheme
                      .titleMedium
                      ?.copyWith(fontWeight: FontWeight.w700)),
              if (subtitle != null)
                Text(subtitle!,
                    style: Theme.of(context)
                        .textTheme
                        .bodySmall
                        ?.copyWith(color: Theme.of(context).disabledColor)),
            ],
          ),
        ),
      ],
    );
  }
}

/// 指标卡：大数字 + 说明，等宽排列。
class MetricTile extends StatelessWidget {
  final String label;
  final String value;
  final Color? color;
  const MetricTile(this.label, this.value, {this.color, super.key});

  @override
  Widget build(BuildContext context) {
    return Expanded(
      child: Container(
        padding: const EdgeInsets.symmetric(vertical: 14, horizontal: 8),
        decoration: BoxDecoration(
          color: Theme.of(context).colorScheme.surfaceContainerHighest
              .withValues(alpha: 0.35),
          borderRadius: BorderRadius.circular(14),
        ),
        child: Column(
          children: [
            Text(value,
                style: Theme.of(context)
                    .textTheme
                    .headlineSmall
                    ?.copyWith(fontWeight: FontWeight.w700, color: color),
                textAlign: TextAlign.center),
            const SizedBox(height: 4),
            Text(label,
                style: Theme.of(context)
                    .textTheme
                    .bodySmall
                    ?.copyWith(color: Theme.of(context).disabledColor),
                textAlign: TextAlign.center),
          ],
        ),
      ),
    );
  }
}

/// 主操作按钮：录音中显示进度与倒计时，可点击停止。
class RecordButton extends StatelessWidget {
  final bool busy;
  final bool recording;
  final String label;
  final int? secondsLeft;
  final VoidCallback onPressed;
  const RecordButton({
    required this.busy,
    required this.recording,
    required this.label,
    required this.onPressed,
    this.secondsLeft,
    super.key,
  });

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return SizedBox(
      width: double.infinity,
      height: AppTheme.touchTarget + 8,
      child: FilledButton(
        onPressed: onPressed,
        style: FilledButton.styleFrom(
          backgroundColor: recording ? AppTheme.danger : scheme.primary,
          shape:
              RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        ),
        child: busy
            ? Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  const SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(
                          strokeWidth: 2.5, color: Colors.white)),
                  const SizedBox(width: 12),
                  Text(recording
                      ? '录音中 ${secondsLeft ?? ''}s · 点击停止'
                      : '分析中…'),
                ],
              )
            : Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(recording ? Icons.stop : Icons.mic, size: 20),
                  const SizedBox(width: 10),
                  Text(label),
                ],
              ),
      ),
    );
  }
}

/// 空状态：图标 + 文案。
class EmptyState extends StatelessWidget {
  final IconData icon;
  final String message;
  const EmptyState(this.icon, this.message, {super.key});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 40),
      child: Column(
        children: [
          Icon(icon,
              size: 52, color: Theme.of(context).disabledColor.withValues(alpha: 0.5)),
          const SizedBox(height: 16),
          Text(message,
              style: Theme.of(context)
                  .textTheme
                  .bodyMedium
                  ?.copyWith(color: Theme.of(context).disabledColor)),
        ],
      ),
    );
  }
}

/// 错误提示条：带图标与重试动作。
class ErrorBanner extends StatelessWidget {
  final String message;
  final VoidCallback? onRetry;
  const ErrorBanner(this.message, {this.onRetry, super.key});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: AppTheme.danger.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        children: [
          const Icon(Icons.error_outline, color: AppTheme.danger, size: 20),
          const SizedBox(width: 10),
          Expanded(
              child: Text(message,
                  style: const TextStyle(color: AppTheme.danger, fontSize: 13))),
          if (onRetry != null)
            TextButton(onPressed: onRetry, child: const Text('重试')),
        ],
      ),
    );
  }
}
