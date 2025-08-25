#!/usr/bin/env python3
"""
Example script demonstrating how to use the Document Processing API.
"""

import asyncio
import json
from pathlib import Path
import httpx


API_BASE_URL = "http://localhost:8000"


async def upload_document(file_path: str, document_id: str = None) -> dict:
    """Upload a document for processing."""
    
    file_path = Path(file_path)
    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    
    print(f"📄 Uploading: {file_path.name}")
    
    async with httpx.AsyncClient(timeout=300.0) as client:
        # Prepare the file upload
        with open(file_path, "rb") as f:
            files = {"file": (file_path.name, f, "application/octet-stream")}
            params = {}
            if document_id:
                params["document_id"] = document_id
            
            # Upload the file
            response = await client.post(f"{API_BASE_URL}/upload", files=files, params=params)
            
            if response.status_code == 200:
                result = response.json()
                print(f"✅ Upload successful!")
                print(f"   Document ID: {result['document_id']}")
                print(f"   Total chunks: {result['total_chunks']}")
                print(f"   Processing time: {result.get('processing_time', 0):.2f}s")
                return result
            else:
                print(f"❌ Upload failed: {response.status_code}")
                print(f"   Error: {response.text}")
                return None


async def get_document_chunks(document_id: str) -> dict:
    """Get processed chunks for a document."""
    
    print(f"📥 Retrieving chunks for document: {document_id}")
    
    async with httpx.AsyncClient() as client:
        response = await client.get(f"{API_BASE_URL}/documents/{document_id}/chunks")
        
        if response.status_code == 200:
            chunks_data = response.json()
            print(f"✅ Retrieved {chunks_data.get('total_chunks', 0)} chunks")
            return chunks_data
        else:
            print(f"❌ Failed to retrieve chunks: {response.status_code}")
            return None


async def list_documents() -> list:
    """List all processed documents."""
    
    print("📋 Listing all documents...")
    
    async with httpx.AsyncClient() as client:
        response = await client.get(f"{API_BASE_URL}/documents")
        
        if response.status_code == 200:
            result = response.json()
            documents = result.get("documents", [])
            print(f"✅ Found {len(documents)} documents")
            
            for doc in documents[:5]:  # Show first 5
                print(f"   • {doc.get('original_filename')} ({doc.get('document_id')})")
                print(f"     Status: {doc.get('processing_status')}, Chunks: {doc.get('total_chunks', 0)}")
            
            if len(documents) > 5:
                print(f"   ... and {len(documents) - 5} more")
            
            return documents
        else:
            print(f"❌ Failed to list documents: {response.status_code}")
            return []


async def get_statistics() -> dict:
    """Get processing statistics."""
    
    print("📊 Getting statistics...")
    
    async with httpx.AsyncClient() as client:
        response = await client.get(f"{API_BASE_URL}/statistics")
        
        if response.status_code == 200:
            stats = response.json()
            print(f"✅ Statistics:")
            print(f"   Total documents: {stats.get('total_documents', 0)}")
            print(f"   Total chunks: {stats.get('total_chunks', 0)}")
            print(f"   Storage used: {stats.get('storage_used_mb', 0):.1f} MB")
            
            # Show status distribution
            status_dist = stats.get('status_distribution', {})
            if status_dist:
                print("   Status distribution:")
                for status, count in status_dist.items():
                    print(f"     - {status}: {count}")
            
            return stats
        else:
            print(f"❌ Failed to get statistics: {response.status_code}")
            return {}


async def download_chunks(document_id: str, output_path: str = None) -> bool:
    """Download document chunks as JSON file."""
    
    if not output_path:
        output_path = f"{document_id}_chunks.json"
    
    print(f"💾 Downloading chunks to: {output_path}")
    
    async with httpx.AsyncClient() as client:
        response = await client.get(f"{API_BASE_URL}/documents/{document_id}/download")
        
        if response.status_code == 200:
            with open(output_path, "wb") as f:
                f.write(response.content)
            print(f"✅ Downloaded to: {output_path}")
            return True
        else:
            print(f"❌ Failed to download: {response.status_code}")
            return False


async def check_server_health() -> bool:
    """Check if the server is running and healthy."""
    
    print("🏥 Checking server health...")
    
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{API_BASE_URL}/health")
            
            if response.status_code == 200:
                health_data = response.json()
                print(f"✅ Server is healthy!")
                print(f"   Service: {health_data.get('service')}")
                print(f"   Version: {health_data.get('version')}")
                return True
            else:
                print(f"❌ Server health check failed: {response.status_code}")
                return False
    except httpx.ConnectError:
        print("❌ Cannot connect to server. Is it running?")
        return False


async def main():
    """Main example function."""
    
    print("🚀 Document Processing API - Example Usage")
    print("=" * 50)
    
    # Check if server is running
    if not await check_server_health():
        print("\n💡 To start the server, run: python start.py")
        return
    
    # Get current statistics
    await get_statistics()
    
    # List existing documents
    documents = await list_documents()
    
    # If you have a document to test with, uncomment and modify:
    # test_file = "path/to/your/document.pdf"
    # if Path(test_file).exists():
    #     print(f"\n📤 Testing with file: {test_file}")
    #     result = await upload_document(test_file)
    #     
    #     if result:
    #         document_id = result["document_id"]
    #         
    #         # Get the chunks
    #         chunks = await get_document_chunks(document_id)
    #         
    #         # Download the chunks
    #         await download_chunks(document_id)
    
    print("\n✨ Example completed!")
    print("\n💡 API Documentation: http://localhost:8000/docs")


if __name__ == "__main__":
    asyncio.run(main())
