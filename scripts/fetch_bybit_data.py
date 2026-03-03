"""
Fetch Historical Data Script (Direct Bybit)

Downloads historical OHLCV data from Bybit production.
This bypasses config and directly connects to production for public data.
"""

import argparse
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import sys
import time
from pathlib import Path

import ccxt

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.models.candle import Candle, is_valid_candle
from src.repositories.candle_repo import CandleRepository
from src.utils.logger import setup_logging, get_logger
from src.utils.time_utils import parse_timeframe_minutes


logger = get_logger(__name__)


def fetch_bybit_data(
    symbol: str = "BTC/USDT:USDT",
    timeframe: str = "4h",
    days: int = 365,
    batch_size: int = 200,
):
    """
    Fetch historical data from Bybit production API.
    
    Public OHLCV data - no API key needed.
    """
    # Connect to Bybit production (not testnet)
    exchange = ccxt.bybit({
        'enableRateLimit': True,
        'options': {
            'defaultType': 'spot',  # For perpetual futures
        }
    })
    
    logger.info(f"Connected to Bybit production")
    
    # Calculate date range
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=days)
    
    logger.info(f"Fetching {symbol} {timeframe} from {start_date.date()} to {end_date.date()}")
    
    # Initialize repository
    repo = CandleRepository()
    
    # Fetch in batches
    minutes = parse_timeframe_minutes(timeframe)
    delta = timedelta(minutes=minutes * batch_size)
    
    current = start_date
    total_saved = 0
    total_fetched = 0
    
    while current < end_date:
        try:
            since_ms = int(current.timestamp() * 1000)
            
            ohlcv = exchange.fetch_ohlcv(
                symbol=symbol,
                timeframe=timeframe,
                since=since_ms,
                limit=batch_size,
            )
            
            total_fetched += len(ohlcv)
            
            # Convert to Candle objects
            candles = []
            for row in ohlcv:
                timestamp = datetime.fromtimestamp(row[0] / 1000, tz=timezone.utc)
                
                candle = Candle(
                    symbol=symbol,
                    timeframe=timeframe,
                    timestamp=timestamp,
                    open=Decimal(str(row[1])),
                    high=Decimal(str(row[2])),
                    low=Decimal(str(row[3])),
                    close=Decimal(str(row[4])),
                    volume=Decimal(str(row[5])),
                )
                
                is_valid, error = is_valid_candle(candle)
                if is_valid:
                    candles.append(candle)
            
            # Save to database
            saved = repo.save_many(candles)
            total_saved += saved
            
            # Progress
            progress = min(100, (current - start_date) / (end_date - start_date) * 100)
            logger.info(f"Progress: {progress:.1f}% | Fetched: {total_fetched} | Saved: {total_saved}")
            
        except Exception as e:
            logger.error(f"Error at {current}: {e}")
        
        current += delta
        time.sleep(0.3)  # Rate limiting
    
    logger.info(f"=" * 60)
    logger.info(f"COMPLETE: Fetched {total_fetched}, Saved {total_saved} candles")
    logger.info(f"=" * 60)
    
    return total_saved


def main():
    parser = argparse.ArgumentParser(
        description="Fetch historical OHLCV data from Bybit"
    )
    
    parser.add_argument(
        "--symbol",
        type=str,
        default="BTC/USDT:USDT",
        help="Trading pair symbol (default: BTC/USDT:USDT)",
    )
    
    parser.add_argument(
        "--timeframe",
        type=str,
        default="4h",
        help="Candle timeframe (default: 4h)",
    )
    
    parser.add_argument(
        "--days",
        type=int,
        default=365,
        help="Number of days to fetch (default: 365)",
    )
    
    args = parser.parse_args()
    
    # Setup logging
    setup_logging("INFO")
    
    logger.info("=" * 60)
    logger.info("ANTIGRAVITY - Bybit Historical Data Fetch")
    logger.info("=" * 60)
    
    fetch_bybit_data(
        symbol=args.symbol,
        timeframe=args.timeframe,
        days=args.days,
    )


if __name__ == "__main__":
    main()
