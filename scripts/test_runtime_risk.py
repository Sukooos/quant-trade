"""
Test Runtime Risk Manager

Demonstrates the runtime risk enforcement features.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.engines.runtime_risk import RuntimeRiskManager, RiskLimits
from src.utils.logger import setup_logging


def main():
    setup_logging("INFO")
    
    print("=" * 60)
    print("RUNTIME RISK MANAGER TEST")
    print("=" * 60)
    
    # Custom limits for testing
    limits = RiskLimits(
        max_daily_loss_pct=0.05,      # 5% daily loss
        max_total_drawdown_pct=0.10,  # 10% total DD
        max_exposure_pct=0.30,        # 30% max exposure
        max_daily_trades=10,
        max_consecutive_losses=3,      # Halt after 3 losses
        max_position_size_pct=0.10,   # 10% per trade
        min_balance=50.0,
    )
    
    # Initialize
    rm = RuntimeRiskManager(
        limits=limits,
        state_file="test_risk_state.json",
    )
    
    rm.initialize(starting_balance=200.0)
    
    print("\n--- INITIAL STATUS ---")
    rm.print_status()
    
    # Test 1: Valid trade
    print("\n--- TEST 1: Valid Trade ---")
    valid, reason = rm.validate_trade(
        side="LONG",
        quantity=0.0001,
        entry_price=95000,
        stop_loss=93500,
    )
    print(f"Valid: {valid} | Reason: {reason}")
    
    if valid:
        # Register position
        rm.register_position(
            position_id="TEST_001",
            side="LONG",
            quantity=0.0001,
            entry_price=95000,
            stop_loss=93500,
            take_profit=98000,
        )
        rm.print_status()
        
        # Close with profit
        rm.close_position("TEST_001", exit_price=96500, pnl=0.15)
        print("\nAfter WIN:")
        rm.print_status()
    
    # Test 2: Consecutive losses
    print("\n--- TEST 2: Consecutive Losses ---")
    
    for i in range(3):
        pos_id = f"LOSS_{i}"
        rm.register_position(
            position_id=pos_id,
            side="LONG",
            quantity=0.0001,
            entry_price=95000,
            stop_loss=93500,
            take_profit=98000,
        )
        rm.close_position(pos_id, exit_price=93500, pnl=-0.15)
        print(f"Loss {i+1}: Consecutive = {rm.get_status()['consecutive_losses']}")
    
    print("\nAfter 3 consecutive losses:")
    rm.print_status()
    
    # Test 3: Try trade when halted
    print("\n--- TEST 3: Trade While Halted ---")
    valid, reason = rm.validate_trade(
        side="LONG",
        quantity=0.0001,
        entry_price=95000,
        stop_loss=93500,
    )
    print(f"Valid: {valid} | Reason: {reason}")
    
    # Resume
    print("\n--- RESUME ---")
    rm.resume()
    rm.print_status()
    
    print("\n--- TEST COMPLETE ---")


if __name__ == "__main__":
    main()
