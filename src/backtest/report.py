"""
Backtest Report Generator

Generate reports and visualizations from backtest results.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import List, Tuple, Optional
from pathlib import Path
import json

from src.backtest.metrics import BacktestMetrics, TradeResult, format_metrics_table


@dataclass
class BacktestReport:
    """Complete backtest report."""
    metrics: BacktestMetrics
    trades: List[TradeResult]
    equity_curve: List[Tuple[datetime, Decimal]]
    config: dict
    generated_at: str = ""
    
    def __post_init__(self):
        if not self.generated_at:
            self.generated_at = datetime.now().isoformat()


def generate_report(
    metrics: BacktestMetrics,
    trades: List[TradeResult],
    equity_curve: List[Tuple[datetime, Decimal]],
    config: dict = None,
    output_dir: str = None,
) -> BacktestReport:
    """
    Generate a complete backtest report.
    
    Args:
        metrics: Calculated metrics
        trades: List of trade results
        equity_curve: Equity curve data
        config: Backtest configuration
        output_dir: Optional directory to save report files
        
    Returns:
        BacktestReport
    """
    report = BacktestReport(
        metrics=metrics,
        trades=trades,
        equity_curve=equity_curve,
        config=config or {},
    )
    
    if output_dir:
        save_report(report, output_dir)
    
    return report


def save_report(report: BacktestReport, output_dir: str) -> None:
    """
    Save report files to directory.
    
    Creates:
    - summary.txt: Text summary
    - trades.json: Trade list in JSON
    - equity_curve.json: Equity curve data
    - metrics.json: All metrics
    """
    path = Path(output_dir)
    path.mkdir(parents=True, exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # 1. Summary text
    summary = generate_summary_text(report)
    with open(path / f"backtest_{timestamp}_summary.txt", "w", encoding="utf-8") as f:
        f.write(summary)
    
    # 2. Trades JSON
    trades_data = [
        {
            "entry_time": t.entry_time,
            "exit_time": t.exit_time,
            "side": t.side,
            "entry_price": str(t.entry_price),
            "exit_price": str(t.exit_price),
            "quantity": str(t.quantity),
            "pnl": str(t.pnl),
            "pnl_percent": f"{t.pnl_percent:.4f}",
            "pnl_r": f"{t.pnl_r:.2f}",
            "exit_reason": t.exit_reason,
            "duration_hours": f"{t.duration_hours:.1f}",
        }
        for t in report.trades
    ]
    with open(path / f"backtest_{timestamp}_trades.json", "w") as f:
        json.dump(trades_data, f, indent=2)
    
    # 3. Metrics JSON
    with open(path / f"backtest_{timestamp}_metrics.json", "w") as f:
        json.dump(report.metrics.to_dict(), f, indent=2)
    
    # 4. Equity curve JSON
    equity_data = [
        {"timestamp": ts.isoformat(), "equity": str(eq)}
        for ts, eq in report.equity_curve
    ]
    with open(path / f"backtest_{timestamp}_equity.json", "w") as f:
        json.dump(equity_data, f, indent=2)


def generate_summary_text(report: BacktestReport) -> str:
    """Generate text summary of backtest."""
    lines = [
        "=" * 60,
        "ANTIGRAVITY BACKTEST REPORT",
        f"Generated: {report.generated_at}",
        "=" * 60,
        "",
        format_metrics_table(report.metrics),
        "",
        "=" * 60,
        "TRADE DISTRIBUTION",
        "=" * 60,
        "",
    ]
    
    # Exit reason breakdown
    exit_reasons = {}
    for t in report.trades:
        reason = t.exit_reason
        if reason not in exit_reasons:
            exit_reasons[reason] = {"count": 0, "pnl": Decimal("0")}
        exit_reasons[reason]["count"] += 1
        exit_reasons[reason]["pnl"] += t.pnl
    
    lines.append("Exit Reasons:")
    for reason, data in exit_reasons.items():
        lines.append(f"  {reason}: {data['count']} trades, PnL: {data['pnl']}")
    
    lines.append("")
    
    # Side breakdown
    longs = [t for t in report.trades if t.side == "BUY"]
    shorts = [t for t in report.trades if t.side == "SELL"]
    
    lines.append("By Side:")
    if longs:
        long_pnl = sum(t.pnl for t in longs)
        long_wins = sum(1 for t in longs if t.pnl > 0)
        lines.append(f"  LONG:  {len(longs)} trades | {long_wins} wins | PnL: {long_pnl}")
    if shorts:
        short_pnl = sum(t.pnl for t in shorts)
        short_wins = sum(1 for t in shorts if t.pnl > 0)
        lines.append(f"  SHORT: {len(shorts)} trades | {short_wins} wins | PnL: {short_pnl}")
    
    lines.append("")
    lines.append("=" * 60)
    
    # Verdict
    verdict = evaluate_backtest(report.metrics)
    lines.extend([
        "",
        "VERDICT",
        "=" * 60,
        verdict,
        "",
        "=" * 60,
    ])
    
    return "\n".join(lines)


def evaluate_backtest(metrics: BacktestMetrics) -> str:
    """
    Evaluate backtest results against success criteria.
    
    Criteria from PRD:
    - Expectancy >= 0.05R
    - Max Drawdown < psychological limit (10% as default)
    """
    issues = []
    passes = []
    
    # 1. Expectancy check
    if metrics.expectancy >= 0.05:
        passes.append(f"✓ Expectancy: {metrics.expectancy:.4f}R >= 0.05R")
    else:
        issues.append(f"✗ Expectancy: {metrics.expectancy:.4f}R < 0.05R (FAIL)")
    
    # 2. Drawdown check (using 10% as default limit)
    dd_limit = 0.10
    if metrics.max_drawdown_percent <= dd_limit:
        passes.append(f"✓ Max Drawdown: {metrics.max_drawdown_percent:.2%} <= {dd_limit:.0%}")
    else:
        issues.append(f"✗ Max Drawdown: {metrics.max_drawdown_percent:.2%} > {dd_limit:.0%} (FAIL)")
    
    # 3. Profit factor check
    if metrics.profit_factor >= 1.2:
        passes.append(f"✓ Profit Factor: {metrics.profit_factor:.2f} >= 1.2")
    else:
        issues.append(f"✗ Profit Factor: {metrics.profit_factor:.2f} < 1.2 (MARGINAL)")
    
    # 4. Trade count check
    if metrics.total_trades >= 30:
        passes.append(f"✓ Sample Size: {metrics.total_trades} >= 30 trades")
    else:
        issues.append(f"⚠ Sample Size: {metrics.total_trades} < 30 trades (LOW CONFIDENCE)")
    
    # Final verdict
    result_lines = passes + issues
    
    if not issues:
        result_lines.append("")
        result_lines.append(">>> BACKTEST PASSED - Proceed to PHASE 2 (Walk Forward)")
    elif any("FAIL" in i for i in issues):
        result_lines.append("")
        result_lines.append(">>> BACKTEST FAILED - Review strategy parameters")
    else:
        result_lines.append("")
        result_lines.append(">>> BACKTEST MARGINAL - Proceed with caution")
    
    return "\n".join(result_lines)


def print_report(report: BacktestReport) -> None:
    """Print report to console."""
    print(generate_summary_text(report))
