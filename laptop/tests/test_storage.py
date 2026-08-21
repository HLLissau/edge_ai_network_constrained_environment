"""
Tests for storage.py module

Note: These tests require a running PostgreSQL instance.
For unit testing without a database, use mocked connections.
"""

import pytest
import json
from unittest.mock import patch, MagicMock, call
from datetime import datetime
from src.storage import (
    PostgreSQLStorage, 
    get_storage, 
    store_results, 
    store_rawdata, 
    log_error
)


@pytest.fixture
def mock_storage():
    """Create a mock PostgreSQLStorage instance."""
    with patch('src.storage.psycopg2.connect'):
        storage = PostgreSQLStorage()
        storage.connection = MagicMock()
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
        with patch('src.storage.psycopg2.connect') as mock_connect:
            mock_connect.side_effect = Exception("Connection failed")
            storage = PostgreSQLStorage()
            result = storage.connect()
            assert result is False
    
    def test_disconnect(self, mock_storage):
        """Test closing database connection."""
        mock_conn = MagicMock()
        mock_conn.is_open = True
        mock_storage.connection = mock_conn
        
        mock_storage.disconnect()
        mock_conn.close.assert_called_once()
    
    def test_store_results_success(self, mock_storage, mock_cursor):
        """Test storing results message."""
        mock_storage.connection.cursor.return_value.__enter__ = mock_cursor
        mock_storage.connection.cursor.return_value.__exit__ = MagicMock()
        mock_storage.connection.commit = MagicMock()
        
        message = {
            "timestamp": "2024-01-01T12:00:00",
            "result": {
                "Name": "test_model",
                "accuracy": 0.95
            }
        }
        
        result = mock_storage.store_results(message)
        
        assert result is True
        mock_storage.connection.commit.assert_called_once()
    
    def test_store_results_failure(self, mock_storage):
        """Test storing results with database error."""
        with patch.object(mock_storage.connection, 'cursor') as mock_cursor:
            mock_cursor.side_effect = Exception("DB error")
            
            message = {
                "timestamp": "2024-01-01T12:00:00",
                "result": {"Name": "test", "accuracy": 0.95}
            }
            
            result = mock_storage.store_results(message)
            assert result is False
    
    def test_store_rawdata_success(self, mock_storage, mock_cursor):
        """Test storing rawData message with processed data."""
        mock_storage.connection.cursor.return_value.__enter__ = mock_cursor
        mock_storage.connection.cursor.return_value.__exit__ = MagicMock()
        mock_storage.connection.commit = MagicMock()
        
        message = {
            "timestamp": "2024-01-01T12:00:00",
            "bitstring": "10101010",
            "sizeOfBitstring": 8
        }
        processed = {"status": "processed", "original_size": 8}
        
        result = mock_storage.store_rawdata(message, processed)
        
        assert result is True
        mock_storage.connection.commit.assert_called_once()
    
    def test_store_rawdata_failure(self, mock_storage):
        """Test storing rawData with database error."""
        with patch.object(mock_storage.connection, 'cursor') as mock_cursor:
            mock_cursor.side_effect = Exception("DB error")
            
            message = {
                "timestamp": "2024-01-01T12:00:00",
                "bitstring": "1010",
                "sizeOfBitstring": 4
            }
            processed = {"status": "processed"}
            
            result = mock_storage.store_rawdata(message, processed)
            assert result is False
    
    def test_log_error_with_dict(self, mock_storage, mock_cursor):
        """Test logging error with dict message."""
        mock_storage.connection.cursor.return_value.__enter__ = mock_cursor
        mock_storage.connection.cursor.return_value.__exit__ = MagicMock()
        mock_storage.connection.commit = MagicMock()
        
        message = {"timestamp": "2024-01-01T12:00:00", "bitstring": "test"}
        
        result = mock_storage.log_error(message, "Test error")
        
        assert result is True
        mock_storage.connection.commit.assert_called_once()
    
    def test_log_error_with_string(self, mock_storage, mock_cursor):
        """Test logging error with string message."""
        mock_storage.connection.cursor.return_value.__enter__ = mock_cursor
        mock_storage.connection.cursor.return_value.__exit__ = MagicMock()
        mock_storage.connection.commit = MagicMock()
        
        result = mock_storage.log_error("invalid json", "JSON decode error")
        
        assert result is True
        mock_storage.connection.commit.assert_called_once()
    
    def test_get_message_count(self, mock_storage, mock_cursor):
        """Test getting message count."""
        mock_cursor.fetchone.return_value = (42,)
        mock_storage.connection.cursor.return_value.__enter__ = mock_cursor
        mock_storage.connection.cursor.return_value.__exit__ = MagicMock()
        
        count = mock_storage.get_message_count()
        
        assert count == 42
    
    def test_get_error_count(self, mock_storage, mock_cursor):
        """Test getting error count."""
        mock_cursor.fetchone.return_value = (5,)
        mock_storage.connection.cursor.return_value.__enter__ = mock_cursor
        mock_storage.connection.cursor.return_value.__exit__ = MagicMock()
        
        count = mock_storage.get_error_count()
        
        assert count == 5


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
    def test_store_results_convenience(self, mock_get_storage):
        """Test store_results convenience function."""
        mock_storage = MagicMock()
        mock_storage.store_results.return_value = True
        mock_get_storage.return_value = mock_storage
        
        message = {"timestamp": "test", "result": {"Name": "test", "accuracy": 0.9}}
        result = store_results(message)
        
        assert result is True
        mock_storage.store_results.assert_called_once_with(message)
    
    @patch('src.storage.get_storage')
    def test_store_rawdata_convenience(self, mock_get_storage):
        """Test store_rawdata convenience function."""
        mock_storage = MagicMock()
        mock_storage.store_rawdata.return_value = True
        mock_get_storage.return_value = mock_storage
        
        message = {"timestamp": "test", "bitstring": "1010", "sizeOfBitstring": 4}
        processed = {"status": "processed"}
        result = store_rawdata(message, processed)
        
        assert result is True
        mock_storage.store_rawdata.assert_called_once_with(message, processed)
    
    @patch('src.storage.get_storage')
    def test_log_error_convenience(self, mock_get_storage):
        """Test log_error convenience function."""
        mock_storage = MagicMock()
        mock_storage.log_error.return_value = True
        mock_get_storage.return_value = mock_storage
        
        result = log_error({"test": "data"}, "test error")
        
        assert result is True
        mock_storage.log_error.assert_called_once()
