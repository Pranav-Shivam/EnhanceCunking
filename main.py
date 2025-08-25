"""
Main entry point for the Document Processing API.
"""

import uvicorn
from app.config import config
from app.logging_config import app_logger


def main():
    """Main function to run the FastAPI application."""
    app_logger.info("Starting Document Processing API")
    app_logger.info(f"Configuration: Host={config.host}, Port={config.port}, Debug={config.debug}")
    
    # Import the FastAPI app
    from api.chunks.chunks import app
    
    # Run the server
    uvicorn.run(
        app,
        host=config.host,
        port=config.port,
        reload=config.debug,
        log_level=config.log_level.lower(),
        access_log=True,
        server_header=False,  # Security: don't expose server info
        date_header=False    # Security: don't expose date info
    )


if __name__ == "__main__":
    main()
