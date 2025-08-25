"""
FastAPI service for document upload and processing.
"""

import tempfile
import uuid
from pathlib import Path
from typing import List, Optional, Dict, Any

from fastapi import FastAPI, File, UploadFile, HTTPException, Depends, Query, status
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
import aiofiles

from app.config import config
from app.logging_config import app_logger
from app.database import db_client
from app.services.document_service import document_service


# Initialize FastAPI app
app = FastAPI(
    title=config.api_title,
    description=config.api_description,
    version=config.api_version,
    docs_url="/docs",
    redoc_url="/redoc"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure this for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Supported file extensions
SUPPORTED_EXTENSIONS = {'.pdf', '.docx', '.doc', '.txt', '.text', '.md', '.odt', '.pptx'}


@app.on_event("startup")
async def startup_event():
    """Initialize the application on startup."""
    app_logger.info("Starting Document Processing API")
    
    # Initialize CouchDB database
    db_initialized = await db_client.initialize_database()
    if not db_initialized:
        app_logger.warning("Failed to initialize CouchDB database")
    
    app_logger.info("API startup complete")


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    app_logger.info("Shutting down Document Processing API")


def validate_file_type(filename: str) -> bool:
    """Validate if file type is supported."""
    return Path(filename).suffix.lower() in SUPPORTED_EXTENSIONS


def validate_file_size(file_size: int) -> bool:
    """Validate if file size is within limits."""
    max_size_bytes = config.max_file_size_mb * 1024 * 1024
    return file_size <= max_size_bytes


@app.post("/upload", 
          summary="Upload and process document",
          description="Upload a document file for automatic processing and chunking",
          response_description="Processing results with document ID and metadata")
async def upload_document(
    file: UploadFile = File(..., description="Document file to process"),
    document_id: Optional[str] = Query(None, description="Optional custom document ID"),
    force_tool: Optional[str] = Query(None, description="Force specific extraction tool (pymupdf, pdfplumber)")
) -> Dict[str, Any]:
    """
    Upload and process a document file.
    
    Supported formats: PDF, DOCX, DOC, TXT, MD, ODT, PPTX
    """
    
    # Validate file type
    if not validate_file_type(file.filename):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type. Supported types: {', '.join(SUPPORTED_EXTENSIONS)}"
        )
    
    # Validate file size
    if not validate_file_size(file.size):
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File too large. Maximum size: {config.max_file_size_mb}MB"
        )
    
    # Generate document ID if not provided
    if not document_id:
        document_id = str(uuid.uuid4())
    
    app_logger.info(f"Processing upload: {file.filename} (ID: {document_id})")
    
    # Save uploaded file temporarily
    temp_file_path = None
    try:
        # Create temporary file
        with tempfile.NamedTemporaryFile(delete=False, suffix=Path(file.filename).suffix) as temp_file:
            temp_file_path = Path(temp_file.name)
            
            # Write uploaded content to temp file
            content = await file.read()
            temp_file.write(content)
        
        # Prepare extraction options
        extraction_options = {}
        if force_tool:
            extraction_options["force_tool"] = force_tool
        
        # Process the document
        result = await document_service.process_uploaded_file(
            temp_file_path,
            file.filename,
            document_id=document_id,
            extraction_options=extraction_options
        )
        
        if result["success"]:
            return {
                "message": "Document processed successfully",
                "document_id": result["document_id"],
                "total_chunks": result["total_chunks"],
                "processing_time": result["processing_time"],
                "storage_path": result["storage_path"]
            }
        else:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Processing failed: {result['error']}"
            )
    
    except HTTPException:
        raise
    except Exception as e:
        app_logger.error(f"Error processing upload: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}"
        )
    
    finally:
        # Clean up temp file
        if temp_file_path and temp_file_path.exists():
            try:
                temp_file_path.unlink()
            except Exception as e:
                app_logger.warning(f"Failed to clean up temp file: {e}")


@app.get("/documents",
         summary="List processed documents",
         description="Get a list of all processed documents with metadata")
async def list_documents(
    limit: int = Query(100, ge=1, le=1000, description="Number of documents to return"),
    skip: int = Query(0, ge=0, description="Number of documents to skip")
) -> Dict[str, Any]:
    """List processed documents with pagination."""
    
    try:
        documents = await document_service.list_documents(limit=limit, skip=skip)
        return {
            "documents": documents,
            "count": len(documents),
            "limit": limit,
            "skip": skip
        }
    except Exception as e:
        app_logger.error(f"Error listing documents: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve documents: {str(e)}"
        )


@app.get("/documents/{document_id}",
         summary="Get document metadata",
         description="Retrieve metadata for a specific document")
async def get_document(document_id: str) -> Dict[str, Any]:
    """Get metadata for a specific document."""
    
    try:
        metadata = await db_client.get_document_metadata(document_id)
        if not metadata:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document not found"
            )
        
        return metadata
    
    except HTTPException:
        raise
    except Exception as e:
        app_logger.error(f"Error retrieving document {document_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve document: {str(e)}"
        )


@app.get("/documents/{document_id}/chunks",
         summary="Get document chunks",
         description="Retrieve processed chunks for a specific document")
async def get_document_chunks(document_id: str) -> Dict[str, Any]:
    """Get processed chunks for a specific document."""
    
    try:
        chunks_data = await document_service.get_document_chunks(document_id)
        if not chunks_data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document chunks not found"
            )
        
        return chunks_data
    
    except HTTPException:
        raise
    except Exception as e:
        app_logger.error(f"Error retrieving chunks for document {document_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve chunks: {str(e)}"
        )


@app.get("/documents/{document_id}/download",
         summary="Download document chunks as JSON",
         description="Download the processed chunks as a JSON file")
async def download_document_chunks(document_id: str):
    """Download document chunks as JSON file."""
    
    try:
        # Get document metadata to find storage path
        metadata = await db_client.get_document_metadata(document_id)
        if not metadata:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document not found"
            )
        
        storage_path = Path(metadata.get("storage_path"))
        if not storage_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document chunks file not found"
            )
        
        # Return file response
        original_filename = metadata.get("original_filename", "document")
        download_filename = f"{Path(original_filename).stem}_chunks.json"
        
        return FileResponse(
            path=str(storage_path),
            filename=download_filename,
            media_type="application/json"
        )
    
    except HTTPException:
        raise
    except Exception as e:
        app_logger.error(f"Error downloading chunks for document {document_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to download chunks: {str(e)}"
        )


@app.delete("/documents/{document_id}",
            summary="Delete document",
            description="Delete a document and its associated chunks")
async def delete_document(document_id: str) -> Dict[str, str]:
    """Delete a document and its associated data."""
    
    try:
        success = await document_service.delete_document(document_id)
        if not success:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document not found"
            )
        
        return {"message": f"Document {document_id} deleted successfully"}
    
    except HTTPException:
        raise
    except Exception as e:
        app_logger.error(f"Error deleting document {document_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete document: {str(e)}"
        )


@app.get("/statistics",
         summary="Get processing statistics",
         description="Get overall statistics about processed documents")
async def get_statistics() -> Dict[str, Any]:
    """Get processing statistics."""
    
    try:
        stats = await document_service.get_document_statistics()
        return stats
    except Exception as e:
        app_logger.error(f"Error retrieving statistics: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve statistics: {str(e)}"
        )


@app.get("/health",
         summary="Health check",
         description="Check if the API is running and healthy")
async def health_check() -> Dict[str, str]:
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "Document Processing API",
        "version": config.api_version
    }


@app.get("/supported-formats",
         summary="Get supported file formats",
         description="List all supported file formats for upload")
async def get_supported_formats() -> Dict[str, List[str]]:
    """Get list of supported file formats."""
    return {
        "supported_extensions": list(SUPPORTED_EXTENSIONS),
        "max_file_size_mb": config.max_file_size_mb,
        "max_tokens_per_chunk": config.max_tokens_per_chunk,
        "overlap_tokens": config.overlap_tokens
    }


# Error handlers
@app.exception_handler(413)
async def payload_too_large_handler(request, exc):
    return JSONResponse(
        status_code=413,
        content={"detail": f"File too large. Maximum size: {config.max_file_size_mb}MB"}
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "chunks:app",
        host=config.host,
        port=config.port,
        reload=config.debug,
        log_level=config.log_level.lower()
    )
