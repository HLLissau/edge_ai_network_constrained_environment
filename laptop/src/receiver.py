"""
UART Receiver Module

Receives JSON messages from ESP32S3 receiver via UART-over-USB,
validates them, and forwards to processing and storage.
"""

import sys
import os
import serial
import json
import logging
from typing import Dict, Any, Optional

# Handle direct execution vs module import
if __name__ == "__main__" and __package__ is None:
    __package__ = "src"
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from . import processor, storage

# Configure logging
logger = logging.getLogger(__name__)

# Message schemas for validation
RESULTS_SCHEMA = {
    "type": "object",
    "properties": {
        "timestamp": {"type": "string"},
        "result": {
            "type": "object",
            "properties": {
                "Name": {"type": "string"},
                "accuracy": {"type": "number"}
            },
            "required": ["Name", "accuracy"]
        }
    },
    "required": ["timestamp", "result"]
}

RAWDATA_SCHEMA = {
    "type": "object",
    "properties": {
        "timestamp": {"type": "string"},
        "bitstring": {"type": "string"},
        "sizeOfBitstring": {"type": "integer", "maximum": 1024}
    },
    "required": ["timestamp", "bitstring", "sizeOfBitstring"]
}


class UARTReceiver:
    """Handles UART communication with ESP32S3 receiver."""
    
    def __init__(self, port: str = '/dev/ttyUSB0', baudrate: int = 115200):
        """
        Initialize UART receiver.
        
        Args:
            port: Serial port device path
            baudrate: Baud rate for UART communication
        """
        self.port = port
        self.baudrate = baudrate
        self.serial_conn = None
        logger.info(f"UARTReceiver initialized for port {port} at {baudrate} baud")
    
    def connect(self) -> bool:
        """Establish serial connection. Returns True if successful."""
        try:
            self.serial_conn = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                timeout=1
            )
            logger.info(f"Connected to {self.port}")
            return True
        except serial.SerialException as e:
            logger.error(f"Failed to connect to {self.port}: {e}")
            return False
    
    def disconnect(self):
        """Close serial connection."""
        if self.serial_conn and self.serial_conn.is_open:
            self.serial_conn.close()
            logger.info("Serial connection closed")
    
    def receive_message(self) -> Optional[str]:
        """
        Receive a single JSON message from UART.
        Filters out non-JSON lines (debug logs, ANSI color codes).
        Returns raw message string or None if no data.
        """
        if not self.serial_conn or not self.serial_conn.is_open:
            logger.warning("Serial connection not open")
            return None
        
        try:
            # Read line (assuming JSON messages are line-delimited)
            line = self.serial_conn.readline().decode('utf-8').strip()
            if not line:
                return None
            
            # Filter out ANSI color codes from ESP32 logs
            # Remove common ANSI escape sequences
            clean_line = line
            for ansi_code in ['\x1b[0;32m', '\x1b[0m', '\x1b[33m', '\x1b[31m', '\x1b[36m', '\x1b[0;31m']:
                clean_line = clean_line.replace(ansi_code, '')
            
            # Filter out ESP32 debug log lines that aren't JSON
            # ESP32 logs look like: "I (1234) MAIN: Forwarded message: {json}"
            # Extract the JSON part if present
            if 'Forwarded message: ' in clean_line:
                clean_line = clean_line.split('Forwarded message: ')[-1]
            
            # Only return lines that look like JSON (start with '{')
            if clean_line.startswith('{'):
                logger.debug(f"Received JSON message: {clean_line}")
                return clean_line
            else:
                # Log non-JSON lines at debug level (they're ESP32 system logs)
                logger.debug(f"Filtered non-JSON line: {clean_line[:100]}")
                return None
            
            return None
        except Exception as e:
            logger.error(f"Error reading from serial: {e}")
            return None
    
    def process_incoming(self) -> bool:
        """
        Main processing loop: receive, validate, process, store.
        Returns True if message processed successfully.
        """
        raw_msg = self.receive_message()
        if not raw_msg:
            return False
        
        try:
            # Parse JSON
            message = json.loads(raw_msg)
            logger.debug(f"Parsed JSON: {message}")
            
            # Validate message type
            if "result" in message:
                # This is a results message
                if self._validate_message(message, RESULTS_SCHEMA):
                    storage.store_results(message)
                    logger.info(f"Stored results message: {message}")
                    return True
                else:
                    storage.log_error(message, "Invalid results schema")
                    return False
                    
            elif "bitstring" in message:
                # This is a rawData message
                if self._validate_message(message, RAWDATA_SCHEMA):
                    processed = processor.process_rawdata(message)
                    storage.store_rawdata(message, processed)
                    logger.info(f"Processed and stored rawData: {message}")
                    return True
                else:
                    storage.log_error(message, "Invalid rawData schema")
                    return False
            else:
                storage.log_error(message, "Unknown message type")
                return False
                
        except json.JSONDecodeError as e:
            storage.log_error(raw_msg, f"JSON decode error: {e}")
            return False
        except Exception as e:
            storage.log_error(raw_msg, f"Unexpected error: {e}")
            return False
    
    def _validate_message(self, message: Dict[str, Any], schema: Dict[str, Any]) -> bool:
        """
        Validate message against JSON schema.
        For PoC, we'll do basic validation; full schema validation can be added later.
        """
        # Simple validation for PoC
        try:
            # Check required fields based on schema
            if schema.get("required"):
                for field in schema["required"]:
                    if field not in message:
                        logger.warning(f"Missing required field: {field}")
                        return False
            
            # Recursively validate nested objects
            if "properties" in schema:
                for field, field_schema in schema["properties"].items():
                    if field in message:
                        # Check nested required fields
                        if isinstance(field_schema, dict) and field_schema.get("properties"):
                            nested_obj = message.get(field, {})
                            if isinstance(nested_obj, dict):
                                if field_schema.get("required"):
                                    for nested_field in field_schema["required"]:
                                        if nested_field not in nested_obj:
                                            logger.warning(f"Missing nested required field: {field}.{nested_field}")
                                            return False
            
            # Additional type checks for rawData
            if "bitstring" in message:
                bitstring = message.get("bitstring", "")
                size = message.get("sizeOfBitstring", 0)
                if len(bitstring) > 1024:
                    logger.warning(f"bitstring exceeds 1024 bits: {len(bitstring)}")
                    return False
                if len(bitstring) != size:
                    logger.warning(f"bitstring size mismatch: {len(bitstring)} != {size}")
                    return False
            
            return True
        except Exception as e:
            logger.error(f"Validation error: {e}")
            return False


def main():
    """Main entry point for UART receiver."""
    import os
    from dotenv import load_dotenv
    
    load_dotenv()
    
    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    port = os.getenv('SERIAL_PORT', '/dev/ttyUSB0')
    baudrate = int(os.getenv('SERIAL_BAUD', '115200'))
    
    receiver = UARTReceiver(port=port, baudrate=baudrate)
    
    if not receiver.connect():
        logger.error("Failed to connect to serial port. Exiting.")
        return
    
    try:
        logger.info("Starting UART receiver... Press Ctrl+C to stop")
        while True:
            receiver.process_incoming()
    except KeyboardInterrupt:
        logger.info("Shutting down...")
    finally:
        receiver.disconnect()


def create_receiver(port: str = None, baudrate: int = None) -> UARTReceiver:
    """
    Factory function to create a UARTReceiver with environment configuration.
    Useful for testing and dependency injection.
    
    Args:
        port: Serial port (defaults to SERIAL_PORT env or /dev/ttyUSB0)
        baudrate: Baud rate (defaults to SERIAL_BAUD env or 115200)
    
    Returns:
        Configured UARTReceiver instance
    """
    import os
    from dotenv import load_dotenv
    
    load_dotenv()
    
    if port is None:
        port = os.getenv('SERIAL_PORT', '/dev/ttyUSB0')
    if baudrate is None:
        baudrate = int(os.getenv('SERIAL_BAUD', '115200'))
    
    return UARTReceiver(port=port, baudrate=baudrate)


if __name__ == "__main__":
    main()
