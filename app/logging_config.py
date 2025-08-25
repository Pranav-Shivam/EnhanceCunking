"""
Logging configuration using Loguru as per user preferences.
"""

import sys
from loguru import logger
from pathlib import Path
from app.config import config


def setup_logging():
    """Setup Loguru logging with file and console output."""
    
    # Remove default logger
    logger.remove()
    
    # Add console logging
    logger.add(
        sys.stderr,
        level=config.log_level,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
        colorize=True
    )
    
    # Add file logging if specified
    if config.log_file:
        logger.add(
            config.log_file,
            level=config.log_level,
            format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
            rotation="10 MB",  # Rotate when file reaches 10MB
            retention="30 days",  # Keep logs for 30 days
            compression="zip",  # Compress rotated logs
            enqueue=True,  # Make logging thread-safe
        )
    
    # Log configuration
    logger.info("Logging configured successfully")
    logger.info(f"Log level: {config.log_level}")
    if config.log_file:
        logger.info(f"Log file: {config.log_file}")
    
    return logger


# Initialize logging when module is imported
app_logger = setup_logging()
