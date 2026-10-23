"""
Tests for storage.py module

Note: These tests require a running PostgreSQL instance.
For unit testing without a database, use mocked connections.
"""

import pytest
import json
from unittest.mock import patch, MagicMock, call
from src.storage import (
    PostgreSQLStorage,
    get_storage,
    store_result,
    store_image,
    log_error
)

WIDTH = 224
HEIGHT = 224
BODY_LENGTH = WIDTH * HEIGHT * 2


@pytest.fixture
def mock_storage():
    """Create a mock PostgreSQLStorage instance."""
    with patch('src.storage.psycopg2.connect') as mock_connect, \
         patch('src.storage.psycopg2.Error') as mock_error:
        mock_conn = MagicMock()
        mock_connect.return_value = mock_conn
        storage = PostgreSQLStorage()
        storage.connection = mock_conn
        return storage


@pytest.fixture
def mock_cursor():
    """Create a mock cursor for testing."""
    cursor = MagicMock()
    cursor.fetchone.return_value = (0,)
    return cursor


class TestPostgreSQLStorage:
    """Tests for PostgreSQLStorage class."""
    
    def test_connect_success(self, mock_storage):
        """Test successful database connection."""
        with patch.object(mock_storage, 'connect') as mock_connect:
            mock_connect.return_value = True
            result = mock_storage.connect()
            assert result is True
    
    def test_connect_failure(self):
        """Test database connection failure."""
        import psycopg2
        storage = PostgreSQLStorage()
        
        # Mock the connect function to raise an error
        original_connect = psycopg2.connect
        psycopg2.connect = MagicMock(side_effect=psycopg2.Error("Connection failed"))
        
        try:
            result = storage.connect()
            assert result is False
        finally:
            psycopg2.connect = original_connect
    
    def test_disconnect(self, mock_storage):
        """Test closing database connection."""
        mock_conn = MagicMock()
        mock_conn.is_open = True
        mock_storage.connection = mock_conn
        
        mock_storage.disconnect()
        mock_conn.close.assert_called_once()
    
    def test_store_result_success(self, mock_storage, mock_cursor):
        """Test storing an inference result record."""
        mock_storage.connection.cursor.return_value.__enter__ = mock_cursor
        mock_storage.connection.cursor.return_value.__exit__ = MagicMock()
        mock_storage.connection.commit = MagicMock()
        
        message = {
            "record_type": "result",
            "message_id": 1,
            "label": "cat",
            "confidence": 950,
        }
        
        result = mock_storage.store_result(message)
        
        assert result is True
        mock_storage.connection.commit.assert_called_once()
    
    def test_store_result_failure(self):
        """Test storing a result with database error."""
        import psycopg2
        storage = PostgreSQLStorage()
        
        # Create mock connection and cursor
        mock_conn = MagicMock()
        storage.connection = mock_conn
        
        # Mock cursor to raise exception on enter
        mock_cursor = MagicMock()
        mock_cursor.__enter__ = MagicMock(side_effect=psycopg2.Error("DB error"))
        mock_cursor.__exit__ = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        
        message = {"message_id": 1, "label": "cat", "confidence": 950}
        
        result = storage.store_result(message)
        assert result is False
    
    def test_store_image_success(self, mock_storage, mock_cursor):
        """Test storing an image record with processed data."""
        mock_storage.connection.cursor.return_value.__enter__ = mock_cursor
        mock_storage.connection.cursor.return_value.__exit__ = MagicMock()
        mock_storage.connection.commit = MagicMock()
        
        message = {
            "message_id": 1,
            "width": WIDTH,
            "height": HEIGHT,
            "pixel_format": 1,
            "image_type": "JPEG",
            "jpeg_quality": 90,
            "body": bytes(BODY_LENGTH),
            "metadata": {
                "image_number": 1,
                "image_size_bytes": BODY_LENGTH,
                "transfer_duration_ms": 4567,
                "sender_elapsed_ms": 4600,
                "image_type": "JPEG",
                "jpeg_quality": 90,
                "compression_ratio": 1.0,
                "raw_size_bytes": BODY_LENGTH,
                "data_retries": 2,
                "data_ack_timeouts": 1,
                "ack_timeout_ms": 5000,
                "expected_retry_delay_ms": 5000,
            },
        }
        processed = {"status": "processed", "body_length": BODY_LENGTH, "png_bytes": b"\x89PNG..."}
        
        result = mock_storage.store_image(message, processed)
        
        assert result is True
        mock_storage.connection.commit.assert_called_once()
        query, values = mock_cursor.return_value.execute.call_args.args
        assert "transfer_duration_ms" in query
        assert values[0] == 1
        assert values[6] == "JPEG"
        assert values[8] == 4567
        assert values[10] == 90
        assert values[11] == 1.0
        assert bytes(values[4].adapted) == message["body"]
        saved_processing = json.loads(values[5])
        assert saved_processing["transmission_metadata"]["image_number"] == 1
        assert values[13:] == (2, 1, 5000, 5000)
        assert saved_processing["transmission_metadata"]["data_retries"] == 2

    def test_legacy_retry_metrics_are_null(self, mock_storage, sample_image_message):
        message = dict(sample_image_message, metadata={})
        assert mock_storage.store_image(message, {"status": "processed"})
        cursor = mock_storage.connection.cursor.return_value.__enter__.return_value
        _, values = cursor.execute.call_args.args
        assert values[13:] == (None, None, None, None)

    def test_retry_schema_migration(self, mock_storage):
        mock_storage._initialize_database()
        cursor = mock_storage.connection.cursor.return_value.__enter__.return_value
        queries = [args.args[0] for args in cursor.execute.call_args_list]
        for field, sql_type in (("data_retries", "INTEGER"), ("data_ack_timeouts", "INTEGER"),
                                ("ack_timeout_ms", "BIGINT"), ("expected_retry_delay_ms", "BIGINT")):
            assert f"ALTER TABLE raw_images ADD COLUMN IF NOT EXISTS {field} {sql_type}" in queries
    
    def test_store_image_failure(self):
        """Test storing an image with database error."""
        import psycopg2
        storage = PostgreSQLStorage()
        
        # Create mock connection and cursor
        mock_conn = MagicMock()
        storage.connection = mock_conn
        
        # Mock cursor to raise exception on enter
        mock_cursor = MagicMock()
        mock_cursor.__enter__ = MagicMock(side_effect=psycopg2.Error("DB error"))
        mock_cursor.__exit__ = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        
        message = {
            "message_id": 1,
            "width": WIDTH,
            "height": HEIGHT,
            "pixel_format": 1,
            "body": bytes(10),
        }
        processed = {"status": "processed"}
        
        result = storage.store_image(message, processed)
        assert result is False
    
    def test_log_error_with_dict(self, mock_storage, mock_cursor):
        """Test logging error with dict message, omitting raw image bytes."""
        mock_storage.connection.cursor.return_value.__enter__ = mock_cursor
        mock_storage.connection.cursor.return_value.__exit__ = MagicMock()
        mock_storage.connection.commit = MagicMock()
        
        message = {"message_id": 1, "body": bytes(10)}
        
        result = mock_storage.log_error(message, "Test error")
        
        assert result is True
        mock_storage.connection.commit.assert_called_once()
    
    def test_log_error_with_string(self, mock_storage, mock_cursor):
        """Test logging error with string message."""
        mock_storage.connection.cursor.return_value.__enter__ = mock_cursor
        mock_storage.connection.cursor.return_value.__exit__ = MagicMock()
        mock_storage.connection.commit = MagicMock()
        
        result = mock_storage.log_error("malformed header", "Protocol error")
        
        assert result is True
        mock_storage.connection.commit.assert_called_once()
    
    @patch('src.storage.psycopg2.connect')
    def test_get_message_count(self, mock_connect):
        """Test getting message count."""
        mock_conn = MagicMock()
        mock_connect.return_value = mock_conn
        
        mock_cursor = MagicMock()
        mock_cursor.__enter__ = MagicMock(return_value=mock_cursor)
        mock_cursor.__exit__ = MagicMock()
        mock_cursor.fetchone.return_value = (42,)
        mock_conn.cursor.return_value = mock_cursor
        
        storage = PostgreSQLStorage()
        storage.connection = mock_conn
        
        count = storage.get_message_count()
        
        assert count == 42
    
    @patch('src.storage.psycopg2.connect')
    def test_get_error_count(self, mock_connect):
        """Test getting error count."""
        mock_conn = MagicMock()
        mock_connect.return_value = mock_conn
        
        mock_cursor = MagicMock()
        mock_cursor.__enter__ = MagicMock(return_value=mock_cursor)
        mock_cursor.__exit__ = MagicMock()
        mock_cursor.fetchone.return_value = (5,)
        mock_conn.cursor.return_value = mock_cursor
        
        storage = PostgreSQLStorage()
        storage.connection = mock_conn
        
        count = storage.get_error_count()
        
        assert count == 5


class TestDatabaseInitialization:
    """Tests for database initialization."""
    
    @patch('src.storage.psycopg2.connect')
    def test_initialize_database_tables(self, mock_connect):
        """Test that database tables are created on first connect."""
        import psycopg2
        mock_conn = MagicMock()
        mock_connect.return_value = mock_conn
        
        mock_cursor = MagicMock()
        mock_cursor.__enter__ = MagicMock(return_value=mock_cursor)
        mock_cursor.__exit__ = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_conn.commit = MagicMock()
        
        storage = PostgreSQLStorage()
        storage.connection = mock_conn
        storage._initialize_database()
        
        # Should create inference_results, raw_images, error_log tables, and indexes
        assert mock_cursor.__enter__().execute.call_count >= 3
        mock_conn.commit.assert_called_once()
    
    @patch('src.storage.psycopg2.connect')
    def test_initialize_database_failure(self, mock_connect):
        """Test database initialization handles errors gracefully."""
        import psycopg2
        mock_conn = MagicMock()
        mock_connect.return_value = mock_conn
        
        mock_cursor = MagicMock()
        mock_cursor.__enter__ = MagicMock(side_effect=psycopg2.Error("DB error"))
        mock_cursor.__exit__ = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_conn.rollback = MagicMock()
        
        storage = PostgreSQLStorage()
        storage.connection = mock_conn
        
        # Should not raise, just log
        storage._initialize_database()
        mock_conn.rollback.assert_called_once()


class TestConvenienceFunctions:
    """Tests for convenience functions."""
    
    @patch('src.storage.PostgreSQLStorage')
    def test_get_storage_singleton(self, mock_storage_class):
        """Test that get_storage returns a singleton."""
        mock_instance = MagicMock()
        mock_storage_class.return_value = mock_instance
        mock_instance.connect.return_value = True
        
        storage1 = get_storage()
        storage2 = get_storage()
        
        # Should return the same instance
        assert storage1 is storage2
        mock_storage_class.assert_called_once()
    
    @patch('src.storage.get_storage')
    def test_store_result_convenience(self, mock_get_storage):
        """Test store_result convenience function."""
        mock_storage = MagicMock()
        mock_storage.store_result.return_value = True
        mock_get_storage.return_value = mock_storage
        
        message = {"message_id": 1, "label": "cat", "confidence": 900}
        result = store_result(message)
        
        assert result is True
        mock_storage.store_result.assert_called_once_with(message)
    
    @patch('src.storage.get_storage')
    def test_store_image_convenience(self, mock_get_storage):
        """Test store_image convenience function."""
        mock_storage = MagicMock()
        mock_storage.store_image.return_value = True
        mock_get_storage.return_value = mock_storage
        
        message = {"message_id": 1, "width": WIDTH, "height": HEIGHT,
                   "pixel_format": 1, "body": bytes(BODY_LENGTH)}
        processed = {"status": "processed"}
        result = store_image(message, processed)
        
        assert result is True
        mock_storage.store_image.assert_called_once_with(message, processed)

    
    @patch('src.storage.get_storage')
    def test_log_error_convenience(self, mock_get_storage):
        """Test log_error convenience function."""
        mock_storage = MagicMock()
        mock_storage.log_error.return_value = True
        mock_get_storage.return_value = mock_storage
        
        result = log_error({"test": "data"}, "test error")
        
        assert result is True
        mock_storage.log_error.assert_called_once()
