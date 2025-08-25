"""
Configuration module using dataclasses and environment variables.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class AppConfig:
    """Application configuration using dataclasses and environment variables."""
    
    # Server configuration
    host: str = os.getenv("HOST", "0.0.0.0")
    port: int = int(os.getenv("PORT", "8000"))
    debug: bool = os.getenv("DEBUG", "False").lower() == "true"
    
    # Storage configuration
    storage_directory: str = os.getenv("STORAGE_DIRECTORY", "storage")
    upload_directory: str = os.getenv("UPLOAD_DIRECTORY", "uploads")
    max_file_size_mb: int = int(os.getenv("MAX_FILE_SIZE_MB", "100"))
    
    # Processing configuration
    max_tokens_per_chunk: int = int(os.getenv("MAX_TOKENS_PER_CHUNK", "350"))
    overlap_tokens: int = int(os.getenv("OVERLAP_TOKENS", "20"))
    max_workers: int = int(os.getenv("MAX_WORKERS", "4"))
    memory_limit_mb: float = float(os.getenv("MEMORY_LIMIT_MB", "2048"))
    
    # CouchDB configuration
    couchdb_host: str = os.getenv("COUCHDB_HOST", "localhost")
    couchdb_port: int = int(os.getenv("COUCHDB_PORT", "5984"))
    couchdb_database: str = os.getenv("COUCHDB_DATABASE", "documents")
    couchdb_username: str = os.getenv("COUCHDB_USERNAME", "root")
    couchdb_password: str = os.getenv("COUCHDB_PASSWORD", "root")
    
    # Logging configuration
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    log_file: Optional[str] = os.getenv("LOG_FILE", "logs/app.log")
    
    # API configuration
    api_title: str = os.getenv("API_TITLE", "Document Processing API")
    api_description: str = os.getenv("API_DESCRIPTION", "FastAPI service for document upload and chunking")
    api_version: str = os.getenv("API_VERSION", "1.0.0")
    
    def __post_init__(self):
        """Ensure directories exist after initialization."""
        Path(self.storage_directory).mkdir(parents=True, exist_ok=True)
        Path(self.upload_directory).mkdir(parents=True, exist_ok=True)
        
        # Ensure logs directory exists if log_file is specified
        if self.log_file:
            log_path = Path(self.log_file)
            log_path.parent.mkdir(parents=True, exist_ok=True)
    
    @property
    def couchdb_url(self) -> str:
        """Get the complete CouchDB URL."""
        if self.couchdb_username and self.couchdb_password:
            return f"http://{self.couchdb_username}:{self.couchdb_password}@{self.couchdb_host}:{self.couchdb_port}"
        return f"http://{self.couchdb_host}:{self.couchdb_port}"
    
    @property
    def storage_path(self) -> Path:
        """Get storage directory as Path object."""
        return Path(self.storage_directory)
    
    @property
    def upload_path(self) -> Path:
        """Get upload directory as Path object."""
        return Path(self.upload_directory)


# Global configuration instance
config = AppConfig()
