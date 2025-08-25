"""
CouchDB integration for document metadata storage.
"""

import json
import uuid
from datetime import datetime
from typing import Dict, Optional, List, Any
import httpx
from loguru import logger
from app.config import config


class CouchDBClient:
    """CouchDB client for document metadata management."""
    
    def __init__(self):
        self.base_url = config.couchdb_url
        self.database = config.couchdb_database
        self.db_url = f"{self.base_url}/{self.database}"
        self.logger = logger
        
    async def initialize_database(self) -> bool:
        """Initialize the CouchDB database if it doesn't exist."""
        try:
            async with httpx.AsyncClient() as client:
                # Check if database exists
                response = await client.head(self.db_url)
                
                if response.status_code == 404:
                    # Create database
                    create_response = await client.put(self.db_url)
                    if create_response.status_code == 201:
                        self.logger.info(f"Created CouchDB database: {self.database}")
                        return True
                    else:
                        self.logger.error(f"Failed to create database: {create_response.text}")
                        return False
                        
                elif response.status_code == 200:
                    self.logger.info(f"CouchDB database exists: {self.database}")
                    return True
                else:
                    self.logger.error(f"Unexpected response checking database: {response.status_code}")
                    return False
                    
        except Exception as e:
            self.logger.error(f"Error initializing CouchDB database: {e}")
            return False
    
    async def store_document_metadata(self, document_data: Dict[str, Any]) -> Optional[str]:
        """
        Store document metadata in CouchDB.
        
        Args:
            document_data: Document metadata and processing results
            
        Returns:
            Document ID if successful, None otherwise
        """
        try:
            # Add metadata
            doc_data = {
                **document_data,
                "_id": document_data.get("document_id", str(uuid.uuid4())),
                "created_at": datetime.now().isoformat(),
                "type": "processed_document"
            }
            
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    self.db_url,
                    json=doc_data,
                    headers={"Content-Type": "application/json"}
                )
                
                if response.status_code == 201:
                    result = response.json()
                    self.logger.info(f"Stored document metadata: {result['id']}")
                    return result["id"]
                else:
                    self.logger.error(f"Failed to store document: {response.text}")
                    return None
                    
        except Exception as e:
            self.logger.error(f"Error storing document metadata: {e}")
            return None
    
    async def get_document_metadata(self, document_id: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve document metadata from CouchDB.
        
        Args:
            document_id: Document ID to retrieve
            
        Returns:
            Document metadata if found, None otherwise
        """
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self.db_url}/{document_id}")
                
                if response.status_code == 200:
                    return response.json()
                elif response.status_code == 404:
                    self.logger.warning(f"Document not found: {document_id}")
                    return None
                else:
                    self.logger.error(f"Error retrieving document: {response.text}")
                    return None
                    
        except Exception as e:
            self.logger.error(f"Error retrieving document metadata: {e}")
            return None
    
    async def list_documents(self, limit: int = 100, skip: int = 0) -> List[Dict[str, Any]]:
        """
        List processed documents with pagination.
        
        Args:
            limit: Number of documents to return
            skip: Number of documents to skip
            
        Returns:
            List of document metadata
        """
        try:
            params = {
                "include_docs": "true",
                "limit": limit,
                "skip": skip
            }
            
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self.db_url}/_all_docs", params=params)
                
                if response.status_code == 200:
                    result = response.json()
                    documents = [row["doc"] for row in result.get("rows", [])]
                    # Filter only processed documents
                    return [doc for doc in documents if doc.get("type") == "processed_document"]
                else:
                    self.logger.error(f"Error listing documents: {response.text}")
                    return []
                    
        except Exception as e:
            self.logger.error(f"Error listing documents: {e}")
            return []
    
    async def delete_document(self, document_id: str) -> bool:
        """
        Delete document metadata from CouchDB.
        
        Args:
            document_id: Document ID to delete
            
        Returns:
            True if successful, False otherwise
        """
        try:
            # First get the document to get its revision
            doc = await self.get_document_metadata(document_id)
            if not doc:
                return False
            
            async with httpx.AsyncClient() as client:
                response = await client.delete(
                    f"{self.db_url}/{document_id}",
                    params={"rev": doc["_rev"]}
                )
                
                if response.status_code == 200:
                    self.logger.info(f"Deleted document: {document_id}")
                    return True
                else:
                    self.logger.error(f"Error deleting document: {response.text}")
                    return False
                    
        except Exception as e:
            self.logger.error(f"Error deleting document: {e}")
            return False
    
    async def update_processing_status(self, document_id: str, status: str, 
                                     additional_data: Optional[Dict] = None) -> bool:
        """
        Update document processing status.
        
        Args:
            document_id: Document ID to update
            status: New processing status
            additional_data: Additional data to add to the document
            
        Returns:
            True if successful, False otherwise
        """
        try:
            # Get current document
            doc = await self.get_document_metadata(document_id)
            if not doc:
                return False
            
            # Update status and timestamp
            doc["processing_status"] = status
            doc["last_updated"] = datetime.now().isoformat()
            
            if additional_data:
                doc.update(additional_data)
            
            async with httpx.AsyncClient() as client:
                response = await client.put(
                    f"{self.db_url}/{document_id}",
                    json=doc,
                    headers={"Content-Type": "application/json"}
                )
                
                if response.status_code == 201:
                    self.logger.info(f"Updated document status: {document_id} -> {status}")
                    return True
                else:
                    self.logger.error(f"Error updating document: {response.text}")
                    return False
                    
        except Exception as e:
            self.logger.error(f"Error updating document status: {e}")
            return False


# Global database client instance
db_client = CouchDBClient()
