"""
Trade Model

Trade representation for position tracking.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional


class TradeStatus(str, Enum):
    """Trade status."""
    OPEN = "OPEN"
    CLOSED = "CLOSED"


class ExitReason(str, Enum):
    """Reason for trade exit."""
    STOP_LOSS = "SL"
    TAKE_PROFIT = "TP"
    SIGNAL = "SIGNAL"
    MANUAL = "MANUAL"
    HALT = "HALT"


@dataclass
class Trade:
    """
    Trade representation.
    
    Tracks a complete trade lifecycle from entry to exit.
    """
    symbol: str
    side: str  # BUY or SELL (from OrderSide)
    quantity: Decimal
    entry_price: Decimal
    entry_time: datetime
    
    # Stop loss and take profit levels
    stop_loss: Optional[Decimal] = None
    take_profit: Optional[Decimal] = None
    
    # Exit information (filled when trade closes)
    exit_price: Optional[Decimal] = None
    exit_time: Optional[datetime] = None
    exit_reason: Optional[ExitReason] = None
    
    # PnL calculations (filled when trade closes)
    pnl: Optional[Decimal] = None
    pnl_percent: Optional[Decimal] = None
    pnl_r: Optional[Decimal] = None  # PnL in R units
    
    # Status
    status: TradeStatus = TradeStatus.OPEN
    
    # Database ID and foreign key
    id: Optional[int] = None
    order_id: Optional[int] = None

    @property
    def is_open(self) -> bool:
        """Check if trade is still open."""
        return self.status == TradeStatus.OPEN

    @property
    def is_long(self) -> bool:
        """Check if this is a long trade."""
        return self.side == "BUY"

    @property
    def is_short(self) -> bool:
        """Check if this is a short trade."""
        return self.side == "SELL"

    def calculate_pnl(self, exit_price: Decimal) -> Decimal:
        """
        Calculate PnL for given exit price.
        
        Args:
            exit_price: The price at which trade would exit
            
        Returns:
            PnL in quote currency (e.g., USDT)
        """
        if self.is_long:
            return (exit_price - self.entry_price) * self.quantity
        else:
            return (self.entry_price - exit_price) * self.quantity

    def calculate_pnl_percent(self, exit_price: Decimal) -> Decimal:
        """
        Calculate PnL percentage.
        
        Args:
            exit_price: The price at which trade would exit
            
        Returns:
            PnL as percentage (e.g., 0.05 = 5%)
        """
        if self.is_long:
            return (exit_price - self.entry_price) / self.entry_price
        else:
            return (self.entry_price - exit_price) / self.entry_price

    def calculate_pnl_r(self, exit_price: Decimal) -> Optional[Decimal]:
        """
        Calculate PnL in R units.
        
        R = risk per trade (distance to stop loss)
        
        Args:
            exit_price: The price at which trade would exit
            
        Returns:
            PnL in R units, or None if no stop loss set
        """
        if self.stop_loss is None:
            return None
        
        # Calculate R (risk distance)
        if self.is_long:
            r_distance = self.entry_price - self.stop_loss
            pnl_distance = exit_price - self.entry_price
        else:
            r_distance = self.stop_loss - self.entry_price
            pnl_distance = self.entry_price - exit_price
        
        if r_distance == 0:
            return None
        
        return pnl_distance / r_distance

    def close(
        self,
        exit_price: Decimal,
        exit_time: datetime,
        reason: ExitReason,
    ) -> None:
        """
        Close the trade and calculate final PnL.
        
        Args:
            exit_price: Price at which trade was closed
            exit_time: Time of exit
            reason: Reason for closing
        """
        self.exit_price = exit_price
        self.exit_time = exit_time
        self.exit_reason = reason
        self.status = TradeStatus.CLOSED
        
        # Calculate PnL
        self.pnl = self.calculate_pnl(exit_price)
        self.pnl_percent = self.calculate_pnl_percent(exit_price)
        self.pnl_r = self.calculate_pnl_r(exit_price)

    def to_dict(self) -> dict:
        """Convert to dictionary for storage."""
        return {
            "order_id": self.order_id,
            "symbol": self.symbol,
            "side": self.side,
            "quantity": str(self.quantity),
            "entry_price": str(self.entry_price),
            "exit_price": str(self.exit_price) if self.exit_price else None,
            "stop_loss": str(self.stop_loss) if self.stop_loss else None,
            "take_profit": str(self.take_profit) if self.take_profit else None,
            "pnl": str(self.pnl) if self.pnl else None,
            "pnl_percent": str(self.pnl_percent) if self.pnl_percent else None,
            "pnl_r": str(self.pnl_r) if self.pnl_r else None,
            "entry_time": self.entry_time.isoformat(),
            "exit_time": self.exit_time.isoformat() if self.exit_time else None,
            "exit_reason": self.exit_reason.value if self.exit_reason else None,
            "status": self.status.value,
        }
