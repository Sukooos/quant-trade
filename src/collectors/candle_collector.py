"""
Candle Collector

Fetches OHLCV data from exchange via ccxt.
"""

from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import List, Optional
import time

import ccxt

from src.config import get_config
from src.models.candle import Candle, is_valid_candle
from src.repositories.candle_repo import CandleRepository
from src.utils.logger import get_logger
from src.utils.time_utils import parse_timeframe_minutes


logger = get_logger(__name__)


class CandleCollector:
    """
    OHLCV data collector using ccxt.
    
    Fetches data from exchange and validates before storage.
    """
    
    def __init__(self):
        self.config = get_config()
        self.repo = CandleRepository()
        self._exchange: Optional[ccxt.Exchange] = None
    
    @property
    def exchange(self) -> ccxt.Exchange:
        """Get or create exchange connection."""
        if self._exchange is None:
            exchange_id = self.config.exchange.name
            exchange_class = getattr(ccxt, exchange_id)
            
            self._exchange = exchange_class({
                'apiKey': self.config.exchange.api_key,
                'secret': self.config.exchange.secret,
                'sandbox': self.config.exchange.testnet,
                'enableRateLimit': True,
            })
            
            logger.info(f"Connected to {exchange_id} (testnet={self.config.exchange.testnet})")
        
        return self._exchange
    
    def fetch_candles(
        self,
        symbol: str,
        timeframe: str,
        since: Optional[datetime] = None,
        limit: int = 500,
    ) -> List[Candle]:
        """
        Fetch candles from exchange.
        
        Args:
            symbol: Trading pair symbol
            timeframe: Candle timeframe (e.g., "1h", "4h")
            since: Start time (optional)
            limit: Maximum candles to fetch
            
        Returns:
            List of validated candles
        """
        since_ms = int(since.timestamp() * 1000) if since else None
        
        try:
            ohlcv = self.exchange.fetch_ohlcv(
                symbol=symbol,
                timeframe=timeframe,
                since=since_ms,
                limit=limit,
            )
        except Exception as e:
            logger.error(f"Failed to fetch candles: {e}")
            raise
        
        candles = []
        for row in ohlcv:
            try:
                candle = self._ohlcv_to_candle(symbol, timeframe, row)
                
                # Validate
                is_valid, error = is_valid_candle(candle)
                if is_valid:
                    candles.append(candle)
                else:
                    logger.warning(f"Invalid candle at {candle.timestamp}: {error}")
                    
            except Exception as e:
                logger.warning(f"Failed to parse candle: {e}")
        
        return candles
    
    def fetch_and_save(
        self,
        symbol: str,
        timeframe: str,
        since: Optional[datetime] = None,
        limit: int = 500,
    ) -> int:
        """
        Fetch candles and save to database.
        
        Args:
            symbol: Trading pair symbol
            timeframe: Candle timeframe
            since: Start time (optional)
            limit: Maximum candles to fetch
            
        Returns:
            Number of candles saved
        """
        candles = self.fetch_candles(symbol, timeframe, since, limit)
        
        if not candles:
            return 0
        
        saved = self.repo.save_many(candles)
        logger.info(f"Saved {saved}/{len(candles)} candles for {symbol} {timeframe}")
        
        return saved
    
    def fetch_historical(
        self,
        symbol: str,
        timeframe: str,
        start_date: datetime,
        end_date: Optional[datetime] = None,
        batch_size: int = 500,
        delay_seconds: float = 0.5,
    ) -> int:
        """
        Fetch historical data in batches.
        
        Args:
            symbol: Trading pair symbol
            timeframe: Candle timeframe
            start_date: Start date for historical data
            end_date: End date (defaults to now)
            batch_size: Candles per request
            delay_seconds: Delay between requests (rate limiting)
            
        Returns:
            Total candles saved
        """
        if end_date is None:
            end_date = datetime.now(timezone.utc)
        
        minutes = parse_timeframe_minutes(timeframe)
        delta = timedelta(minutes=minutes * batch_size)
        
        total_saved = 0
        current = start_date
        
        logger.info(f"Fetching historical data: {symbol} {timeframe} from {start_date} to {end_date}")
        
        while current < end_date:
            try:
                saved = self.fetch_and_save(
                    symbol=symbol,
                    timeframe=timeframe,
                    since=current,
                    limit=batch_size,
                )
                total_saved += saved
                
                # Progress logging
                progress = (current - start_date) / (end_date - start_date) * 100
                logger.info(f"Progress: {progress:.1f}% ({total_saved} candles)")
                
            except Exception as e:
                logger.error(f"Fetch failed at {current}: {e}")
                # Continue with next batch
            
            current += delta
            time.sleep(delay_seconds)
        
        logger.info(f"Historical fetch complete: {total_saved} candles saved")
        return total_saved
    
    def _ohlcv_to_candle(
        self,
        symbol: str,
        timeframe: str,
        ohlcv: list,
    ) -> Candle:
        """
        Convert ccxt OHLCV row to Candle object.
        
        Args:
            symbol: Trading pair symbol
            timeframe: Candle timeframe
            ohlcv: [timestamp_ms, open, high, low, close, volume]
            
        Returns:
            Candle object
        """
        timestamp = datetime.fromtimestamp(ohlcv[0] / 1000, tz=timezone.utc)
        
        return Candle(
            symbol=symbol,
            timeframe=timeframe,
            timestamp=timestamp,
            open=Decimal(str(ohlcv[1])),
            high=Decimal(str(ohlcv[2])),
            low=Decimal(str(ohlcv[3])),
            close=Decimal(str(ohlcv[4])),
            volume=Decimal(str(ohlcv[5])),
        )
