"""
Execution Engine

Order placement and position management via ccxt.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional, Tuple
import time

import ccxt

from src.config import get_config
from src.models.order import Order, OrderSide, OrderType, OrderStatus, generate_client_order_id
from src.models.trade import Trade, TradeStatus, ExitReason
from src.models.signal import Signal, Bias
from src.repositories.order_repo import OrderRepository
from src.engines.risk_engine import RiskEngine
from src.utils.logger import get_logger, get_trade_logger


logger = get_logger(__name__)
trade_logger = get_trade_logger()


class ExecutionEngine:
    """
    Order execution engine.
    
    Responsibilities:
    - Order placement via exchange
    - Position tracking
    - Idempotent retry logic
    - Stop Loss / Take Profit management
    """
    
    def __init__(self, risk_engine: RiskEngine):
        self.config = get_config()
        self.risk_engine = risk_engine
        self.order_repo = OrderRepository()
        
        self._exchange: Optional[ccxt.Exchange] = None
        self._current_position: Optional[Trade] = None
    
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
                'options': {
                    'defaultType': 'future',  # For futures trading
                }
            })
            
            logger.info(f"Connected to {exchange_id} futures (testnet={self.config.exchange.testnet})")
        
        return self._exchange
    
    @property
    def has_position(self) -> bool:
        """Check if there's an open position."""
        return self._current_position is not None and self._current_position.is_open
    
    @property
    def current_position(self) -> Optional[Trade]:
        """Get current open position."""
        return self._current_position if self.has_position else None
    
    def execute_signal(
        self,
        signal: Signal,
        entry_price: Decimal,
        stop_loss: Decimal,
        take_profit: Decimal,
        equity: Decimal,
    ) -> Optional[Trade]:
        """
        Execute a trading signal.
        
        Args:
            signal: The signal to execute
            entry_price: Current market price for entry
            stop_loss: Stop loss price
            take_profit: Take profit price
            equity: Current account equity
            
        Returns:
            Trade if successful, None otherwise
        """
        # Pre-flight checks
        if not self.risk_engine.can_trade:
            trade_logger.log_skip("Risk engine not allowing trades")
            return None
        
        if self.has_position:
            trade_logger.log_skip("Position already open")
            return None
        
        # Calculate position size
        size = self.risk_engine.calculate_position_size(
            equity=equity,
            entry_price=entry_price,
            stop_loss_price=stop_loss,
        )
        
        if size <= 0:
            trade_logger.log_skip("Calculated position size is 0")
            return None
        
        # Determine order side
        side = OrderSide.BUY if signal.bias == Bias.LONG else OrderSide.SELL
        
        # Create order
        order = Order(
            symbol=signal.symbol,
            side=side,
            order_type=OrderType.MARKET,
            quantity=size,
            stop_loss=stop_loss,
            take_profit=take_profit,
        )
        
        # Execute with retry
        success = self._execute_order_with_retry(order)
        
        if not success:
            return None
        
        # Create trade record
        trade = Trade(
            symbol=signal.symbol,
            side=side.value,
            quantity=size,
            entry_price=entry_price,
            entry_time=datetime.now(timezone.utc),
            stop_loss=stop_loss,
            take_profit=take_profit,
            order_id=order.id,
        )
        
        self._current_position = trade
        
        # Log entry
        trade_logger.log_entry(
            symbol=trade.symbol,
            side=trade.side,
            price=float(entry_price),
            size=float(size),
            sl=float(stop_loss),
            tp=float(take_profit),
            client_order_id=order.client_order_id,
        )
        
        return trade
    
    def close_position(
        self,
        reason: ExitReason,
        exit_price: Decimal,
    ) -> Optional[Trade]:
        """
        Close the current position.
        
        Args:
            reason: Reason for closing
            exit_price: Exit price
            
        Returns:
            Closed trade, or None if no position
        """
        if not self.has_position:
            logger.warning("No position to close")
            return None
        
        trade = self._current_position
        
        # Determine closing order side (opposite of position)
        close_side = OrderSide.SELL if trade.is_long else OrderSide.BUY
        
        # Create close order
        order = Order(
            symbol=trade.symbol,
            side=close_side,
            order_type=OrderType.MARKET,
            quantity=trade.quantity,
        )
        
        # Execute close order
        success = self._execute_order_with_retry(order)
        
        if not success:
            logger.error("Failed to close position")
            return None
        
        # Close trade record
        trade.close(
            exit_price=exit_price,
            exit_time=datetime.now(timezone.utc),
            reason=reason,
        )
        
        # Update risk engine with PnL
        self.risk_engine.update_pnl(
            pnl=trade.pnl,
            equity=self._get_account_equity(),
        )
        
        # Log exit
        trade_logger.log_exit(
            symbol=trade.symbol,
            side=trade.side,
            entry_price=float(trade.entry_price),
            exit_price=float(exit_price),
            pnl=float(trade.pnl) if trade.pnl else 0,
            pnl_r=float(trade.pnl_r) if trade.pnl_r else 0,
            reason=reason.value,
        )
        
        # Clear position
        self._current_position = None
        
        return trade
    
    def check_sl_tp(self, current_price: Decimal) -> Optional[ExitReason]:
        """
        Check if SL or TP is hit.
        
        Args:
            current_price: Current market price
            
        Returns:
            ExitReason if SL/TP hit, None otherwise
        """
        if not self.has_position:
            return None
        
        trade = self._current_position
        
        if trade.is_long:
            if current_price <= trade.stop_loss:
                return ExitReason.STOP_LOSS
            if current_price >= trade.take_profit:
                return ExitReason.TAKE_PROFIT
        else:  # SHORT
            if current_price >= trade.stop_loss:
                return ExitReason.STOP_LOSS
            if current_price <= trade.take_profit:
                return ExitReason.TAKE_PROFIT
        
        return None
    
    def _execute_order_with_retry(
        self,
        order: Order,
        max_retries: int = 3,
        retry_delay: float = 1.0,
    ) -> bool:
        """
        Execute order with idempotent retry.
        
        Args:
            order: Order to execute
            max_retries: Maximum retry attempts
            retry_delay: Delay between retries in seconds
            
        Returns:
            True if order filled, False otherwise
        """
        # Save order to database first (for idempotency)
        self.order_repo.save(order)
        
        for attempt in range(max_retries):
            try:
                # Check if order already exists on exchange
                existing = self._check_existing_order(order.client_order_id)
                
                if existing:
                    logger.info(f"Order {order.client_order_id} already exists")
                    order.exchange_order_id = existing.get('id')
                    order.status = OrderStatus.FILLED
                    self.risk_engine.clear_api_errors()
                    return True
                
                # Place new order
                result = self._place_order(order)
                
                if result:
                    order.exchange_order_id = result.get('id')
                    order.status = OrderStatus.FILLED
                    
                    # Update in database
                    self.order_repo.update_status(
                        client_order_id=order.client_order_id,
                        status=OrderStatus.FILLED,
                        exchange_order_id=order.exchange_order_id,
                    )
                    
                    self.risk_engine.clear_api_errors()
                    return True
                    
            except Exception as e:
                self.risk_engine.record_api_error()
                logger.error(f"Order attempt {attempt + 1} failed: {e}")
                
                if attempt < max_retries - 1:
                    time.sleep(retry_delay)
        
        # All retries failed
        order.status = OrderStatus.FAILED
        self.order_repo.update_status(
            client_order_id=order.client_order_id,
            status=OrderStatus.FAILED,
            error_message="Max retries exceeded",
        )
        
        return False
    
    def _place_order(self, order: Order) -> Optional[dict]:
        """
        Place order on exchange.
        
        Args:
            order: Order to place
            
        Returns:
            Exchange response, or None if failed
        """
        try:
            # For market orders
            if order.order_type == OrderType.MARKET:
                result = self.exchange.create_order(
                    symbol=order.symbol,
                    type='market',
                    side=order.side.value.lower(),
                    amount=float(order.quantity),
                    params={
                        'clientOrderId': order.client_order_id,
                    }
                )
                
                logger.info(f"Order placed: {order.client_order_id}")
                return result
                
        except Exception as e:
            logger.error(f"Failed to place order: {e}")
            raise
        
        return None
    
    def _check_existing_order(self, client_order_id: str) -> Optional[dict]:
        """
        Check if order already exists on exchange.
        
        Args:
            client_order_id: Client order ID to check
            
        Returns:
            Order info if exists, None otherwise
        """
        try:
            # Implementation depends on exchange
            # This is a simplified version
            orders = self.exchange.fetch_orders(
                symbol=self.config.trading.symbol,
                limit=50,
            )
            
            for order in orders:
                if order.get('clientOrderId') == client_order_id:
                    return order
                    
        except Exception as e:
            logger.warning(f"Failed to check existing order: {e}")
        
        return None
    
    def _get_account_equity(self) -> Decimal:
        """
        Get current account equity from exchange.
        
        Returns:
            Account equity
        """
        try:
            balance = self.exchange.fetch_balance()
            
            # For futures, look for USDT balance
            usdt_balance = balance.get('USDT', {})
            equity = usdt_balance.get('total', 0)
            
            return Decimal(str(equity))
            
        except Exception as e:
            logger.error(f"Failed to fetch equity: {e}")
            return Decimal("0")
    
    def sync_position_from_exchange(self) -> None:
        """
        Sync local position state with exchange.
        
        Used for recovery after restart.
        """
        try:
            positions = self.exchange.fetch_positions([self.config.trading.symbol])
            
            for pos in positions:
                if pos.get('contracts', 0) > 0:
                    # There's an open position on exchange
                    # Recreate local state
                    side = "BUY" if pos.get('side') == 'long' else "SELL"
                    
                    self._current_position = Trade(
                        symbol=self.config.trading.symbol,
                        side=side,
                        quantity=Decimal(str(pos.get('contracts', 0))),
                        entry_price=Decimal(str(pos.get('entryPrice', 0))),
                        entry_time=datetime.now(timezone.utc),  # Approximate
                    )
                    
                    logger.info(f"Synced position from exchange: {self._current_position}")
                    return
            
            # No position found
            self._current_position = None
            logger.info("No open position on exchange")
            
        except Exception as e:
            logger.error(f"Failed to sync position: {e}")
