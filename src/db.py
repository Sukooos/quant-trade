"""
Database Connection

Raw SQL database operations using psycopg2.
NO ORM - direct SQL only.
"""

import psycopg2
from psycopg2.extras import RealDictCursor
from contextlib import contextmanager
from typing import Generator, Optional, Any, List, Dict

from src.config import get_config
from src.utils.logger import get_logger


logger = get_logger(__name__)


class Database:
    """
    Database connection manager.
    
    Uses raw SQL with psycopg2.
    Connection pooling can be added later if needed.
    """
    
    def __init__(self):
        self._connection: Optional[psycopg2.extensions.connection] = None
        self._config = get_config().database
    
    def connect(self) -> None:
        """Establish database connection."""
        if self._connection is None or self._connection.closed:
            self._connection = psycopg2.connect(
                host=self._config.host,
                port=self._config.port,
                database=self._config.name,
                user=self._config.user,
                password=self._config.password,
            )
            logger.info("Database connection established")
    
    def disconnect(self) -> None:
        """Close database connection."""
        if self._connection and not self._connection.closed:
            self._connection.close()
            logger.info("Database connection closed")
    
    @contextmanager
    def get_cursor(self, dict_cursor: bool = True) -> Generator:
        """
        Get a database cursor.
        
        Args:
            dict_cursor: If True, return rows as dictionaries
            
        Yields:
            Database cursor
        """
        self.connect()
        cursor_factory = RealDictCursor if dict_cursor else None
        cursor = self._connection.cursor(cursor_factory=cursor_factory)
        try:
            yield cursor
            self._connection.commit()
        except Exception as e:
            self._connection.rollback()
            logger.error(f"Database error: {e}")
            raise
        finally:
            cursor.close()
    
    def execute(
        self,
        query: str,
        params: tuple = None,
    ) -> None:
        """
        Execute a query without returning results.
        
        Args:
            query: SQL query string
            params: Query parameters
        """
        with self.get_cursor() as cursor:
            cursor.execute(query, params)
    
    def fetch_one(
        self,
        query: str,
        params: tuple = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Execute query and fetch one result.
        
        Args:
            query: SQL query string
            params: Query parameters
            
        Returns:
            Single row as dictionary, or None
        """
        with self.get_cursor() as cursor:
            cursor.execute(query, params)
            return cursor.fetchone()
    
    def fetch_all(
        self,
        query: str,
        params: tuple = None,
    ) -> List[Dict[str, Any]]:
        """
        Execute query and fetch all results.
        
        Args:
            query: SQL query string
            params: Query parameters
            
        Returns:
            List of rows as dictionaries
        """
        with self.get_cursor() as cursor:
            cursor.execute(query, params)
            return cursor.fetchall()
    
    def insert_returning(
        self,
        query: str,
        params: tuple = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Execute INSERT with RETURNING clause.
        
        Args:
            query: SQL INSERT query with RETURNING
            params: Query parameters
            
        Returns:
            Inserted row as dictionary
        """
        with self.get_cursor() as cursor:
            cursor.execute(query, params)
            return cursor.fetchone()


# Singleton database instance
_db: Optional[Database] = None


def get_database() -> Database:
    """Get database singleton."""
    global _db
    if _db is None:
        _db = Database()
    return _db
