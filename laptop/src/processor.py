"""
Raw Data Processing Pipeline

Processes rawData messages from edge devices before storage.
For PoC: basic validation and pass-through.
For full project: will include AI inference with better models.
"""

import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)


class DataProcessor:
    """Processes raw sensor data from edge devices."""
    
    def __init__(self):
        """Initialize the data processor."""
        logger.info("DataProcessor initialized")
    
    def process_rawdata(self, message: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process a rawData message.
        
        Args:
            message: rawData message with timestamp, bitstring, sizeOfBitstring
            
        Returns:
            Processed data to be stored alongside original message
        """
        try:
            # For PoC: basic validation and metadata extraction
            bitstring = message.get("bitstring", "")
            size = message.get("sizeOfBitstring", 0)
            timestamp = message.get("timestamp", "")
            
            # Validate bitstring
            if not bitstring:
                logger.warning("Empty bitstring in message")
                return {"status": "invalid", "error": "empty bitstring"}
            
            if len(bitstring) > 1024:
                logger.warning(f"bitstring exceeds 1024 bits: {len(bitstring)}")
                return {"status": "invalid", "error": "bitstring too large"}
            
            if len(bitstring) != size:
                logger.warning(f"Size mismatch: {len(bitstring)} != {size}")
                return {"status": "invalid", "error": "size mismatch"}
            
            # For PoC: just add processing metadata
            processed = {
                "status": "processed",
                "original_size": size,
                "bitstring_hash": hash(bitstring),  # Simple hash for PoC
                "processing_time_ms": 0  # Placeholder
            }
            
            logger.info(f"Processed rawData: {timestamp}, size={size}")
            return processed
            
        except Exception as e:
            logger.error(f"Error processing rawData: {e}")
            return {"status": "error", "error": str(e)}


def process_rawdata(message: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convenience function to process a single rawData message.
    
    Args:
        message: rawData message
        
    Returns:
        Processed data
    """
    processor = DataProcessor()
    return processor.process_rawdata(message)
