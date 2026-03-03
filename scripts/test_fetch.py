"""
Simple Bybit Data Fetch Test

Minimal script to test fetching and saving data.
"""

import sys
from pathlib import Path
from datetime import datetime, timezone, timedelta
from decimal import Decimal

import ccxt
import psycopg2

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))


def main():
    print("=" * 60)
    print("Testing Bybit Data Fetch")
    print("=" * 60)
    
    # 1. Test Bybit connection
    print("\n[1] Connecting to Bybit...")
    
    # Bypass SSL for environments with certificate issues
    import ssl
    import certifi
    
    exchange = ccxt.bybit({
        'enableRateLimit': True,
        'options': {
            'defaultType': 'spot',  # For spot trading
        }
    })
    
    # Load markets
    exchange.load_markets()
    print(f"    Markets loaded: {len(exchange.markets)} pairs")
    
    # 2. Fetch some candles
    print("\n[2] Fetching BTCUSDT candles...")
    symbol = "BTC/USDT:USDT"  # Bybit perpetual
    
    ohlcv = exchange.fetch_ohlcv(
        symbol=symbol,
        timeframe="4h",
        limit=100,
    )
    
    print(f"    Fetched {len(ohlcv)} candles")
    
    if ohlcv:
        latest = ohlcv[-1]
        ts = datetime.fromtimestamp(latest[0] / 1000, tz=timezone.utc)
        print(f"    Latest: {ts} | O:{latest[1]} H:{latest[2]} L:{latest[3]} C:{latest[4]}")
    
    # 3. Test database connection
    print("\n[3] Connecting to TimescaleDB...")
    try:
        conn = psycopg2.connect(
            host="localhost",
            port=5433,
            database="antigravity",
            user="postgres",
            password="postgres",
        )
        print("    Connected!")
        
        # Test insert
        cur = conn.cursor()
        
        # Insert one candle
        if ohlcv:
            row = ohlcv[-1]
            ts = datetime.fromtimestamp(row[0] / 1000, tz=timezone.utc)
            
            cur.execute("""
                INSERT INTO candles (symbol, timeframe, timestamp, open, high, low, close, volume)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (symbol, timeframe, timestamp) DO NOTHING
            """, (symbol, "4h", ts, row[1], row[2], row[3], row[4], row[5]))
            
            conn.commit()
            print(f"    Inserted test candle: {ts}")
        
        # Count candles
        cur.execute("SELECT COUNT(*) FROM candles")
        count = cur.fetchone()[0]
        print(f"    Total candles in DB: {count}")
        
        cur.close()
        conn.close()
        
    except Exception as e:
        print(f"    ERROR: {e}")
        return
    
    # 4. Batch insert
    print("\n[4] Batch inserting all fetched candles...")
    conn = psycopg2.connect(
        host="localhost",
        port=5433,
        database="antigravity",
        user="postgres",
        password="postgres",
    )
    cur = conn.cursor()
    
    inserted = 0
    for row in ohlcv:
        ts = datetime.fromtimestamp(row[0] / 1000, tz=timezone.utc)
        try:
            cur.execute("""
                INSERT INTO candles (symbol, timeframe, timestamp, open, high, low, close, volume)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (symbol, timeframe, timestamp) DO NOTHING
            """, (symbol, "4h", ts, row[1], row[2], row[3], row[4], row[5]))
            inserted += 1
        except Exception as e:
            print(f"    Error inserting {ts}: {e}")
    
    conn.commit()
    
    # Final count
    cur.execute("SELECT COUNT(*) FROM candles")
    count = cur.fetchone()[0]
    print(f"    Inserted: {inserted} | Total in DB: {count}")
    
    cur.close()
    conn.close()
    
    print("\n" + "=" * 60)
    print("TEST COMPLETE")
    print("=" * 60)


if __name__ == "__main__":
    main()
