# Document Processing API

A FastAPI service that automatically processes uploaded documents and stores them as JSON chunks in a designated storage directory with CouchDB metadata storage.

## Features

- **Multi-format Document Support**: PDF, DOCX, DOC, TXT, MD, ODT, PPTX
- **Hybrid PDF Extraction**: Intelligent tool selection (PyMuPDF, pdfplumber) based on document analysis
- **Automatic Chunking**: Smart text chunking with configurable token limits and overlap
- **JSON Storage**: Processed chunks saved as JSON files in the storage directory
- **CouchDB Integration**: Document metadata stored in CouchDB for querying and management
- **Asynchronous Processing**: Non-blocking file upload and processing
- **REST API**: Full CRUD operations with comprehensive endpoints
- **Monitoring & Logging**: Loguru-based logging with rotation and compression
- **Scalable Architecture**: Built for production with memory management and error handling

## Project Structure

```
Enhance_chunking/
├── api/
│   └── chunks/
│       └── chunks.py          # FastAPI service endpoints
├── app/
│   ├── chunks/                # Document processing modules
│   │   ├── chunking_strategy.py
│   │   ├── extraction_strategy.py
│   │   ├── batch_processor.py
│   │   └── test_extraction_quality.py
│   ├── services/              # Business logic services
│   │   └── document_service.py
│   ├── config.py              # Configuration with environment variables
│   ├── database.py            # CouchDB client
│   └── logging_config.py      # Loguru logging setup
├── storage/                   # JSON chunks storage directory
├── logs/                      # Application logs
├── main.py                    # Application entry point
└── requirements.txt           # Python dependencies
```

## Installation

1. **Install Python Dependencies**:
```bash
pip install -r requirements.txt
```

2. **Setup CouchDB** (Optional but recommended):
   - Install CouchDB locally or use a cloud instance
   - Default connection: `http://localhost:5984`
   - Database name: `documents` (auto-created)

3. **Environment Configuration** (Optional):
Create a `.env` file or set environment variables:
```env
HOST=0.0.0.0
PORT=8000
DEBUG=False
STORAGE_DIRECTORY=storage
MAX_FILE_SIZE_MB=100
MAX_TOKENS_PER_CHUNK=350
OVERLAP_TOKENS=20
COUCHDB_HOST=localhost
COUCHDB_PORT=5984
COUCHDB_DATABASE=documents
LOG_LEVEL=INFO
LOG_FILE=logs/app.log
```

## Usage

### Starting the Server

```bash
# Run with Python
python main.py

# Or with uvicorn directly
uvicorn api.chunks.chunks:app --host 0.0.0.0 --port 8000
```

The API will be available at:
- **API**: http://localhost:8000
- **Documentation**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc

### API Endpoints

#### Upload Document
```bash
POST /upload
```
Upload a document for processing:
```bash
curl -X POST "http://localhost:8000/upload" \
  -H "accept: application/json" \
  -H "Content-Type: multipart/form-data" \
  -F "file=@document.pdf"
```

Optional parameters:
- `document_id`: Custom document identifier
- `force_tool`: Force specific extraction tool (`pymupdf`, `pdfplumber`)

#### List Documents
```bash
GET /documents?limit=100&skip=0
```

#### Get Document Metadata
```bash
GET /documents/{document_id}
```

#### Get Document Chunks
```bash
GET /documents/{document_id}/chunks
```

#### Download Chunks as JSON
```bash
GET /documents/{document_id}/download
```

#### Delete Document
```bash
DELETE /documents/{document_id}
```

#### Get Statistics
```bash
GET /statistics
```

#### Health Check
```bash
GET /health
```

#### Supported Formats
```bash
GET /supported-formats
```

## Document Processing Pipeline

1. **Upload**: Document uploaded via REST API
2. **Validation**: File type and size validation
3. **Analysis**: Document type detection and tool selection
4. **Extraction**: Text extraction using optimal tool (PyMuPDF/pdfplumber)
5. **Chunking**: Smart text chunking with semantic boundaries
6. **Storage**: JSON chunks saved to storage directory
7. **Database**: Metadata stored in CouchDB
8. **Cleanup**: Temporary files removed

## Configuration Options

All configuration uses environment variables with sensible defaults:

- **Server**: HOST, PORT, DEBUG
- **Storage**: STORAGE_DIRECTORY, UPLOAD_DIRECTORY, MAX_FILE_SIZE_MB
- **Processing**: MAX_TOKENS_PER_CHUNK, OVERLAP_TOKENS, MAX_WORKERS
- **Database**: COUCHDB_* settings
- **Logging**: LOG_LEVEL, LOG_FILE

## Error Handling

- **File Validation**: Unsupported formats, size limits
- **Processing Errors**: Extraction failures, chunking issues
- **Storage Errors**: Disk space, permissions
- **Database Errors**: CouchDB connection issues
- **Memory Management**: Automatic cleanup and monitoring

## Logging

The service uses Loguru for comprehensive logging:
- **Console Output**: Colored, formatted logs
- **File Rotation**: Automatic rotation at 10MB
- **Compression**: Old logs compressed with ZIP
- **Retention**: 30-day log retention

## Performance & Scalability

- **Async Processing**: Non-blocking I/O operations
- **Memory Management**: Automatic cleanup and monitoring
- **Batch Processing**: Support for bulk document processing
- **Tool Selection**: Optimal extraction tool based on document type
- **Caching**: Processed results cached in storage directory

## Docker Support (Optional)

Create a `Dockerfile`:
```dockerfile
FROM python:3.9-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["python", "main.py"]
```

## Example Usage

```python
import httpx

# Upload a document
async with httpx.AsyncClient() as client:
    with open("document.pdf", "rb") as f:
        response = await client.post(
            "http://localhost:8000/upload",
            files={"file": ("document.pdf", f, "application/pdf")}
        )
    result = response.json()
    document_id = result["document_id"]
    
    # Get processed chunks
    chunks_response = await client.get(f"http://localhost:8000/documents/{document_id}/chunks")
    chunks = chunks_response.json()
```

## Development

- **Testing**: Run `pytest` for automated tests
- **Code Quality**: Uses type hints and comprehensive error handling
- **Documentation**: Full API documentation available at `/docs`
- **Monitoring**: Built-in statistics and health check endpoints

## Requirements

- Python 3.8+
- CouchDB (optional but recommended)
- Supported document formats require additional libraries (see requirements.txt)

## Support

For issues or questions:
1. Check the logs in the `logs/` directory
2. Use the `/health` endpoint for service status
3. Review the API documentation at `/docs`
