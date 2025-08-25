"""
Hybrid PDF Extraction Strategy Module

This module implements a pluggable architecture for document text extraction
with intelligent tool selection and fallback mechanisms.
"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union, Any
import time

# Import extraction libraries
try:
    import fitz  # PyMuPDF
    PYMUPDF_AVAILABLE = True
except ImportError:
    PYMUPDF_AVAILABLE = False

try:
    import pdfplumber
    PDFPLUMBER_AVAILABLE = True
except ImportError:
    PDFPLUMBER_AVAILABLE = False

try:
    import camelot
    CAMELOT_AVAILABLE = True
except ImportError:
    CAMELOT_AVAILABLE = False

try:
    from transformers import NougatProcessor, VisionEncoderDecoderModel
    NOUGAT_AVAILABLE = True
except ImportError:
    NOUGAT_AVAILABLE = False


class DocumentType(Enum):
    """Document type classifications for extraction strategy selection."""
    TEXT_HEAVY = "text_heavy"
    TABLE_HEAVY = "table_heavy" 
    SCANNED = "scanned"
    SCIENTIFIC = "scientific"
    MIXED = "mixed"
    UNKNOWN = "unknown"


class ExtractionQuality(Enum):
    """Quality levels for extraction results."""
    EXCELLENT = "excellent"
    GOOD = "good"
    ACCEPTABLE = "acceptable"
    POOR = "poor"
    FAILED = "failed"


@dataclass
class DocumentAnalysis:
    """Analysis results for document classification."""
    doc_type: DocumentType
    page_count: int
    file_size_mb: float
    avg_text_per_page: float
    image_density: float
    has_tables: bool
    is_scanned: bool
    language: Optional[str] = None
    confidence: float = 0.0


@dataclass
class ExtractionResult:
    """Standardized extraction result format."""
    success: bool
    text_data: Union[Dict[int, str], str]  # Page-based dict or full text
    tables: List[Dict] = None
    metadata: Dict[str, Any] = None
    quality: ExtractionQuality = ExtractionQuality.UNKNOWN
    extraction_time: float = 0.0
    tool_used: str = ""
    error_message: Optional[str] = None


class BaseExtractor(ABC):
    """Abstract base class for all document extractors."""
    
    def __init__(self, name: str):
        self.name = name
        self.logger = logging.getLogger(f"extractor.{name}")
    
    @abstractmethod
    def can_extract(self, file_path: Path, analysis: DocumentAnalysis) -> bool:
        """Check if this extractor can handle the document."""
        pass
    
    @abstractmethod
    def extract(self, file_path: Path, analysis: DocumentAnalysis) -> ExtractionResult:
        """Extract text and metadata from the document."""
        pass
    
    def get_priority(self, analysis: DocumentAnalysis) -> int:
        """Get priority score for this extractor (higher = more preferred)."""
        return 0


class PyMuPDFExtractor(BaseExtractor):
    """Fast, high-accuracy PDF text extraction using PyMuPDF."""
    
    def __init__(self):
        super().__init__("pymupdf")
        self.available = PYMUPDF_AVAILABLE
    
    def can_extract(self, file_path: Path, analysis: DocumentAnalysis) -> bool:
        return (self.available and 
                file_path.suffix.lower() == '.pdf' and
                analysis.doc_type in [DocumentType.TEXT_HEAVY, DocumentType.MIXED])
    
    def get_priority(self, analysis: DocumentAnalysis) -> int:
        """High priority for text-heavy documents."""
        if analysis.doc_type == DocumentType.TEXT_HEAVY:
            return 90
        elif analysis.doc_type == DocumentType.MIXED:
            return 70
        return 30
    
    def extract(self, file_path: Path, analysis: DocumentAnalysis) -> ExtractionResult:
        if not self.available:
            return ExtractionResult(False, "", error_message="PyMuPDF not available")
        
        start_time = time.time()
        pages_data = {}
        
        try:
            doc = fitz.open(file_path)
            
            for page_num in range(len(doc)):
                page = doc[page_num]
                text = page.get_text()
                
                if text.strip():
                    pages_data[page_num] = text
            
            doc.close()
            
            # Quality assessment based on text extraction success
            total_chars = sum(len(text) for text in pages_data.values())
            quality = self._assess_quality(total_chars, len(pages_data), analysis)
            
            return ExtractionResult(
                success=True,
                text_data=pages_data,
                quality=quality,
                extraction_time=time.time() - start_time,
                tool_used=self.name,
                metadata={"total_chars": total_chars, "pages_extracted": len(pages_data)}
            )
            
        except Exception as e:
            return ExtractionResult(
                success=False,
                text_data="",
                quality=ExtractionQuality.FAILED,
                extraction_time=time.time() - start_time,
                tool_used=self.name,
                error_message=str(e)
            )
    
    def _assess_quality(self, total_chars: int, pages_extracted: int, analysis: DocumentAnalysis) -> ExtractionQuality:
        """Assess extraction quality based on various metrics."""
        if total_chars == 0:
            return ExtractionQuality.FAILED
        
        expected_chars = analysis.avg_text_per_page * analysis.page_count
        char_ratio = total_chars / max(expected_chars, 1)
        page_ratio = pages_extracted / max(analysis.page_count, 1)
        
        if char_ratio > 0.9 and page_ratio > 0.9:
            return ExtractionQuality.EXCELLENT
        elif char_ratio > 0.7 and page_ratio > 0.8:
            return ExtractionQuality.GOOD
        elif char_ratio > 0.5:
            return ExtractionQuality.ACCEPTABLE
        else:
            return ExtractionQuality.POOR


class PdfplumberExtractor(BaseExtractor):
    """Layout-aware PDF extraction with excellent table support."""
    
    def __init__(self):
        super().__init__("pdfplumber")
        self.available = PDFPLUMBER_AVAILABLE
    
    def can_extract(self, file_path: Path, analysis: DocumentAnalysis) -> bool:
        return (self.available and 
                file_path.suffix.lower() == '.pdf')
    
    def get_priority(self, analysis: DocumentAnalysis) -> int:
        """High priority for table-heavy and layout-critical documents."""
        if analysis.doc_type == DocumentType.TABLE_HEAVY:
            return 95
        elif analysis.has_tables:
            return 85
        elif analysis.doc_type == DocumentType.MIXED:
            return 60
        return 40
    
    def extract(self, file_path: Path, analysis: DocumentAnalysis) -> ExtractionResult:
        if not self.available:
            return ExtractionResult(False, "", error_message="pdfplumber not available")
        
        start_time = time.time()
        pages_data = {}
        tables_data = []
        
        try:
            with pdfplumber.open(file_path) as pdf:
                for page_num, page in enumerate(pdf.pages):
                    # Extract text
                    text = page.extract_text()
                    if text and text.strip():
                        pages_data[page_num] = text
                    
                    # Extract tables if they exist
                    if analysis.has_tables:
                        tables = page.extract_tables()
                        for table in tables:
                            tables_data.append({
                                "page": page_num,
                                "data": table,
                                "bbox": None  # Could extract bounding box if needed
                            })
            
            total_chars = sum(len(text) for text in pages_data.values())
            quality = self._assess_quality(total_chars, len(pages_data), len(tables_data), analysis)
            
            return ExtractionResult(
                success=True,
                text_data=pages_data,
                tables=tables_data,
                quality=quality,
                extraction_time=time.time() - start_time,
                tool_used=self.name,
                metadata={
                    "total_chars": total_chars, 
                    "pages_extracted": len(pages_data),
                    "tables_extracted": len(tables_data)
                }
            )
            
        except Exception as e:
            return ExtractionResult(
                success=False,
                text_data="",
                quality=ExtractionQuality.FAILED,
                extraction_time=time.time() - start_time,
                tool_used=self.name,
                error_message=str(e)
            )
    
    def _assess_quality(self, total_chars: int, pages_extracted: int, tables_extracted: int, analysis: DocumentAnalysis) -> ExtractionQuality:
        """Assess quality including table extraction success."""
        if total_chars == 0:
            return ExtractionQuality.FAILED
        
        # Factor in table extraction success
        table_success = tables_extracted > 0 if analysis.has_tables else True
        
        expected_chars = analysis.avg_text_per_page * analysis.page_count
        char_ratio = total_chars / max(expected_chars, 1)
        page_ratio = pages_extracted / max(analysis.page_count, 1)
        
        base_quality_score = (char_ratio + page_ratio) / 2
        table_bonus = 0.1 if table_success and analysis.has_tables else 0
        
        final_score = base_quality_score + table_bonus
        
        if final_score > 0.9:
            return ExtractionQuality.EXCELLENT
        elif final_score > 0.7:
            return ExtractionQuality.GOOD
        elif final_score > 0.5:
            return ExtractionQuality.ACCEPTABLE
        else:
            return ExtractionQuality.POOR


class DocumentAnalyzer:
    """Analyzes documents to determine optimal extraction strategy."""
    
    def __init__(self):
        self.logger = logging.getLogger("document_analyzer")
    
    def analyze(self, file_path: Path) -> DocumentAnalysis:
        """Analyze document to determine extraction strategy."""
        
        # Get basic file info
        file_size_mb = file_path.stat().st_size / (1024 * 1024)
        
        # Quick analysis using PyMuPDF if available (fastest)
        if PYMUPDF_AVAILABLE and file_path.suffix.lower() == '.pdf':
            return self._analyze_pdf_with_pymupdf(file_path, file_size_mb)
        else:
            return DocumentAnalysis(
                doc_type=DocumentType.UNKNOWN,
                page_count=1,
                file_size_mb=file_size_mb,
                avg_text_per_page=1000,  # Default estimate
                image_density=0.0,
                has_tables=False,
                is_scanned=False
            )
    
    def _analyze_pdf_with_pymupdf(self, file_path: Path, file_size_mb: float) -> DocumentAnalysis:
        """Fast PDF analysis using PyMuPDF."""
        try:
            doc = fitz.open(file_path)
            page_count = len(doc)
            total_text_chars = 0
            total_images = 0
            has_tables = False
            
            # Sample first few pages for analysis
            sample_pages = min(3, page_count)
            
            for i in range(sample_pages):
                page = doc[i]
                text = page.get_text()
                total_text_chars += len(text)
                
                # Count images
                image_list = page.get_images()
                total_images += len(image_list)
                
                # Simple table detection (look for grid-like patterns)
                if not has_tables:
                    has_tables = self._detect_tables_heuristic(text)
            
            doc.close()
            
            # Calculate metrics
            avg_text_per_page = total_text_chars / sample_pages if sample_pages > 0 else 0
            image_density = total_images / sample_pages if sample_pages > 0 else 0
            is_scanned = avg_text_per_page < 100 and image_density > 0.5  # Heuristic
            
            # Classify document type
            doc_type = self._classify_document_type(avg_text_per_page, image_density, has_tables, is_scanned)
            
            return DocumentAnalysis(
                doc_type=doc_type,
                page_count=page_count,
                file_size_mb=file_size_mb,
                avg_text_per_page=avg_text_per_page,
                image_density=image_density,
                has_tables=has_tables,
                is_scanned=is_scanned,
                confidence=0.8  # PyMuPDF analysis confidence
            )
            
        except Exception as e:
            self.logger.error(f"Error analyzing PDF {file_path}: {e}")
            return DocumentAnalysis(
                doc_type=DocumentType.UNKNOWN,
                page_count=1,
                file_size_mb=file_size_mb,
                avg_text_per_page=1000,
                image_density=0.0,
                has_tables=False,
                is_scanned=False,
                confidence=0.1
            )
    
    def _detect_tables_heuristic(self, text: str) -> bool:
        """Simple heuristic to detect tables in text."""
        lines = text.split('\n')
        table_indicators = 0
        
        for line in lines:
            # Look for patterns that suggest tabular data
            if len(line.split()) > 3:  # Multiple columns
                # Count tab-separated or space-separated columns
                tabs = line.count('\t')
                multiple_spaces = len([x for x in line.split('  ') if x.strip()])
                
                if tabs > 1 or multiple_spaces > 2:
                    table_indicators += 1
        
        # If more than 20% of lines look tabular
        return table_indicators / max(len(lines), 1) > 0.2
    
    def _classify_document_type(self, avg_text: float, image_density: float, has_tables: bool, is_scanned: bool) -> DocumentType:
        """Classify document type based on analysis metrics."""
        if is_scanned:
            return DocumentType.SCANNED
        elif has_tables and avg_text < 2000:
            return DocumentType.TABLE_HEAVY
        elif avg_text > 3000 and not has_tables:
            return DocumentType.TEXT_HEAVY
        elif image_density > 0.3 and has_tables:
            return DocumentType.SCIENTIFIC
        else:
            return DocumentType.MIXED


class HybridExtractor:
    """Main hybrid extraction engine that orchestrates multiple extractors."""
    
    def __init__(self):
        self.analyzer = DocumentAnalyzer()
        self.extractors = [
            PyMuPDFExtractor(),
            PdfplumberExtractor(),
            # Add more extractors here as needed
        ]
        self.logger = logging.getLogger("hybrid_extractor")
    
    def extract(self, file_path: Union[str, Path], force_tool: Optional[str] = None) -> ExtractionResult:
        """
        Extract text using the optimal tool based on document analysis.
        
        Args:
            file_path: Path to the document
            force_tool: Force use of specific tool (for testing)
            
        Returns:
            ExtractionResult with text and metadata
        """
        file_path = Path(file_path)
        
        if not file_path.exists():
            return ExtractionResult(False, "", error_message=f"File not found: {file_path}")
        
        # Analyze document to determine strategy
        analysis = self.analyzer.analyze(file_path)
        self.logger.info(f"Document analysis: {analysis.doc_type.value}, pages: {analysis.page_count}")
        
        # Filter and sort extractors by priority
        if force_tool:
            available_extractors = [ext for ext in self.extractors if ext.name == force_tool]
        else:
            available_extractors = [
                ext for ext in self.extractors 
                if ext.can_extract(file_path, analysis)
            ]
        
        if not available_extractors:
            return ExtractionResult(False, "", error_message="No suitable extractors available")
        
        # Sort by priority (highest first)
        available_extractors.sort(key=lambda x: x.get_priority(analysis), reverse=True)
        
        # Try extractors in order until we get acceptable quality
        last_result = None
        
        for extractor in available_extractors:
            self.logger.info(f"Trying extractor: {extractor.name}")
            result = extractor.extract(file_path, analysis)
            
            if result.success:
                self.logger.info(f"Extraction successful with {extractor.name}, quality: {result.quality.value}")
                
                # If quality is acceptable, return immediately
                if result.quality in [ExtractionQuality.EXCELLENT, ExtractionQuality.GOOD]:
                    return result
                
                # Keep trying if quality is poor, but save this as fallback
                if not last_result or result.quality.value > last_result.quality.value:
                    last_result = result
            else:
                self.logger.warning(f"Extraction failed with {extractor.name}: {result.error_message}")
        
        # Return best available result or failure
        return last_result or ExtractionResult(False, "", error_message="All extractors failed")


# Additional specialized extractors can be added here:
# - CamelotExtractor for advanced table extraction
# - NougatExtractor for ML-based extraction
# - OCRExtractor for scanned documents
# - etc.
