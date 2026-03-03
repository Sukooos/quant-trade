"""
Order Model

Order representation for exchange operations.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional
import uuid


class OrderSide(str, Enum):
    """Order side."""
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    """Order type."""
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP_MARKET = "STOP_MARKET"
    TAKE_PROFIT_MARKET = "TAKE_PROFIT_MARKET"


class OrderStatus(str, Enum):
    """Order status."""
    PENDING = "PENDING"
    SUBMITTED = "SUBMITTED"
    FILLED = "FILLED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    FAILED = "FAILED"


def generate_client_order_id() -> str:
    """
    Generate unique client order ID.
    
    Format: AG-{timestamp}-{uuid4_short}
    Example: AG-20251226010000-a1b2c3d4
    """
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    unique_id = uuid.uuid4().hex[:8]
    return f"AG-{timestamp}-{unique_id}"


@dataclass
class Order:
    """
    Order representation.
    
    Every order MUST have a unique client_order_id.
    This ensures idempotent retries.
    """
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: Decimal
    
    # Auto-generated unique ID
    client_order_id: str = field(default_factory=generate_client_order_id)
    
    # Exchange-assigned ID (after submission)
    exchange_order_id: Optional[str] = None
    
    # Price fields
    price: Optional[Decimal] = None
    stop_loss: Optional[Decimal] = None
    take_profit: Optional[Decimal] = None
    
    # Status tracking
    status: OrderStatus = OrderStatus.PENDING
    error_message: Optional[str] = None
    
    # Timestamps
    id: Optional[int] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def is_open(self) -> bool:
        """Check if order is still open."""
        return self.status in (
            OrderStatus.PENDING,
            OrderStatus.SUBMITTED,
            OrderStatus.PARTIALLY_FILLED,
        )

    @property
    def is_final(self) -> bool:
        """Check if order has reached final state."""
        return self.status in (
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
            OrderStatus.EXPIRED,
            OrderStatus.FAILED,
        )

    def to_dict(self) -> dict:
        """Convert to dictionary for storage."""
        return {
            "client_order_id": self.client_order_id,
            "exchange_order_id": self.exchange_order_id,
            "symbol": self.symbol,
            "side": self.side.value,
            "order_type": self.order_type.value,
            "quantity": str(self.quantity),
            "price": str(self.price) if self.price else None,
            "stop_loss": str(self.stop_loss) if self.stop_loss else None,
            "take_profit": str(self.take_profit) if self.take_profit else None,
            "status": self.status.value,
            "error_message": self.error_message,
        }
