"""
Run Backtest Script

Execute backtest on historical data.
"""

import argparse
from datetime import datetime, timezone, timedelta
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.backtest.backtest_engine import BacktestEngine, BacktestConfig
from src.backtest.report import generate_report, print_report
from src.utils.logger import setup_logging, get_logger


logger = get_logger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="Run backtest on historical data"
    )
    
    parser.add_argument(
        "--symbol",
        type=str,
        default="BTC/USDT:USDT",
        help="Trading pair symbol",
    )
    
    parser.add_argument(
        "--days",
        type=int,
        default=365,
        help="Number of days to backtest",
    )
    
    parser.add_argument(
        "--start-date",
        type=str,
        help="Start date (YYYY-MM-DD), overrides --days",
    )
    
    parser.add_argument(
        "--end-date",
        type=str,
        help="End date (YYYY-MM-DD), defaults to now",
    )
    
    parser.add_argument(
        "--equity",
        type=float,
        default=10000,
        help="Starting equity (default: 10000)",
    )
    
    parser.add_argument(
        "--risk",
        type=float,
        default=0.005,
        help="Risk per trade as decimal (default: 0.005 = 0.5%%)",
    )
    
    parser.add_argument(
        "--output",
        type=str,
        default="reports",
        help="Output directory for report files",
    )
    
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logging",
    )
    
    args = parser.parse_args()
    
    # Setup logging
    log_level = "DEBUG" if args.verbose else "INFO"
    setup_logging(log_level)
    
    # Determine date range
    if args.end_date:
        end_date = datetime.strptime(args.end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    else:
        end_date = datetime.now(timezone.utc)
    
    if args.start_date:
        start_date = datetime.strptime(args.start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    else:
        start_date = end_date - timedelta(days=args.days)
    
    print("=" * 60)
    print("ANTIGRAVITY BACKTEST")
    print("=" * 60)
    print(f"Symbol:     {args.symbol}")
    print(f"Period:     {start_date.date()} to {end_date.date()}")
    print(f"Equity:     {args.equity}")
    print(f"Risk/Trade: {args.risk:.2%}")
    print("=" * 60)
    
    # Create config
    from decimal import Decimal
    config = BacktestConfig(
        symbol=args.symbol,
        starting_equity=Decimal(str(args.equity)),
        risk_per_trade=Decimal(str(args.risk)),
    )
    
    # Run backtest
    engine = BacktestEngine(config)
    metrics = engine.run(start_date, end_date)
    
    # Generate report
    report = generate_report(
        metrics=metrics,
        trades=engine.get_trades(),
        equity_curve=engine.get_equity_curve(),
        config={
            "symbol": args.symbol,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "starting_equity": str(args.equity),
            "risk_per_trade": str(args.risk),
        },
        output_dir=args.output,
    )
    
    # Print report
    print()
    print_report(report)


if __name__ == "__main__":
    main()
