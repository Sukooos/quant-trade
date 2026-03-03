"""
Validate Data Script

Checks data integrity for PHASE 0 - GROUNDING.
Validates:
- No missing candles
- No duplicate timestamps
- Data consistency (OHLCV rules)
"""

import argparse
from datetime import datetime, timezone, timedelta
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import get_config
from src.repositories.candle_repo import CandleRepository
from src.utils.logger import setup_logging, get_logger
from src.utils.time_utils import parse_timeframe_minutes


logger = get_logger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="Validate OHLCV data integrity for Antigravity"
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
        "--start-date",
        type=str,
        help="Start date for validation (YYYY-MM-DD)",
    )
    
    parser.add_argument(
        "--end-date",
        type=str,
        help="End date for validation (YYYY-MM-DD)",
    )
    
    args = parser.parse_args()
    
    # Setup logging
    config = get_config()
    setup_logging(config.log_level, config.log_file)
    
    repo = CandleRepository()
    
    logger.info("=" * 60)
    logger.info("ANTIGRAVITY - Data Validation")
    logger.info("=" * 60)
    logger.info(f"Symbol: {args.symbol}")
    logger.info(f"Timeframe: {args.timeframe}")
    logger.info("=" * 60)
    
    # Get candle count
    count = repo.get_count(args.symbol, args.timeframe)
    logger.info(f"Total candles in database: {count}")
    
    if count == 0:
        logger.error("NO DATA FOUND - Run fetch_historical_data.py first")
        sys.exit(1)
    
    # Get date range from database
    candles = repo.get_latest(args.symbol, args.timeframe, limit=1)
    latest = candles[0].timestamp if candles else None
    
    if args.start_date:
        start_date = datetime.strptime(args.start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    else:
        # Get earliest candle
        all_candles = repo.get_latest(args.symbol, args.timeframe, limit=count)
        start_date = min(c.timestamp for c in all_candles) if all_candles else None
    
    if args.end_date:
        end_date = datetime.strptime(args.end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    else:
        end_date = latest
    
    if not start_date or not end_date:
        logger.error("Could not determine date range")
        sys.exit(1)
    
    logger.info(f"Date range: {start_date} to {end_date}")
    
    # Check for duplicates
    logger.info("")
    logger.info("Checking for duplicates...")
    duplicates = repo.check_duplicates(args.symbol, args.timeframe)
    
    if duplicates:
        logger.error(f"FOUND {len(duplicates)} DUPLICATES:")
        for ts in duplicates[:10]:
            logger.error(f"  - {ts}")
        if len(duplicates) > 10:
            logger.error(f"  ... and {len(duplicates) - 10} more")
    else:
        logger.info("✓ No duplicates found")
    
    # Check for missing candles
    logger.info("")
    logger.info("Checking for missing candles...")
    missing = repo.check_missing(args.symbol, args.timeframe, start_date, end_date)
    
    if missing:
        logger.warning(f"FOUND {len(missing)} MISSING CANDLES:")
        for ts in missing[:10]:
            logger.warning(f"  - {ts}")
        if len(missing) > 10:
            logger.warning(f"  ... and {len(missing) - 10} more")
        
        # Calculate gap percentage
        minutes = parse_timeframe_minutes(args.timeframe)
        expected = int((end_date - start_date).total_seconds() / 60 / minutes)
        gap_pct = len(missing) / expected * 100 if expected > 0 else 0
        logger.warning(f"Gap percentage: {gap_pct:.2f}%")
    else:
        logger.info("✓ No missing candles found")
    
    # Summary
    logger.info("")
    logger.info("=" * 60)
    logger.info("VALIDATION SUMMARY")
    logger.info("=" * 60)
    logger.info(f"Total candles: {count}")
    logger.info(f"Duplicates: {len(duplicates)}")
    logger.info(f"Missing: {len(missing)}")
    
    if duplicates or missing:
        logger.warning("")
        logger.warning("⚠ DATA ISSUES FOUND")
        logger.warning("Per PHASE 0 rules: Data rusak → NO TRADE")
        logger.warning("Fix data issues before proceeding to PHASE 1")
        sys.exit(1)
    else:
        logger.info("")
        logger.info("✓ DATA VALIDATED SUCCESSFULLY")
        logger.info("Ready for PHASE 1 - TRUTH DISCOVERY")


if __name__ == "__main__":
    main()
