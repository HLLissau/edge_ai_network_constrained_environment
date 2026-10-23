"""
PostgreSQL Storage Module

Handles all database operations for the Edge AI LoRa system.
Stores inference results, raw images, processed data, and error logs.
"""

import psycopg2
import psycopg2.extras
import json
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)


def _safe_error_details(original: Any) -> str:
    """Render an original record as text for error logging, without dumping raw image bytes."""
    if isinstance(original, dict):
        safe = {k: (f"<{len(v)} bytes>" if k == "body" and isinstance(v, (bytes, bytearray)) else v)
                for k, v in original.items()}
        return json.dumps(safe)
    return str(original)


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
                # Inference result records (protocol type "LR")
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS inference_results (
                        id SERIAL PRIMARY KEY,
                        message_id INTEGER NOT NULL,
                        label VARCHAR(255) NOT NULL,
                        confidence INTEGER NOT NULL,
                        received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)

                # Complete RAW/JPEG image records (protocol type "LU").
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS raw_images (
                        id SERIAL PRIMARY KEY,
                        message_id INTEGER NOT NULL,
                        width INTEGER NOT NULL,
                        height INTEGER NOT NULL,
                        pixel_format SMALLINT NOT NULL,
                        image_data BYTEA NOT NULL,
                        processed_data JSONB,
                        image_type VARCHAR(8) NOT NULL DEFAULT 'RAW',
                        image_size_bytes BIGINT NOT NULL DEFAULT 0,
                        transfer_duration_ms BIGINT,
                        sender_elapsed_ms BIGINT,
                        jpeg_quality SMALLINT,
                        compression_ratio DOUBLE PRECISION,
                        raw_size_bytes BIGINT,
                        data_retries INTEGER,
                        data_ack_timeouts INTEGER,
                        ack_timeout_ms BIGINT,
                        expected_retry_delay_ms BIGINT,
                        received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                cursor.execute("ALTER TABLE raw_images ADD COLUMN IF NOT EXISTS image_type VARCHAR(8) NOT NULL DEFAULT 'RAW'")
                cursor.execute("ALTER TABLE raw_images ADD COLUMN IF NOT EXISTS image_size_bytes BIGINT NOT NULL DEFAULT 0")
                cursor.execute("ALTER TABLE raw_images ADD COLUMN IF NOT EXISTS transfer_duration_ms BIGINT")
                cursor.execute("ALTER TABLE raw_images ADD COLUMN IF NOT EXISTS sender_elapsed_ms BIGINT")
                cursor.execute("ALTER TABLE raw_images ADD COLUMN IF NOT EXISTS jpeg_quality SMALLINT")
                cursor.execute("ALTER TABLE raw_images ADD COLUMN IF NOT EXISTS compression_ratio DOUBLE PRECISION")
                cursor.execute("ALTER TABLE raw_images ADD COLUMN IF NOT EXISTS raw_size_bytes BIGINT")
                cursor.execute("ALTER TABLE raw_images ADD COLUMN IF NOT EXISTS data_retries INTEGER")
                cursor.execute("ALTER TABLE raw_images ADD COLUMN IF NOT EXISTS data_ack_timeouts INTEGER")
                cursor.execute("ALTER TABLE raw_images ADD COLUMN IF NOT EXISTS ack_timeout_ms BIGINT")
                cursor.execute("ALTER TABLE raw_images ADD COLUMN IF NOT EXISTS expected_retry_delay_ms BIGINT")
                
                # Error log table
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS error_log (
                        id SERIAL PRIMARY KEY,
                        error_type VARCHAR(255) NOT NULL,
                        error_details TEXT,
                        received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                
                # Indexes for faster queries
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_results_message_id ON inference_results(message_id)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_images_message_id ON raw_images(message_id)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_errors_type ON error_log(error_type)")
                
                self.connection.commit()
                logger.info("Database tables initialized")
        except psycopg2.Error as e:
            logger.error(f"Database initialization failed: {e}")
            self.connection.rollback()
    
    def store_result(self, message: Dict[str, Any]) -> bool:
        """
        Store an inference result record in the database.
        
        Args:
            message: parsed result record (message_id, label, confidence)
            
        Returns:
            True if stored successfully
        """
        try:
            with self.connection.cursor() as cursor:
                cursor.execute("""
                    INSERT INTO inference_results 
                    (message_id, label, confidence)
                    VALUES (%s, %s, %s)
                """, (
                    message.get("message_id"),
                    message.get("label"),
                    message.get("confidence"),
                ))
                self.connection.commit()
                logger.info(f"Stored result message_id={message.get('message_id')}")
                return True
        except psycopg2.Error as e:
            logger.error(f"Failed to store result: {e}")
            self.connection.rollback()
            return False
    
    def store_image(self, message: Dict[str, Any], processed: Dict[str, Any]) -> bool:
        """
        Store the original image bytes, transmission measurements, and processing output.
        
        Args:
            message: image record with original body and parsed transmission metadata
            processed: processed data from processor, including PNG-encoded "png_bytes"
            
        Returns:
            True if stored successfully
        """
        try:
            with self.connection.cursor() as cursor:
                image_data = message.get("body", b"")
                metadata = message.get("metadata", {})
                processed_data = {k: v for k, v in processed.items() if k != "png_bytes"}
                processed_data["transmission_metadata"] = metadata
                cursor.execute("""
                    INSERT INTO raw_images 
                    (message_id, width, height, pixel_format, image_data, processed_data,
                     image_type, image_size_bytes, transfer_duration_ms, sender_elapsed_ms,
                     jpeg_quality, compression_ratio, raw_size_bytes,
                     data_retries, data_ack_timeouts, ack_timeout_ms, expected_retry_delay_ms)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    message.get("message_id"),
                    message.get("width"),
                    message.get("height"),
                    message.get("pixel_format"),
                    psycopg2.Binary(image_data),
                    json.dumps(processed_data),
                    message.get("image_type", metadata.get("image_type", "RAW")),
                    metadata.get("image_size_bytes", len(image_data)),
                    metadata.get("transfer_duration_ms"),
                    metadata.get("sender_elapsed_ms"),
                    message.get("jpeg_quality", metadata.get("jpeg_quality")),
                    metadata.get("compression_ratio"),
                    metadata.get("raw_size_bytes"),
                    metadata.get("data_retries"),
                    metadata.get("data_ack_timeouts"),
                    metadata.get("ack_timeout_ms"),
                    metadata.get("expected_retry_delay_ms"),
                ))
                self.connection.commit()
                logger.info(f"Stored image message_id={message.get('message_id')}")
                return True
        except psycopg2.Error as e:
            logger.error(f"Failed to store image: {e}")
            self.connection.rollback()
            return False
    
    def log_error(self, message: Any, error_type: str) -> bool:
        """
        Log an error with the original record.
        
        Args:
            message: Original record (dict or string)
            error_type: Type/description of error
            
        Returns:
            True if logged successfully
        """
        try:
            with self.connection.cursor() as cursor:
                error_details = _safe_error_details(message)
                
                cursor.execute("""
                    INSERT INTO error_log 
                    (error_type, error_details)
                    VALUES (%s, %s)
                """, (
                    error_type,
                    error_details,
                ))
                self.connection.commit()
                logger.warning(f"Logged error: {error_type} - {error_details[:50]}...")
                return True
        except psycopg2.Error as e:
            logger.error(f"Failed to log error: {e}")
            self.connection.rollback()
            return False
    
    def get_message_count(self) -> int:
        """Get total number of stored results and images."""
        try:
            with self.connection.cursor() as cursor:
                cursor.execute("""
                    SELECT (SELECT COUNT(*) FROM inference_results) +
                           (SELECT COUNT(*) FROM raw_images)
                """)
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
    """Get or create the global storage instance, configured from DB_* environment variables."""
    global _storage
    if _storage is None:
        import os
        _storage = PostgreSQLStorage(
            host=os.getenv("DB_HOST", "localhost"),
            port=int(os.getenv("DB_PORT", "5432")),
            dbname=os.getenv("DB_NAME", "edge_db"),
            user=os.getenv("DB_USER", "edge_user"),
            password=os.getenv("DB_PASSWORD", "edge_password"),
        )
        _storage.connect()
    return _storage


def store_result(message: Dict[str, Any]) -> bool:
    """Convenience function to store an inference result."""
    return get_storage().store_result(message)


def store_image(message: Dict[str, Any], processed: Dict[str, Any]) -> bool:
    """Convenience function to store a raw image."""
    return get_storage().store_image(message, processed)


def log_error(message: Any, error_type: str) -> bool:
    """Convenience function to log error."""
    return get_storage().log_error(message, error_type)
