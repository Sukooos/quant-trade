"""
Backtest Metrics

Calculate trading performance metrics.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List, Optional
import math


@dataclass
class BacktestMetrics:
    """
    Comprehensive backtest performance metrics.
    """
    # Trade counts
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    
    # Win rate
    win_rate: float = 0.0
    
    # PnL
    total_pnl: Decimal = Decimal("0")
    total_pnl_percent: float = 0.0
    
    # Profit/Loss averages
    avg_win: Decimal = Decimal("0")
    avg_loss: Decimal = Decimal("0")
    avg_win_r: float = 0.0
    avg_loss_r: float = 0.0
    
    # Risk metrics
    expectancy: float = 0.0  # Expected R per trade
    expectancy_pct: float = 0.0  # Expected % per trade
    profit_factor: float = 0.0  # Gross profit / Gross loss
    
    # Drawdown
    max_drawdown: Decimal = Decimal("0")
    max_drawdown_percent: float = 0.0
    
    # Streaks
    max_win_streak: int = 0
    max_loss_streak: int = 0
    current_streak: int = 0
    
    # Duration
    avg_trade_duration_hours: float = 0.0
    
    # Equity
    starting_equity: Decimal = Decimal("0")
    ending_equity: Decimal = Decimal("0")
    peak_equity: Decimal = Decimal("0")
    
    # Time
    backtest_start: Optional[str] = None
    backtest_end: Optional[str] = None
    
    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "win_rate": f"{self.win_rate:.2%}",
            "total_pnl": str(self.total_pnl),
            "total_pnl_percent": f"{self.total_pnl_percent:.2%}",
            "avg_win": str(self.avg_win),
            "avg_loss": str(self.avg_loss),
            "avg_win_r": f"{self.avg_win_r:.2f}R",
            "avg_loss_r": f"{self.avg_loss_r:.2f}R",
            "expectancy": f"{self.expectancy:.4f}R",
            "expectancy_pct": f"{self.expectancy_pct:.2%}",
            "profit_factor": f"{self.profit_factor:.2f}",
            "max_drawdown": str(self.max_drawdown),
            "max_drawdown_percent": f"{self.max_drawdown_percent:.2%}",
            "max_win_streak": self.max_win_streak,
            "max_loss_streak": self.max_loss_streak,
            "starting_equity": str(self.starting_equity),
            "ending_equity": str(self.ending_equity),
            "backtest_start": self.backtest_start,
            "backtest_end": self.backtest_end,
        }


@dataclass
class TradeResult:
    """Result of a single trade."""
    entry_price: Decimal
    exit_price: Decimal
    side: str  # "BUY" or "SELL"
    quantity: Decimal
    pnl: Decimal
    pnl_percent: float
    pnl_r: float  # PnL in R units
    entry_time: str
    exit_time: str
    exit_reason: str  # "SL", "TP", "SIGNAL"
    duration_hours: float = 0.0


def calculate_metrics(
    trades: List[TradeResult],
    starting_equity: Decimal,
) -> BacktestMetrics:
    """
    Calculate comprehensive metrics from trade results.
    
    Args:
        trades: List of completed trades
        starting_equity: Initial account equity
        
    Returns:
        BacktestMetrics with all calculated values
    """
    metrics = BacktestMetrics()
    metrics.starting_equity = starting_equity
    
    if not trades:
        metrics.ending_equity = starting_equity
        return metrics
    
    # Basic counts
    metrics.total_trades = len(trades)
    metrics.winning_trades = sum(1 for t in trades if t.pnl > 0)
    metrics.losing_trades = sum(1 for t in trades if t.pnl < 0)
    
    # Win rate
    if metrics.total_trades > 0:
        metrics.win_rate = metrics.winning_trades / metrics.total_trades
    
    # PnL totals
    metrics.total_pnl = sum(t.pnl for t in trades)
    metrics.total_pnl_percent = float(metrics.total_pnl / starting_equity) if starting_equity > 0 else 0
    
    # Average win/loss
    winning = [t for t in trades if t.pnl > 0]
    losing = [t for t in trades if t.pnl < 0]
    
    if winning:
        metrics.avg_win = sum(t.pnl for t in winning) / len(winning)
        metrics.avg_win_r = sum(t.pnl_r for t in winning) / len(winning)
    
    if losing:
        metrics.avg_loss = sum(t.pnl for t in losing) / len(losing)
        metrics.avg_loss_r = sum(t.pnl_r for t in losing) / len(losing)
    
    # Expectancy (in R)
    # E = (Win% × AvgWin) - (Loss% × |AvgLoss|)
    if metrics.total_trades > 0:
        win_pct = metrics.win_rate
        loss_pct = 1 - win_pct
        metrics.expectancy = (win_pct * metrics.avg_win_r) + (loss_pct * metrics.avg_loss_r)
        
        # Expectancy in %
        avg_win_pct = sum(t.pnl_percent for t in winning) / len(winning) if winning else 0
        avg_loss_pct = sum(t.pnl_percent for t in losing) / len(losing) if losing else 0
        metrics.expectancy_pct = (win_pct * avg_win_pct) + (loss_pct * avg_loss_pct)
    
    # Profit Factor
    gross_profit = sum(t.pnl for t in winning) if winning else Decimal("0")
    gross_loss = abs(sum(t.pnl for t in losing)) if losing else Decimal("1")
    
    if gross_loss > 0:
        metrics.profit_factor = float(gross_profit / gross_loss)
    else:
        metrics.profit_factor = float('inf') if gross_profit > 0 else 0.0
    
    # Drawdown calculation
    equity = starting_equity
    peak = starting_equity
    max_dd = Decimal("0")
    max_dd_pct = 0.0
    
    for trade in trades:
        equity += trade.pnl
        
        if equity > peak:
            peak = equity
        
        dd = peak - equity
        dd_pct = float(dd / peak) if peak > 0 else 0
        
        if dd > max_dd:
            max_dd = dd
            max_dd_pct = dd_pct
    
    metrics.max_drawdown = max_dd
    metrics.max_drawdown_percent = max_dd_pct
    metrics.ending_equity = equity
    metrics.peak_equity = peak
    
    # Streaks
    current_streak = 0
    max_win_streak = 0
    max_loss_streak = 0
    
    for trade in trades:
        if trade.pnl > 0:
            if current_streak > 0:
                current_streak += 1
            else:
                current_streak = 1
            max_win_streak = max(max_win_streak, current_streak)
        elif trade.pnl < 0:
            if current_streak < 0:
                current_streak -= 1
            else:
                current_streak = -1
            max_loss_streak = max(max_loss_streak, abs(current_streak))
    
    metrics.max_win_streak = max_win_streak
    metrics.max_loss_streak = max_loss_streak
    metrics.current_streak = current_streak
    
    # Duration
    durations = [t.duration_hours for t in trades if t.duration_hours > 0]
    if durations:
        metrics.avg_trade_duration_hours = sum(durations) / len(durations)
    
    # Time range
    if trades:
        metrics.backtest_start = trades[0].entry_time
        metrics.backtest_end = trades[-1].exit_time
    
    return metrics


def format_metrics_table(metrics: BacktestMetrics) -> str:
    """
    Format metrics as ASCII table for console output.
    """
    lines = [
        "=" * 50,
        "BACKTEST RESULTS",
        "=" * 50,
        "",
        f"Period: {metrics.backtest_start} to {metrics.backtest_end}",
        "",
        "--- TRADES ---",
        f"Total Trades:     {metrics.total_trades}",
        f"Winning:          {metrics.winning_trades}",
        f"Losing:           {metrics.losing_trades}",
        f"Win Rate:         {metrics.win_rate:.1%}",
        "",
        "--- PnL ---",
        f"Total PnL:        {metrics.total_pnl}",
        f"Total PnL %:      {metrics.total_pnl_percent:.2%}",
        f"Avg Win:          {metrics.avg_win} ({metrics.avg_win_r:.2f}R)",
        f"Avg Loss:         {metrics.avg_loss} ({metrics.avg_loss_r:.2f}R)",
        "",
        "--- KEY METRICS ---",
        f"Expectancy:       {metrics.expectancy:.4f}R",
        f"Profit Factor:    {metrics.profit_factor:.2f}",
        f"Max Drawdown:     {metrics.max_drawdown} ({metrics.max_drawdown_percent:.2%})",
        "",
        "--- STREAKS ---",
        f"Max Win Streak:   {metrics.max_win_streak}",
        f"Max Loss Streak:  {metrics.max_loss_streak}",
        "",
        "--- EQUITY ---",
        f"Starting:         {metrics.starting_equity}",
        f"Ending:           {metrics.ending_equity}",
        f"Peak:             {metrics.peak_equity}",
        "",
        "=" * 50,
    ]
    
    return "\n".join(lines)
