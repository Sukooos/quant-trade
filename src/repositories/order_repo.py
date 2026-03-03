"""
Order Repository

Raw SQL operations for order data.
"""

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from src.db import get_database
from src.models.order import Order, OrderSide, OrderType, OrderStatus
from src.utils.logger import get_logger


logger = get_logger(__name__)


class OrderRepository:
    """
    Repository for order data operations.
    """
    
    def __init__(self):
        self.db = get_database()
    
    def save(self, order: Order) -> Order:
        """
        Save a new order.
        
        Args:
            order: Order to save
            
        Returns:
            Saved order with ID
        """
        query = """
            INSERT INTO orders (
                client_order_id, exchange_order_id, symbol, side, 
                order_type, quantity, price, stop_loss, take_profit, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, created_at, updated_at
        """
        
        result = self.db.insert_returning(query, (
            order.client_order_id,
            order.exchange_order_id,
            order.symbol,
            order.side.value,
            order.order_type.value,
            order.quantity,
            order.price,
            order.stop_loss,
            order.take_profit,
            order.status.value,
        ))
        
        order.id = result["id"]
        order.created_at = result["created_at"]
        order.updated_at = result["updated_at"]
        
        return order
    
    def update_status(
        self,
        client_order_id: str,
        status: OrderStatus,
        exchange_order_id: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> bool:
        """
        Update order status.
        
        Args:
            client_order_id: Unique client order ID
            status: New status
            exchange_order_id: Exchange-assigned order ID
            error_message: Error message if failed
            
        Returns:
            True if order was updated
        """
        query = """
            UPDATE orders
            SET status = %s,
                exchange_order_id = COALESCE(%s, exchange_order_id),
                error_message = %s
            WHERE client_order_id = %s
        """
        
        self.db.execute(query, (
            status.value,
            exchange_order_id,
            error_message,
            client_order_id,
        ))
        
        return True
    
    def get_by_client_id(self, client_order_id: str) -> Optional[Order]:
        """
        Get order by client order ID.
        
        Args:
            client_order_id: Unique client order ID
            
        Returns:
            Order, or None if not found
        """
        query = """
            SELECT id, client_order_id, exchange_order_id, symbol, side,
                   order_type, quantity, price, stop_loss, take_profit,
                   status, error_message, created_at, updated_at
            FROM orders
            WHERE client_order_id = %s
        """
        
        row = self.db.fetch_one(query, (client_order_id,))
        return self._row_to_order(row) if row else None
    
    def get_open_orders(self, symbol: str) -> List[Order]:
        """
        Get all open orders for a symbol.
        
        Args:
            symbol: Trading pair symbol
            
        Returns:
            List of open orders
        """
        query = """
            SELECT id, client_order_id, exchange_order_id, symbol, side,
                   order_type, quantity, price, stop_loss, take_profit,
                   status, error_message, created_at, updated_at
            FROM orders
            WHERE symbol = %s
              AND status IN ('PENDING', 'SUBMITTED', 'PARTIALLY_FILLED')
            ORDER BY created_at DESC
        """
        
        rows = self.db.fetch_all(query, (symbol,))
        return [self._row_to_order(row) for row in rows]
    
    def get_recent(
        self,
        symbol: str,
        limit: int = 50,
    ) -> List[Order]:
        """
        Get recent orders.
        
        Args:
            symbol: Trading pair symbol
            limit: Maximum number of orders
            
        Returns:
            List of orders, newest first
        """
        query = """
            SELECT id, client_order_id, exchange_order_id, symbol, side,
                   order_type, quantity, price, stop_loss, take_profit,
                   status, error_message, created_at, updated_at
            FROM orders
            WHERE symbol = %s
            ORDER BY created_at DESC
            LIMIT %s
        """
        
        rows = self.db.fetch_all(query, (symbol, limit))
        return [self._row_to_order(row) for row in rows]
    
    def _row_to_order(self, row: dict) -> Order:
        """Convert database row to Order object."""
        order = Order(
            symbol=row["symbol"],
            side=OrderSide(row["side"]),
            order_type=OrderType(row["order_type"]),
            quantity=Decimal(str(row["quantity"])),
            client_order_id=row["client_order_id"],
        )
        
        order.id = row["id"]
        order.exchange_order_id = row["exchange_order_id"]
        order.price = Decimal(str(row["price"])) if row["price"] else None
        order.stop_loss = Decimal(str(row["stop_loss"])) if row["stop_loss"] else None
        order.take_profit = Decimal(str(row["take_profit"])) if row["take_profit"] else None
        order.status = OrderStatus(row["status"])
        order.error_message = row["error_message"]
        order.created_at = row["created_at"]
        order.updated_at = row["updated_at"]
        
        return order
