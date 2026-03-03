"""
Portfolio Backtester

Runs multiple strategy modules together and calculates:
1. Correlation between modules
2. Combined equity curve
3. Portfolio-level metrics
4. Stress tests
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import List, Dict, Tuple, Optional
import json
from pathlib import Path

from src.backtest.htf_strategy import HTFOnlyBacktest, HTFStrategyConfig
from src.backtest.trend_backtest import TrendFollowBacktest, TrendBacktestConfig
from src.strategies.trend_follow_strategy import TrendFollowConfig
from src.backtest.metrics import TradeResult, BacktestMetrics, calculate_metrics
from src.utils.logger import get_logger


logger = get_logger(__name__)


@dataclass
class PortfolioConfig:
    """Portfolio configuration."""
    symbol: str = "BTC/USDT:USDT"
    timeframe: str = "4h"
    starting_equity: Decimal = Decimal("10000")
    
    # Capital allocation (must sum to 1.0)
    module1_allocation: float = 0.3  # Mean reversion (lower freq, higher edge)
    module2_allocation: float = 0.7  # Trend following (higher freq)
    
    # Enable/disable modules
    module1_enabled: bool = True
    module2_enabled: bool = True


@dataclass
class PortfolioMetrics:
    """Portfolio-level metrics."""
    total_trades: int
    module1_trades: int
    module2_trades: int
    
    total_pnl: Decimal
    total_pnl_percent: float
    
    portfolio_expectancy: float
    portfolio_pf: float
    portfolio_max_dd: Decimal
    portfolio_max_dd_percent: float
    
    correlation: float  # Correlation between module returns
    
    # Per-module wins on same day
    concurrent_losses: int
    max_concurrent_loss_streak: int


def calculate_correlation(
    returns1: List[float],
    returns2: List[float],
) -> float:
    """Calculate correlation between two return series."""
    if len(returns1) != len(returns2) or len(returns1) < 2:
        return 0.0
    
    n = len(returns1)
    mean1 = sum(returns1) / n
    mean2 = sum(returns2) / n
    
    # Covariance
    cov = sum((r1 - mean1) * (r2 - mean2) for r1, r2 in zip(returns1, returns2)) / n
    
    # Standard deviations
    std1 = (sum((r - mean1) ** 2 for r in returns1) / n) ** 0.5
    std2 = (sum((r - mean2) ** 2 for r in returns2) / n) ** 0.5
    
    if std1 == 0 or std2 == 0:
        return 0.0
    
    return cov / (std1 * std2)


def merge_equity_curves(
    curve1: List[Tuple[datetime, Decimal]],
    curve2: List[Tuple[datetime, Decimal]],
    alloc1: float,
    alloc2: float,
    starting_equity: Decimal,
) -> List[Tuple[datetime, Decimal]]:
    """Merge two equity curves with allocation weights."""
    # Build dict of changes by timestamp
    changes1 = {}
    prev_eq = starting_equity * Decimal(str(alloc1))
    for ts, eq in curve1:
        change = eq - prev_eq if not changes1 else eq - prev_eq
        changes1[ts] = float(eq / (starting_equity * Decimal(str(alloc1))) - 1) if alloc1 > 0 else 0
        prev_eq = eq
    
    changes2 = {}
    prev_eq = starting_equity * Decimal(str(alloc2))
    for ts, eq in curve2:
        changes2[ts] = float(eq / (starting_equity * Decimal(str(alloc2))) - 1) if alloc2 > 0 else 0
        prev_eq = eq
    
    # Combine all timestamps
    all_times = sorted(set(list(changes1.keys()) + list(changes2.keys())))
    
    combined = []
    equity = starting_equity
    
    for ts in all_times:
        ret1 = changes1.get(ts, 0)
        ret2 = changes2.get(ts, 0)
        
        # Weighted return
        weighted_ret = ret1 * alloc1 + ret2 * alloc2
        equity = starting_equity * Decimal(str(1 + weighted_ret))
        combined.append((ts, equity))
    
    return combined


class PortfolioBacktest:
    """
    Portfolio backtester running multiple modules.
    """
    
    def __init__(self, config: PortfolioConfig = None):
        self.config = config or PortfolioConfig()
        
        # Module 1: Mean Reversion
        self.module1_config = HTFStrategyConfig(
            symbol=self.config.symbol,
            timeframe=self.config.timeframe,
            starting_equity=self.config.starting_equity * Decimal(str(self.config.module1_allocation)),
            z_entry_long=-1.8,
            z_entry_short=1.8,
            ema_distance_threshold=0.3,
            cooldown_candles=4,
        )
        
        # Module 2: Trend Following
        trend_config = TrendFollowConfig(
            ema_fast=20,
            ema_slow=50,
            pullback_ema=8,
            sl_multiplier=1.3,
            tp_multiplier=2.5,
        )
        
        self.module2_config = TrendBacktestConfig(
            symbol=self.config.symbol,
            timeframe=self.config.timeframe,
            starting_equity=self.config.starting_equity * Decimal(str(self.config.module2_allocation)),
            strategy=trend_config,
        )
        
        self._module1_trades: List[TradeResult] = []
        self._module2_trades: List[TradeResult] = []
        self._module1_equity: List[Tuple[datetime, Decimal]] = []
        self._module2_equity: List[Tuple[datetime, Decimal]] = []
        self._combined_equity: List[Tuple[datetime, Decimal]] = []
    
    def run(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> PortfolioMetrics:
        """Run portfolio backtest."""
        logger.info("=" * 60)
        logger.info("PORTFOLIO BACKTEST")
        logger.info("=" * 60)
        logger.info(f"Period: {start_date.date()} to {end_date.date()}")
        logger.info(f"Allocation: M1={self.config.module1_allocation:.0%}, M2={self.config.module2_allocation:.0%}")
        
        # Run Module 1
        if self.config.module1_enabled:
            logger.info("\n--- Running Module 1 (Mean Reversion) ---")
            m1_engine = HTFOnlyBacktest(self.module1_config)
            m1_metrics = m1_engine.run(start_date, end_date)
            self._module1_trades = m1_engine.get_trades()
            self._module1_equity = m1_engine.get_equity_curve()
            logger.info(f"Module 1: {len(self._module1_trades)} trades, Exp={m1_metrics.expectancy:.3f}R")
        
        # Run Module 2
        if self.config.module2_enabled:
            logger.info("\n--- Running Module 2 (Trend Following) ---")
            m2_engine = TrendFollowBacktest(self.module2_config)
            m2_metrics = m2_engine.run(start_date, end_date)
            self._module2_trades = m2_engine.get_trades()
            self._module2_equity = m2_engine.get_equity_curve()
            logger.info(f"Module 2: {len(self._module2_trades)} trades, Exp={m2_metrics.expectancy:.3f}R")
        
        # Calculate portfolio metrics
        metrics = self._calculate_portfolio_metrics()
        
        return metrics
    
    def _calculate_portfolio_metrics(self) -> PortfolioMetrics:
        """Calculate portfolio-level metrics."""
        all_trades = self._module1_trades + self._module2_trades
        
        # Total PnL
        total_pnl = sum(t.pnl for t in all_trades)
        total_pnl_pct = float(total_pnl / self.config.starting_equity) * 100
        
        # Portfolio expectancy
        if all_trades:
            avg_r = sum(t.pnl_r for t in all_trades) / len(all_trades)
        else:
            avg_r = 0
        
        # Portfolio PF
        wins = [t for t in all_trades if t.pnl > 0]
        losses = [t for t in all_trades if t.pnl < 0]
        
        total_wins = sum(t.pnl for t in wins) if wins else Decimal("0")
        total_losses = abs(sum(t.pnl for t in losses)) if losses else Decimal("1")
        
        pf = float(total_wins / total_losses) if total_losses > 0 else 0
        
        # Combined equity curve
        self._combined_equity = merge_equity_curves(
            self._module1_equity,
            self._module2_equity,
            self.config.module1_allocation,
            self.config.module2_allocation,
            self.config.starting_equity,
        )
        
        # Max drawdown
        peak = self.config.starting_equity
        max_dd = Decimal("0")
        
        for ts, eq in self._combined_equity:
            if eq > peak:
                peak = eq
            dd = peak - eq
            if dd > max_dd:
                max_dd = dd
        
        max_dd_pct = float(max_dd / self.config.starting_equity) if self.config.starting_equity > 0 else 0
        
        # Correlation
        # Get daily returns for each module
        m1_daily = self._get_daily_returns(self._module1_trades)
        m2_daily = self._get_daily_returns(self._module2_trades)
        
        # Align dates
        common_dates = sorted(set(m1_daily.keys()) & set(m2_daily.keys()))
        
        if len(common_dates) >= 2:
            r1 = [m1_daily[d] for d in common_dates]
            r2 = [m2_daily[d] for d in common_dates]
            corr = calculate_correlation(r1, r2)
        else:
            corr = 0.0
        
        # Concurrent losses
        concurrent, max_streak = self._count_concurrent_losses()
        
        return PortfolioMetrics(
            total_trades=len(all_trades),
            module1_trades=len(self._module1_trades),
            module2_trades=len(self._module2_trades),
            total_pnl=total_pnl,
            total_pnl_percent=total_pnl_pct,
            portfolio_expectancy=avg_r,
            portfolio_pf=pf,
            portfolio_max_dd=max_dd,
            portfolio_max_dd_percent=max_dd_pct,
            correlation=corr,
            concurrent_losses=concurrent,
            max_concurrent_loss_streak=max_streak,
        )
    
    def _get_daily_returns(self, trades: List[TradeResult]) -> Dict[str, float]:
        """Get daily returns from trades."""
        daily = {}
        for t in trades:
            date = t.exit_time[:10]  # YYYY-MM-DD
            if date not in daily:
                daily[date] = 0
            daily[date] += t.pnl_r
        return daily
    
    def _count_concurrent_losses(self) -> Tuple[int, int]:
        """Count days where both modules lost."""
        m1_daily = self._get_daily_returns(self._module1_trades)
        m2_daily = self._get_daily_returns(self._module2_trades)
        
        concurrent = 0
        streak = 0
        max_streak = 0
        
        all_dates = sorted(set(list(m1_daily.keys()) + list(m2_daily.keys())))
        
        for d in all_dates:
            r1 = m1_daily.get(d, 0)
            r2 = m2_daily.get(d, 0)
            
            if r1 < 0 and r2 < 0:
                concurrent += 1
                streak += 1
                max_streak = max(max_streak, streak)
            else:
                streak = 0
        
        return concurrent, max_streak
    
    def get_combined_equity(self) -> List[Tuple[datetime, Decimal]]:
        return self._combined_equity.copy()
    
    def get_all_trades(self) -> List[TradeResult]:
        return self._module1_trades + self._module2_trades
    
    def export_report(self, output_dir: str = "reports") -> str:
        """Export portfolio report."""
        path = Path(output_dir)
        path.mkdir(exist_ok=True)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Save combined equity
        equity_data = [
            {"timestamp": ts.isoformat(), "equity": float(eq)}
            for ts, eq in self._combined_equity
        ]
        
        with open(path / f"portfolio_{timestamp}_equity.json", "w") as f:
            json.dump(equity_data, f, indent=2)
        
        return str(path / f"portfolio_{timestamp}")
