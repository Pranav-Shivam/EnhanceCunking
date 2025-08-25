"""
Document processing service that integrates chunking, storage, and database operations.
"""

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Any, List
import aiofiles
from loguru import logger

from app.config import config
from app.database import db_client
from app.chunks.chunking_strategy import UniversalChunker
from app.chunks.batch_processor import BatchProcessor


class DocumentProcessingService:
    """Service for processing documents with chunking and storage."""
    
    def __init__(self):
        self.config = config
        self.db_client = db_client
        self.logger = logger
        
        # Initialize chunker
        self.chunker = UniversalChunker(
            max_tokens_per_chunk=config.max_tokens_per_chunk,
            overlap_tokens=config.overlap_tokens
        )
        
        # Initialize batch processor for concurrent processing
        self.batch_processor = BatchProcessor(
            max_workers=config.max_workers,
            memory_limit_mb=config.memory_limit_mb
        )
    
    async def process_uploaded_file(self, 
                                  file_path: Path, 
                                  original_filename: str,
                                  document_id: Optional[str] = None,
                                  extraction_options: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Process an uploaded file and store results.
        
        Args:
            file_path: Path to the uploaded file
            original_filename: Original filename from upload
            document_id: Optional custom document ID
            extraction_options: Optional extraction configuration
            
        Returns:
            Processing results with metadata
        """
        
        if not document_id:
            document_id = str(uuid.uuid4())
        
        self.logger.info(f"Starting processing for document: {document_id} ({original_filename})")
        
        try:
            # Update status to processing in database
            await self.db_client.update_processing_status(document_id, "processing")
            
            # Process the file using chunker
            processing_result = self.chunker.process_file(
                str(file_path), 
                document_id=document_id,
                extraction_options=extraction_options
            )
            
            # Generate storage paths
            json_filename = f"{document_id}_chunks.json"
            json_storage_path = config.storage_path / json_filename
            
            # Save chunks to JSON file in storage directory
            await self._save_chunks_to_json(processing_result, json_storage_path)
            
            # Prepare document metadata for database
            document_metadata = {
                "document_id": document_id,
                "original_filename": original_filename,
                "file_type": processing_result.get("file_type"),
                "total_chunks": processing_result.get("total_chunks", 0),
                "processing_status": "completed",
                "storage_path": str(json_storage_path),
                "file_size_bytes": file_path.stat().st_size,
                "created_at": processing_result.get("created_at"),
                "extraction_metadata": processing_result.get("extraction_metadata", {})
            }
            
            # Store metadata in CouchDB
            db_doc_id = await self.db_client.store_document_metadata(document_metadata)
            
            # Clean up uploaded file
            try:
                file_path.unlink()
                self.logger.info(f"Cleaned up uploaded file: {file_path}")
            except Exception as e:
                self.logger.warning(f"Failed to clean up uploaded file: {e}")
            
            self.logger.info(f"Successfully processed document: {document_id}")
            
            return {
                "success": True,
                "document_id": document_id,
                "database_id": db_doc_id,
                "total_chunks": processing_result.get("total_chunks", 0),
                "storage_path": str(json_storage_path),
                "processing_time": processing_result.get("extraction_metadata", {}).get("extraction_time", 0),
                "metadata": document_metadata
            }
            
        except Exception as e:
            self.logger.error(f"Error processing document {document_id}: {e}")
            
            # Update status to failed in database
            await self.db_client.update_processing_status(
                document_id, 
                "failed", 
                {"error_message": str(e), "failed_at": datetime.now().isoformat()}
            )
            
            return {
                "success": False,
                "document_id": document_id,
                "error": str(e)
            }
    
    async def _save_chunks_to_json(self, chunks_data: Dict, storage_path: Path) -> None:
        """Save chunks data to JSON file asynchronously."""
        try:
            # Ensure storage directory exists
            storage_path.parent.mkdir(parents=True, exist_ok=True)
            
            # Save to JSON file asynchronously
            async with aiofiles.open(storage_path, 'w', encoding='utf-8') as f:
                await f.write(json.dumps(chunks_data, indent=2, ensure_ascii=False))
            
            self.logger.info(f"Saved chunks to: {storage_path}")
            
        except Exception as e:
            self.logger.error(f"Error saving chunks to JSON: {e}")
            raise
    
    async def get_document_chunks(self, document_id: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve processed chunks for a document.
        
        Args:
            document_id: Document ID to retrieve chunks for
            
        Returns:
            Chunks data if found, None otherwise
        """
        try:
            # Get document metadata from database
            metadata = await self.db_client.get_document_metadata(document_id)
            if not metadata:
                self.logger.warning(f"Document metadata not found: {document_id}")
                return None
            
            # Get storage path
            storage_path = Path(metadata.get("storage_path"))
            if not storage_path.exists():
                self.logger.warning(f"Chunks file not found: {storage_path}")
                return None
            
            # Load chunks data
            async with aiofiles.open(storage_path, 'r', encoding='utf-8') as f:
                content = await f.read()
                chunks_data = json.loads(content)
            
            return chunks_data
            
        except Exception as e:
            self.logger.error(f"Error retrieving document chunks: {e}")
            return None
    
    async def delete_document(self, document_id: str) -> bool:
        """
        Delete a document and its associated files.
        
        Args:
            document_id: Document ID to delete
            
        Returns:
            True if successful, False otherwise
        """
        try:
            # Get document metadata
            metadata = await self.db_client.get_document_metadata(document_id)
            if metadata:
                # Delete storage file
                storage_path = Path(metadata.get("storage_path", ""))
                if storage_path.exists():
                    storage_path.unlink()
                    self.logger.info(f"Deleted storage file: {storage_path}")
            
            # Delete from database
            db_success = await self.db_client.delete_document(document_id)
            
            self.logger.info(f"Deleted document: {document_id}")
            return db_success
            
        except Exception as e:
            self.logger.error(f"Error deleting document: {e}")
            return False
    
    async def list_documents(self, limit: int = 100, skip: int = 0) -> List[Dict[str, Any]]:
        """
        List processed documents.
        
        Args:
            limit: Number of documents to return
            skip: Number of documents to skip
            
        Returns:
            List of document metadata
        """
        try:
            documents = await self.db_client.list_documents(limit=limit, skip=skip)
            
            # Add file existence status
            for doc in documents:
                storage_path = Path(doc.get("storage_path", ""))
                doc["chunks_file_exists"] = storage_path.exists()
            
            return documents
            
        except Exception as e:
            self.logger.error(f"Error listing documents: {e}")
            return []
    
    async def get_document_statistics(self) -> Dict[str, Any]:
        """
        Get processing statistics.
        
        Returns:
            Statistics about processed documents
        """
        try:
            documents = await self.db_client.list_documents(limit=1000)  # Get more for stats
            
            total_documents = len(documents)
            total_chunks = sum(doc.get("total_chunks", 0) for doc in documents)
            
            # Count by status
            status_counts = {}
            file_type_counts = {}
            
            for doc in documents:
                status = doc.get("processing_status", "unknown")
                file_type = doc.get("file_type", "unknown")
                
                status_counts[status] = status_counts.get(status, 0) + 1
                file_type_counts[file_type] = file_type_counts.get(file_type, 0) + 1
            
            return {
                "total_documents": total_documents,
                "total_chunks": total_chunks,
                "status_distribution": status_counts,
                "file_type_distribution": file_type_counts,
                "storage_directory": str(config.storage_path),
                "storage_used_mb": self._calculate_storage_usage()
            }
            
        except Exception as e:
            self.logger.error(f"Error getting statistics: {e}")
            return {}
    
    def _calculate_storage_usage(self) -> float:
        """Calculate storage directory usage in MB."""
        try:
            total_size = 0
            for file_path in config.storage_path.rglob("*"):
                if file_path.is_file():
                    total_size += file_path.stat().st_size
            
            return total_size / (1024 * 1024)  # Convert to MB
            
        except Exception as e:
            self.logger.error(f"Error calculating storage usage: {e}")
            return 0.0


# Global service instance
document_service = DocumentProcessingService()
