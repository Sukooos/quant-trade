"""
Fetch Historical Data Script

Downloads historical OHLCV data for backtesting.
This is PHASE 0 - GROUNDING: Ensuring data is stable, complete, and neutral.
"""

import argparse
from datetime import datetime, timezone, timedelta
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import get_config, load_config
from src.collectors.candle_collector import CandleCollector
from src.utils.logger import setup_logging, get_logger


logger = get_logger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="Fetch historical OHLCV data for Antigravity"
    )
    
    parser.add_argument(
        "--symbol",
        type=str,
        default="BTCUSDT",
        help="Trading pair symbol (default: BTCUSDT)",
    )
    
    parser.add_argument(
        "--timeframe",
        type=str,
        default="1h",
        help="Candle timeframe (default: 1h)",
    )
    
    parser.add_argument(
        "--days",
        type=int,
        default=365,
        help="Number of days to fetch (default: 365)",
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
        "--batch-size",
        type=int,
        default=500,
        help="Candles per request (default: 500)",
    )
    
    parser.add_argument(
        "--delay",
        type=float,
        default=0.5,
        help="Delay between requests in seconds (default: 0.5)",
    )
    
    args = parser.parse_args()
    
    # Setup logging
    config = get_config()
    setup_logging(config.log_level, config.log_file)
    
    # Determine date range
    if args.start_date:
        start_date = datetime.strptime(args.start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    else:
        start_date = datetime.now(timezone.utc) - timedelta(days=args.days)
    
    if args.end_date:
        end_date = datetime.strptime(args.end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    else:
        end_date = datetime.now(timezone.utc)
    
    logger.info("=" * 60)
    logger.info("ANTIGRAVITY - Historical Data Fetch")
    logger.info("=" * 60)
    logger.info(f"Symbol: {args.symbol}")
    logger.info(f"Timeframe: {args.timeframe}")
    logger.info(f"Date range: {start_date.date()} to {end_date.date()}")
    logger.info("=" * 60)
    
    # Fetch data
    collector = CandleCollector()
    
    try:
        total = collector.fetch_historical(
            symbol=args.symbol,
            timeframe=args.timeframe,
            start_date=start_date,
            end_date=end_date,
            batch_size=args.batch_size,
            delay_seconds=args.delay,
        )
        
        logger.info("=" * 60)
        logger.info(f"COMPLETE: {total} candles saved")
        logger.info("=" * 60)
        
    except Exception as e:
        logger.error(f"Failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
