"""
Signal Model

Signal representation - immutable after creation.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional


class Bias(str, Enum):
    """Trading bias direction."""
    LONG = "LONG"
    SHORT = "SHORT"
    FLAT = "FLAT"


@dataclass(frozen=True)
class Signal:
    """
    Immutable trading signal.
    
    Signals are FACTS, not suggestions.
    Once created, they cannot be modified.
    """
    symbol: str
    timeframe: str
    bias: Bias
    z_score: float
    atr: Decimal
    timestamp: datetime
    
    # Optional metadata
    id: Optional[int] = None
    created_at: Optional[datetime] = None

    def __post_init__(self):
        """Ensure timestamp is UTC."""
        if self.timestamp.tzinfo is None:
            object.__setattr__(
                self, 
                'timestamp', 
                self.timestamp.replace(tzinfo=timezone.utc)
            )

    @property
    def is_entry_signal(self) -> bool:
        """Check if this is an entry signal (LONG or SHORT)."""
        return self.bias in (Bias.LONG, Bias.SHORT)

    @property
    def is_flat(self) -> bool:
        """Check if this is a flat/neutral signal."""
        return self.bias == Bias.FLAT

    def to_dict(self) -> dict:
        """Convert to dictionary for storage."""
        return {
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "bias": self.bias.value,
            "z_score": self.z_score,
            "atr": str(self.atr),
            "timestamp": self.timestamp.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Signal":
        """Create from dictionary."""
        return cls(
            id=data.get("id"),
            symbol=data["symbol"],
            timeframe=data["timeframe"],
            bias=Bias(data["bias"]),
            z_score=float(data["z_score"]),
            atr=Decimal(str(data["atr"])),
            timestamp=datetime.fromisoformat(data["timestamp"]),
            created_at=datetime.fromisoformat(data["created_at"]) if data.get("created_at") else None,
        )
