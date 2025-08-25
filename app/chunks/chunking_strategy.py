import os
import json
import uuid
import re
from typing import List, Dict, Optional, Tuple, Union
from pathlib import Path
from datetime import datetime

# Text extraction libraries
import pdfplumber
from docx import Document as DocxDocument

# Import extraction strategy from local module
from .extraction_strategy import HybridExtractor, ExtractionQuality

# Try to import additional libraries for extensibility
try:
    from odf import text, teletype
    from odf.opendocument import load as load_odf
    ODF_AVAILABLE = True
except ImportError:
    ODF_AVAILABLE = False

try:
    from pptx import Presentation
    PPTX_AVAILABLE = True
except ImportError:
    PPTX_AVAILABLE = False
    
    
#Adding requeriments.txt as comments
"""
pdfplumber
docx
odfpy
python-pptx
"""
    
#Configs
MAX_TOKENS_PER_CHUNK = 350
OVERLAP_TOKENS = 20


class BasePDFChunker:
    """Base chunker class with basic text processing capabilities."""
    
    def __init__(self, max_tokens_per_chunk: int = MAX_TOKENS_PER_CHUNK, overlap_tokens: int = OVERLAP_TOKENS):
        self.max_tokens_per_chunk = max_tokens_per_chunk
        self.overlap_tokens = overlap_tokens
    
    def clean_text(self, text: str) -> str:
        """Clean extracted text."""
        if not text:
            return ""
        
        # Remove excessive whitespace
        text = re.sub(r'\s+', ' ', text)
        # Remove non-printable characters except newlines
        text = re.sub(r'[^\x20-\x7E\n]', '', text)
        return text.strip()
    
    def detect_headings(self, text: str) -> List[Dict]:
        """Detect sections and headings in text."""
        lines = text.split('\n')
        sections = []
        current_section = {"title": "", "content": "", "id": "main", "level": 0}
        
        for line in lines:
            line = line.strip()
            if not line:
                continue
            
            # Simple heading detection (all caps, short lines, or lines ending with colon)
            if (len(line) < 100 and 
                (line.isupper() or 
                 line.endswith(':') or
                 re.match(r'^[\d\.\s]*[A-Z][A-Za-z\s]*$', line))):
                
                # Save current section if it has content
                if current_section["content"].strip():
                    sections.append(current_section.copy())
                
                # Start new section
                current_section = {
                    "title": line,
                    "content": "",
                    "id": f"section_{len(sections)}",
                    "level": 1
                }
            else:
                current_section["content"] += line + "\n"
        
        # Add final section
        if current_section["content"].strip():
            sections.append(current_section)
        
        # If no sections found, create one main section
        if not sections:
            sections.append({
                "title": "Main Content",
                "content": text,
                "id": "main",
                "level": 0
            })
        
        return sections
    
    def create_semantic_chunks(self, content: str, title: str = "", section_id: str = "", level: int = 0) -> List[Dict]:
        """Create semantic chunks from content."""
        if not content.strip():
            return []
        
        # Simple token estimation (rough approximation)
        words = content.split()
        estimated_tokens = len(words) * 1.3  # Rough token estimation
        
        chunks = []
        
        if estimated_tokens <= self.max_tokens_per_chunk:
            # Content fits in one chunk
            chunks.append({
                "content": content,
                "title": title,
                "token_count": int(estimated_tokens),
                "is_empty": False
            })
        else:
            # Split into multiple chunks
            target_words = int(self.max_tokens_per_chunk / 1.3)
            overlap_words = int(self.overlap_tokens / 1.3)
            
            for i in range(0, len(words), target_words - overlap_words):
                chunk_words = words[i:i + target_words]
                if chunk_words:
                    chunk_content = " ".join(chunk_words)
                    chunks.append({
                        "content": chunk_content,
                        "title": title,
                        "token_count": len(chunk_words),
                        "is_empty": False
                    })
        
        return chunks


class UniversalChunker(BasePDFChunker):
    """
    Universal document chunker that handles multiple file formats
    and produces consistent, project-agnostic chunk outputs.
    """
    
    def __init__(self, max_tokens_per_chunk: int = MAX_TOKENS_PER_CHUNK, overlap_tokens: int = OVERLAP_TOKENS):
        """
        Initialize the universal chunker.
        
        Args:
            max_tokens_per_chunk: Maximum tokens per chunk (default: MAX_TOKENS_PER_CHUNK)
            overlap_tokens: Number of overlapping tokens between chunks (default: OVERLAP_TOKENS)
        """
        # Initialize parent PDFChunker without logging
        super().__init__(max_tokens_per_chunk, overlap_tokens)
        
        # Initialize hybrid extractor for PDFs
        self.hybrid_extractor = HybridExtractor()
        
        # Supported file extensions
        self.supported_extensions = {
            '.pdf': self._extract_pdf_hybrid,
            '.docx': self._extract_docx,
            '.doc': self._extract_docx,  # Assuming modern .doc files
            '.txt': self._extract_txt,
            '.text': self._extract_txt,
            '.md': self._extract_txt,  # Markdown as text
        }
        
        # Add optional format support
        if ODF_AVAILABLE:
            self.supported_extensions['.odt'] = self._extract_odt
        
        if PPTX_AVAILABLE:
            self.supported_extensions['.pptx'] = self._extract_pptx
    
    def process_file(self, file_path: str, document_id: Optional[str] = None, 
                     extraction_options: Optional[Dict] = None) -> Dict:
        """
        Process any supported file type and return chunks.
        
        Args:
            file_path: Path to the file to process
            document_id: Optional document ID (will be generated if not provided)
            extraction_options: Optional extraction configuration
                - force_tool: Force specific extraction tool ('pymupdf', 'pdfplumber', etc.)
                - fallback_to_legacy: Use legacy extraction if hybrid fails
                
        Returns:
            Dictionary containing file metadata and chunks
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")
        
        # Generate document ID if not provided
        if not document_id:
            document_id = str(uuid.uuid4())
        
        # Get file info
        file_name = file_path.name
        file_extension = file_path.suffix.lower()
        
        # Check if file type is supported
        if file_extension not in self.supported_extensions:
            raise ValueError(f"Unsupported file type: {file_extension}")
        
        # Store extraction options for PDF processing
        if file_extension == '.pdf':
            self._extraction_options = extraction_options or {}
        
        # Extract text based on file type
        extractor = self.supported_extensions[file_extension]
        pages_data = extractor(file_path)
        
        # Process chunks based on whether we have page-based data
        if isinstance(pages_data, dict):
            # Page-based format (PDF)
            chunks = self._process_paged_content(pages_data, document_id)
        else:
            # Non-paged format (Word, TXT)
            chunks = self._process_unpaged_content(pages_data, document_id)
        
        # Apply sentence-based merging
        chunks = self._merge_chunks_at_sentences(chunks)
        
        # Create output structure
        output = {
            "document_id": document_id,
            "source_file": file_name,
            "file_type": file_extension,
            "created_at": datetime.now().isoformat(),
            "total_chunks": len(chunks),
            "chunks": chunks
        }
        
        # Add extraction metadata if available (for PDFs)
        if hasattr(self, '_extraction_metadata'):
            output["extraction_metadata"] = self._extraction_metadata
        
        return output
    
    def _extract_pdf_hybrid(self, file_path: Path) -> Dict[int, str]:
        """Extract text from PDF using hybrid extraction strategy."""
        options = getattr(self, '_extraction_options', {})
        force_tool = options.get('force_tool')
        fallback_to_legacy = options.get('fallback_to_legacy', True)
        
        try:
            extraction_result = self.hybrid_extractor.extract(file_path, force_tool=force_tool)
            
            # Store extraction metadata for later use
            self._extraction_metadata = {
                "tool_used": extraction_result.tool_used,
                "extraction_time": extraction_result.extraction_time,
                "quality": extraction_result.quality.value,
                "success": extraction_result.success
            }
            
            if not extraction_result.success:
                if fallback_to_legacy:
                    # Fallback to legacy extraction
                    self._extraction_metadata["fallback_used"] = True
                    return self._extract_pdf_legacy(file_path)
                else:
                    raise RuntimeError(f"PDF extraction failed: {extraction_result.error_message}")
            
            # Handle different return formats from different extractors
            if isinstance(extraction_result.text_data, dict):
                # Page-based extraction (PyMuPDF, pdfplumber)
                return extraction_result.text_data
            else:
                # Single text block - convert to page-based format
                # Split into roughly page-sized chunks for consistency
                text = str(extraction_result.text_data)
                pages_data = {}
                words = text.split()
                
                # Rough estimate: 400 words per page
                words_per_page = 400
                for i, start in enumerate(range(0, len(words), words_per_page)):
                    end = min(start + words_per_page, len(words))
                    page_text = " ".join(words[start:end])
                    if page_text.strip():
                        pages_data[i] = page_text
                
                return pages_data
                
        except Exception as e:
            if fallback_to_legacy:
                # Fallback to legacy extraction
                self._extraction_metadata = {
                    "tool_used": "pdfplumber_legacy",
                    "quality": "unknown",
                    "success": True,
                    "fallback_used": True,
                    "hybrid_error": str(e)
                }
                return self._extract_pdf_legacy(file_path)
            else:
                raise RuntimeError(f"PDF extraction failed: {str(e)}")
    
    def _extract_pdf_legacy(self, file_path: Path) -> Dict[int, str]:
        """Legacy PDF extraction using pdfplumber (kept for fallback)."""
        pages_data = {}
        
        with pdfplumber.open(file_path) as pdf:
            for i, page in enumerate(pdf.pages):
                page_text = page.extract_text() or ""
                if page_text.strip():
                    pages_data[i] = page_text
        
        return pages_data
    
    def _extract_docx(self, file_path: Path) -> str:
        """Extract text from Word document."""
        doc = DocxDocument(file_path)
        full_text = []
        
        for paragraph in doc.paragraphs:
            if paragraph.text.strip():
                full_text.append(paragraph.text)
        
        # Also extract text from tables
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    if cell.text.strip():
                        full_text.append(cell.text)
        
        return "\n\n".join(full_text)
    
    def _extract_txt(self, file_path: Path) -> str:
        """Extract text from plain text file."""
        with open(file_path, 'r', encoding='utf-8') as f:
            return f.read()
    
    def _extract_odt(self, file_path: Path) -> str:
        """Extract text from ODT file (if available)."""
        if not ODF_AVAILABLE:
            raise ImportError("odfpy not installed. Install with: pip install odfpy")
        
        doc = load_odf(file_path)
        all_text = []
        
        for element in doc.getElementsByType(text.P):
            paragraph_text = teletype.extractText(element)
            if paragraph_text.strip():
                all_text.append(paragraph_text)
        
        return "\n\n".join(all_text)
    
    def _extract_pptx(self, file_path: Path) -> str:
        """Extract text from PowerPoint file (if available)."""
        if not PPTX_AVAILABLE:
            raise ImportError("python-pptx not installed. Install with: pip install python-pptx")
        
        prs = Presentation(file_path)
        all_text = []
        
        for slide in prs.slides:
            slide_text = []
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text.strip():
                    slide_text.append(shape.text)
            
            if slide_text:
                all_text.append("\n".join(slide_text))
        
        return "\n\n".join(all_text)
    
    def _process_paged_content(self, pages_data: Dict[int, str], document_id: str) -> List[Dict]:
        """Process content that has natural pages (like PDFs)."""
        all_chunks = []
        chunk_index = 0
        
        for page_number in sorted(pages_data.keys()):
            page_text = pages_data[page_number]
            
            # Clean the text
            cleaned_text = self.clean_text(page_text)
            
            # Detect sections and create chunks
            sections = self.detect_headings(cleaned_text)
            
            for section in sections:
                # Skip empty sections
                if not section["content"].strip():
                    continue
                
                # Create semantic chunks for this section
                subchunks = self.create_semantic_chunks(
                    section["content"], 
                    section["title"], 
                    section["id"], 
                    section["level"]
                )
                
                # Process each chunk
                for chunk in subchunks:
                    if chunk.get('is_empty', False) or not chunk.get('content', '').strip():
                        continue
                    
                    all_chunks.append({
                        "document_id": document_id,
                        "chunk_index": chunk_index,
                        "page_number": page_number,
                        "text": chunk["content"],
                        "word_count": len(chunk["content"].split()),
                        "tokens": chunk["token_count"],
                        "heading": chunk.get("title", "")
                    })
                    chunk_index += 1
        
        return all_chunks
    
    def _process_unpaged_content(self, text: str, document_id: str) -> List[Dict]:
        """Process content without natural pages (Word, TXT)."""
        all_chunks = []
        chunk_index = 0
        
        # Clean the text
        cleaned_text = self.clean_text(text)
        
        # Detect sections and create chunks
        sections = self.detect_headings(cleaned_text)
        
        for section in sections:
            # Skip empty sections
            if not section["content"].strip():
                continue
            
            # Create semantic chunks for this section
            subchunks = self.create_semantic_chunks(
                section["content"], 
                section["title"], 
                section["id"], 
                section["level"]
            )
            
            # Process each chunk
            for chunk in subchunks:
                if chunk.get('is_empty', False) or not chunk.get('content', '').strip():
                    continue
                
                # Calculate synthetic page number (4 chunks per page)
                synthetic_page = chunk_index // 4
                
                all_chunks.append({
                    "document_id": document_id,
                    "chunk_index": chunk_index,
                    "page_number": synthetic_page,
                    "text": chunk["content"],
                    "word_count": len(chunk["content"].split()),
                    "tokens": chunk["token_count"],
                    "heading": chunk.get("title", "")
                })
                chunk_index += 1
        
        return all_chunks
    
    def _merge_chunks_at_sentences(self, chunks: List[Dict]) -> List[Dict]:
        """Merge chunks until they end with a sentence boundary."""
        if len(chunks) <= 1:
            return chunks
        
        def ends_with_sentence(text: str) -> bool:
            """Check if text ends with a sentence boundary."""
            if not text:
                return True
            t = text.rstrip()
            if not t:
                return True
            
            # Define sentence ending characters
            closers = '\'""")]}'
            sentence_enders = '.!?…'
            
            i = len(t) - 1
            # Skip trailing whitespace
            while i >= 0 and t[i].isspace():
                i -= 1
            # Skip closing punctuation/brackets/quotes
            while i >= 0 and t[i] in closers:
                i -= 1
            
            return i >= 0 and t[i] in sentence_enders
        
        merged_chunks = []
        i = 0
        
        while i < len(chunks):
            current_chunk = chunks[i].copy()
            merged_text = current_chunk["text"]
            merged_tokens = current_chunk["tokens"]
            merged_words = current_chunk["word_count"]
            
            # Keep merging until we hit a sentence boundary
            j = i
            while not ends_with_sentence(merged_text) and (j + 1) < len(chunks):
                next_chunk = chunks[j + 1]
                merged_text = merged_text + " " + next_chunk["text"]
                merged_tokens += next_chunk["tokens"]
                merged_words += next_chunk["word_count"]
                j += 1
            
            # Update the merged chunk
            current_chunk["text"] = merged_text
            current_chunk["tokens"] = merged_tokens
            current_chunk["word_count"] = merged_words
            
            merged_chunks.append(current_chunk)
            i = j + 1
        
        # Re-index chunks
        for idx, chunk in enumerate(merged_chunks):
            chunk["chunk_index"] = idx
        
        return merged_chunks
    
    def save_to_json(self, output_data: Dict, output_path: str):
        """
        Save chunk data to a JSON file.
        
        Args:
            output_data: Dictionary containing chunks and metadata
            output_path: Path where to save the JSON file
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(output_data, f, indent=2, ensure_ascii=False)
    
    def process_and_save(self, file_path: str, output_path: str = None, 
                        document_id: Optional[str] = None) -> str:
        """
        Process a file and save the results to JSON.
        
        Args:
            file_path: Path to the input file
            output_path: Path for output JSON (defaults to input_filename_chunks.json)
            document_id: Optional document ID
            
        Returns:
            Path to the saved JSON file
        """
        # Process the file
        result = self.process_file(file_path, document_id)
        
        # Determine output path
        if not output_path:
            input_path = Path(file_path)
            output_path = input_path.parent / f"{input_path.stem}_chunks.json"
        
        # Save to JSON
        self.save_to_json(result, output_path)
        
        return str(output_path)


# Convenience function for simple usage
def chunk_document(file_path: str, output_path: str = None, 
                  max_tokens: int = MAX_TOKENS_PER_CHUNK, overlap_tokens: int = OVERLAP_TOKENS,
                  document_id: Optional[str] = None) -> str:
    """
    Chunk any supported document type and save to JSON.
    
    Args:
        file_path: Path to the document
        output_path: Optional output path for JSON
        max_tokens: Maximum tokens per chunk
        overlap_tokens: Overlap between chunks
        document_id: Optional document ID
        
    Returns:
        Path to the saved JSON file
    """
    chunker = UniversalChunker(max_tokens, overlap_tokens)
    return chunker.process_and_save(file_path, output_path, document_id)


if __name__ == "__main__":
    # Example usage
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python chunking_strategy.py <file_path> [output_path]")
        sys.exit(1)
    
    input_file = sys.argv[1]
    output_file = sys.argv[2] if len(sys.argv) > 2 else None
    
    try:
        output_path = chunk_document(input_file, output_file)
        print(f"Successfully chunked document. Output saved to: {output_path}")
    except Exception as e:
        print(f"Error processing document: {e}")
        sys.exit(1)
