"""
Run Simple Backtest Script

Execute simplified single-timeframe backtest on 4H data.
"""

import argparse
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.backtest.simple_backtest import SimpleBacktestEngine, SimpleBacktestConfig
from src.backtest.report import generate_report, print_report
from src.utils.logger import setup_logging, get_logger


logger = get_logger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="Run simplified backtest on 4H data"
    )
    
    parser.add_argument("--symbol", type=str, default="BTC/USDT:USDT")
    parser.add_argument("--timeframe", type=str, default="4h")
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--equity", type=float, default=10000)
    parser.add_argument("--risk", type=float, default=0.005)
    parser.add_argument("--output", type=str, default="reports")
    parser.add_argument("--verbose", action="store_true")
    
    args = parser.parse_args()
    
    # Setup
    setup_logging("DEBUG" if args.verbose else "INFO")
    
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=args.days)
    
    print("=" * 60)
    print("ANTIGRAVITY SIMPLE BACKTEST")
    print("=" * 60)
    print(f"Symbol:     {args.symbol}")
    print(f"Timeframe:  {args.timeframe}")
    print(f"Period:     {start_date.date()} to {end_date.date()}")
    print(f"Equity:     ${args.equity:,.0f}")
    print(f"Risk/Trade: {args.risk:.2%}")
    print("=" * 60)
    print()
    
    # Config
    config = SimpleBacktestConfig(
        symbol=args.symbol,
        timeframe=args.timeframe,
        starting_equity=Decimal(str(args.equity)),
        risk_per_trade=Decimal(str(args.risk)),
    )
    
    # Run
    engine = SimpleBacktestEngine(config)
    metrics = engine.run(start_date, end_date)
    
    # Report
    report = generate_report(
        metrics=metrics,
        trades=engine.get_trades(),
        equity_curve=engine.get_equity_curve(),
        config={
            "symbol": args.symbol,
            "timeframe": args.timeframe,
            "days": args.days,
            "equity": args.equity,
            "risk": args.risk,
        },
        output_dir=args.output,
    )
    
    print_report(report)


if __name__ == "__main__":
    main()
