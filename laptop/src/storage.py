"""
PostgreSQL Storage Module

Handles all database operations for the Edge AI LoRa system.
Stores results, rawData, processed data, and error logs.
"""

import psycopg2
import psycopg2.extras
import json
import logging
from typing import Dict, Any, Optional
from datetime import datetime

logger = logging.getLogger(__name__)


class PostgreSQLStorage:
    """Handles PostgreSQL database operations."""
    
    def __init__(self, host: str = "localhost", port: int = 5432,
                 dbname: str = "edge_db", user: str = "edge_user",
                 password: str = "edge_password"):
        """
        Initialize database connection parameters.
        
        Args:
            host: PostgreSQL host
            port: PostgreSQL port
            dbname: Database name
            user: Database user
            password: Database password
        """
        self.host = host
        self.port = port
        self.dbname = dbname
        self.user = user
        self.password = password
        self.connection = None
        logger.info(f"PostgreSQLStorage initialized for {host}:{port}/{dbname}")
    
    def connect(self) -> bool:
        """Establish database connection. Returns True if successful."""
        try:
            self.connection = psycopg2.connect(
                host=self.host,
                port=self.port,
                dbname=self.dbname,
                user=self.user,
                password=self.password
            )
            logger.info(f"Connected to PostgreSQL at {self.host}:{self.port}/{self.dbname}")
            self._initialize_database()
            return True
        except psycopg2.Error as e:
            logger.error(f"Database connection failed: {e}")
            return False
    
    def disconnect(self):
        """Close database connection."""
        if self.connection:
            self.connection.close()
            logger.info("Database connection closed")
    
    def _initialize_database(self):
        """Create required tables if they don't exist."""
        try:
            with self.connection.cursor() as cursor:
                # Messages table for both results and rawData
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS messages (
                        id SERIAL PRIMARY KEY,
                        message_type VARCHAR(20) NOT NULL,
                        timestamp TIMESTAMP NOT NULL,
                        edge_timestamp VARCHAR(255) NOT NULL,
                        data JSONB NOT NULL,
                        processed_data JSONB,
                        received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                
                # Error log table
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS error_log (
                        id SERIAL PRIMARY KEY,
                        original_message TEXT,
                        error_type VARCHAR(255) NOT NULL,
                        error_details TEXT,
                        edge_timestamp VARCHAR(255),
                        received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                
                # Indexes for faster queries
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_type ON messages(message_type)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_timestamp ON messages(received_at)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_errors_type ON error_log(error_type)")
                
                self.connection.commit()
                logger.info("Database tables initialized")
        except psycopg2.Error as e:
            logger.error(f"Database initialization failed: {e}")
            self.connection.rollback()
    
    def store_results(self, message: Dict[str, Any]) -> bool:
        """
        Store a results message in the database.
        
        Args:
            message: results message dict
            
        Returns:
            True if stored successfully
        """
        try:
            with self.connection.cursor() as cursor:
                # Parse edge timestamp
                edge_ts = message.get("timestamp", "")
                try:
                    # Try to parse as ISO format or keep as string
                    ts = datetime.fromisoformat(edge_ts) if edge_ts else datetime.now()
                except ValueError:
                    ts = datetime.now()
                
                cursor.execute("""
                    INSERT INTO messages 
                    (message_type, timestamp, edge_timestamp, data, processed_data)
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    "results",
                    ts,
                    edge_ts,
                    json.dumps(message),
                    None
                ))
                self.connection.commit()
                logger.info(f"Stored results message: {edge_ts}")
                return True
        except psycopg2.Error as e:
            logger.error(f"Failed to store results: {e}")
            self.connection.rollback()
            return False
    
    def store_rawdata(self, message: Dict[str, Any], processed: Dict[str, Any]) -> bool:
        """
        Store a rawData message and its processed output.
        
        Args:
            message: original rawData message
            processed: processed data from processor
            
        Returns:
            True if stored successfully
        """
        try:
            with self.connection.cursor() as cursor:
                edge_ts = message.get("timestamp", "")
                try:
                    ts = datetime.fromisoformat(edge_ts) if edge_ts else datetime.now()
                except ValueError:
                    ts = datetime.now()
                
                cursor.execute("""
                    INSERT INTO messages 
                    (message_type, timestamp, edge_timestamp, data, processed_data)
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    "rawData",
                    ts,
                    edge_ts,
                    json.dumps(message),
                    json.dumps(processed)
                ))
                self.connection.commit()
                logger.info(f"Stored rawData message: {edge_ts}")
                return True
        except psycopg2.Error as e:
            logger.error(f"Failed to store rawData: {e}")
            self.connection.rollback()
            return False
    
    def log_error(self, message: Any, error_type: str) -> bool:
        """
        Log an error with the original message.
        
        Args:
            message: Original message (string or dict)
            error_type: Type/description of error
            
        Returns:
            True if logged successfully
        """
        try:
            with self.connection.cursor() as cursor:
                # Handle both string and dict messages
                if isinstance(message, dict):
                    original_msg = json.dumps(message)
                    edge_ts = message.get("timestamp", "")
                else:
                    original_msg = str(message)
                    edge_ts = None
                
                cursor.execute("""
                    INSERT INTO error_log 
                    (original_message, error_type, edge_timestamp)
                    VALUES (%s, %s, %s)
                """, (
                    original_msg,
                    error_type,
                    edge_ts
                ))
                self.connection.commit()
                logger.warning(f"Logged error: {error_type} - {original_msg[:50]}...")
                return True
        except psycopg2.Error as e:
            logger.error(f"Failed to log error: {e}")
            self.connection.rollback()
            return False
    
    def get_message_count(self) -> int:
        """Get total number of stored messages."""
        try:
            with self.connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) FROM messages")
                return cursor.fetchone()[0]
        except psycopg2.Error as e:
            logger.error(f"Failed to get message count: {e}")
            return 0
    
    def get_error_count(self) -> int:
        """Get total number of logged errors."""
        try:
            with self.connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) FROM error_log")
                return cursor.fetchone()[0]
        except psycopg2.Error as e:
            logger.error(f"Failed to get error count: {e}")
            return 0


# Global storage instance (lazy initialization)
_storage: Optional[PostgreSQLStorage] = None


def get_storage() -> PostgreSQLStorage:
    """Get or create the global storage instance."""
    global _storage
    if _storage is None:
        _storage = PostgreSQLStorage()
        _storage.connect()
    return _storage


def store_results(message: Dict[str, Any]) -> bool:
    """Convenience function to store results."""
    return get_storage().store_results(message)


def store_rawdata(message: Dict[str, Any], processed: Dict[str, Any]) -> bool:
    """Convenience function to store rawData."""
    return get_storage().store_rawdata(message, processed)


def log_error(message: Any, error_type: str) -> bool:
    """Convenience function to log error."""
    return get_storage().log_error(message, error_type)
