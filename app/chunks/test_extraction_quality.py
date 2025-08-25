"""
Testing and Validation Framework for Document Extraction Quality

This module provides comprehensive testing capabilities for validating
extraction quality across different document types and extractors.
"""

import json
import logging
import statistics
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Dict, Optional, Tuple, Set
import re
import difflib

from core.extraction_strategy import HybridExtractor, DocumentAnalyzer, ExtractionQuality
from core.chunking_strategy import UniversalChunker


@dataclass
class ExtractionBenchmark:
    """Benchmark results for extraction quality testing."""
    document_name: str
    file_type: str
    extractor_used: str
    extraction_time: float
    quality_score: float
    word_count: int
    chunk_count: int
    text_coverage_ratio: float
    table_detection_accuracy: float
    heading_detection_accuracy: float
    character_accuracy: float
    issues: List[str]


@dataclass
class QualityMetrics:
    """Quality metrics for extraction validation."""
    text_completeness: float  # % of expected text extracted
    structure_preservation: float  # % of structure maintained
    table_accuracy: float  # Table extraction accuracy
    formatting_retention: float  # Formatting preservation
    ocr_accuracy: float  # OCR accuracy for scanned docs
    processing_speed: float  # Pages per second


class QualityValidator:
    """Validates extraction quality using multiple metrics."""
    
    def __init__(self):
        self.logger = logging.getLogger("quality_validator")
    
    def validate_text_completeness(self, extracted_text: str, expected_patterns: List[str]) -> float:
        """
        Validate text completeness by checking for expected patterns.
        
        Args:
            extracted_text: Extracted text content
            expected_patterns: List of regex patterns that should be found
            
        Returns:
            Completeness score (0.0 to 1.0)
        """
        if not expected_patterns:
            return 1.0
        
        found_patterns = 0
        for pattern in expected_patterns:
            if re.search(pattern, extracted_text, re.IGNORECASE):
                found_patterns += 1
        
        return found_patterns / len(expected_patterns)
    
    def validate_structure_preservation(self, extracted_chunks: List[Dict], 
                                      expected_structure: Dict) -> float:
        """
        Validate structure preservation (headings, sections, etc.).
        
        Args:
            extracted_chunks: List of extracted chunks
            expected_structure: Expected document structure
            
        Returns:
            Structure preservation score (0.0 to 1.0)
        """
        if not expected_structure:
            return 1.0
        
        # Check for expected headings
        expected_headings = expected_structure.get('headings', [])
        found_headings = []
        
        for chunk in extracted_chunks:
            heading = chunk.get('heading', '').strip()
            if heading:
                found_headings.append(heading)
        
        if not expected_headings:
            return 1.0
        
        # Calculate heading similarity
        heading_matches = 0
        for expected in expected_headings:
            best_match = max(
                (difflib.SequenceMatcher(None, expected.lower(), found.lower()).ratio() 
                 for found in found_headings),
                default=0
            )
            if best_match > 0.8:  # 80% similarity threshold
                heading_matches += 1
        
        return heading_matches / len(expected_headings)
    
    def validate_table_extraction(self, extraction_result, expected_tables: int = None) -> float:
        """
        Validate table extraction accuracy.
        
        Args:
            extraction_result: Extraction result from hybrid extractor
            expected_tables: Expected number of tables
            
        Returns:
            Table accuracy score (0.0 to 1.0)
        """
        if expected_tables is None:
            return 1.0  # Can't validate without ground truth
        
        tables = getattr(extraction_result, 'tables', None) or []
        extracted_count = len(tables)
        
        if expected_tables == 0:
            return 1.0 if extracted_count == 0 else 0.5
        
        # Simple count-based accuracy for now
        accuracy = min(extracted_count / expected_tables, 1.0)
        
        # Penalize significant over-extraction
        if extracted_count > expected_tables * 1.5:
            accuracy *= 0.8
        
        return accuracy
    
    def calculate_character_accuracy(self, extracted: str, reference: str) -> float:
        """
        Calculate character-level accuracy using edit distance.
        
        Args:
            extracted: Extracted text
            reference: Reference/ground truth text
            
        Returns:
            Character accuracy (0.0 to 1.0)
        """
        if not reference:
            return 1.0
        
        # Use difflib for sequence matching
        matcher = difflib.SequenceMatcher(None, reference, extracted)
        return matcher.ratio()


class DocumentTestSuite:
    """Test suite for document extraction validation."""
    
    def __init__(self, test_documents_dir: Path):
        self.test_documents_dir = test_documents_dir
        self.hybrid_extractor = HybridExtractor()
        self.analyzer = DocumentAnalyzer()
        self.validator = QualityValidator()
        self.logger = logging.getLogger("document_test_suite")
        
        # Load test configurations
        self.test_configs = self._load_test_configurations()
    
    def _load_test_configurations(self) -> Dict:
        """Load test configurations from JSON files."""
        config_file = self.test_documents_dir / "test_config.json"
        if config_file.exists():
            with open(config_file) as f:
                return json.load(f)
        return {}
    
    def run_comprehensive_test(self, document_path: Path) -> ExtractionBenchmark:
        """
        Run comprehensive extraction test on a document.
        
        Args:
            document_path: Path to test document
            
        Returns:
            ExtractionBenchmark with results
        """
        doc_name = document_path.name
        config = self.test_configs.get(doc_name, {})
        
        self.logger.info(f"Testing extraction for {doc_name}")
        
        # Analyze document first
        analysis = self.analyzer.analyze(document_path)
        
        # Perform extraction
        start_time = time.time()
        extraction_result = self.hybrid_extractor.extract(document_path)
        extraction_time = time.time() - start_time
        
        # Initialize benchmark
        benchmark = ExtractionBenchmark(
            document_name=doc_name,
            file_type=document_path.suffix,
            extractor_used=extraction_result.tool_used if extraction_result.success else "failed",
            extraction_time=extraction_time,
            quality_score=0.0,
            word_count=0,
            chunk_count=0,
            text_coverage_ratio=0.0,
            table_detection_accuracy=0.0,
            heading_detection_accuracy=0.0,
            character_accuracy=0.0,
            issues=[]
        )
        
        if not extraction_result.success:
            benchmark.issues.append(f"Extraction failed: {extraction_result.error_message}")
            return benchmark
        
        # Create chunks for detailed analysis
        chunker = UniversalChunker()
        try:
            chunks_result = chunker.process_file(str(document_path))
            chunks = chunks_result.get('chunks', [])
            
            # Calculate basic metrics
            total_text = " ".join(chunk['text'] for chunk in chunks)
            benchmark.word_count = len(total_text.split())
            benchmark.chunk_count = len(chunks)
            
            # Validate against test configuration
            if config:
                # Text completeness
                expected_patterns = config.get('expected_patterns', [])
                benchmark.text_coverage_ratio = self.validator.validate_text_completeness(
                    total_text, expected_patterns
                )
                
                # Structure preservation
                expected_structure = config.get('expected_structure', {})
                benchmark.heading_detection_accuracy = self.validator.validate_structure_preservation(
                    chunks, expected_structure
                )
                
                # Table extraction
                expected_tables = config.get('expected_tables')
                benchmark.table_detection_accuracy = self.validator.validate_table_extraction(
                    extraction_result, expected_tables
                )
                
                # Character accuracy (if reference text provided)
                reference_text = config.get('reference_text', '')
                if reference_text:
                    benchmark.character_accuracy = self.validator.calculate_character_accuracy(
                        total_text, reference_text
                    )
            
            # Calculate overall quality score
            benchmark.quality_score = self._calculate_overall_quality_score(benchmark)
            
        except Exception as e:
            benchmark.issues.append(f"Chunking failed: {str(e)}")
        
        return benchmark
    
    def _calculate_overall_quality_score(self, benchmark: ExtractionBenchmark) -> float:
        """Calculate overall quality score from individual metrics."""
        scores = []
        
        if benchmark.text_coverage_ratio > 0:
            scores.append(benchmark.text_coverage_ratio)
        
        if benchmark.heading_detection_accuracy > 0:
            scores.append(benchmark.heading_detection_accuracy)
        
        if benchmark.table_detection_accuracy > 0:
            scores.append(benchmark.table_detection_accuracy)
        
        if benchmark.character_accuracy > 0:
            scores.append(benchmark.character_accuracy)
        
        # Base quality from extraction success and completeness
        if benchmark.word_count > 100:  # Reasonable text extracted
            scores.append(0.8)
        elif benchmark.word_count > 0:
            scores.append(0.5)
        
        return statistics.mean(scores) if scores else 0.0
    
    def run_extractor_comparison(self, document_path: Path) -> Dict[str, ExtractionBenchmark]:
        """
        Compare different extractors on the same document.
        
        Args:
            document_path: Path to test document
            
        Returns:
            Dictionary mapping extractor names to benchmarks
        """
        results = {}
        
        # Test with different forced tools
        extractors_to_test = ['pymupdf', 'pdfplumber']
        
        for extractor_name in extractors_to_test:
            try:
                # Force specific extractor
                extraction_result = self.hybrid_extractor.extract(
                    document_path, force_tool=extractor_name
                )
                
                if extraction_result.success:
                    # Create a modified benchmark for comparison
                    benchmark = self.run_comprehensive_test(document_path)
                    benchmark.extractor_used = extractor_name
                    results[extractor_name] = benchmark
                    
            except Exception as e:
                self.logger.error(f"Error testing {extractor_name} on {document_path}: {e}")
        
        return results
    
    def run_batch_validation(self, test_set: Optional[List[Path]] = None) -> List[ExtractionBenchmark]:
        """
        Run validation on a batch of test documents.
        
        Args:
            test_set: Optional list of specific documents to test
            
        Returns:
            List of ExtractionBenchmark results
        """
        if test_set is None:
            # Find all test documents
            test_set = []
            for pattern in ['*.pdf', '*.docx', '*.txt']:
                test_set.extend(self.test_documents_dir.glob(pattern))
        
        results = []
        for doc_path in test_set:
            try:
                benchmark = self.run_comprehensive_test(doc_path)
                results.append(benchmark)
                
                self.logger.info(
                    f"{doc_path.name}: Score={benchmark.quality_score:.2f}, "
                    f"Extractor={benchmark.extractor_used}, "
                    f"Time={benchmark.extraction_time:.2f}s"
                )
                
            except Exception as e:
                self.logger.error(f"Failed to test {doc_path}: {e}")
        
        return results
    
    def generate_validation_report(self, benchmarks: List[ExtractionBenchmark]) -> Dict:
        """
        Generate comprehensive validation report.
        
        Args:
            benchmarks: List of extraction benchmarks
            
        Returns:
            Validation report dictionary
        """
        if not benchmarks:
            return {"error": "No benchmarks provided"}
        
        # Calculate aggregate statistics
        quality_scores = [b.quality_score for b in benchmarks if b.quality_score > 0]
        extraction_times = [b.extraction_time for b in benchmarks]
        
        report = {
            "summary": {
                "total_documents": len(benchmarks),
                "successful_extractions": len([b for b in benchmarks if b.quality_score > 0]),
                "average_quality_score": statistics.mean(quality_scores) if quality_scores else 0,
                "median_quality_score": statistics.median(quality_scores) if quality_scores else 0,
                "average_processing_time": statistics.mean(extraction_times),
                "total_processing_time": sum(extraction_times)
            },
            "extractor_performance": self._analyze_extractor_performance(benchmarks),
            "quality_distribution": self._analyze_quality_distribution(benchmarks),
            "common_issues": self._analyze_common_issues(benchmarks),
            "detailed_results": [asdict(b) for b in benchmarks]
        }
        
        return report
    
    def _analyze_extractor_performance(self, benchmarks: List[ExtractionBenchmark]) -> Dict:
        """Analyze performance by extractor type."""
        extractor_stats = {}
        
        for benchmark in benchmarks:
            extractor = benchmark.extractor_used
            if extractor not in extractor_stats:
                extractor_stats[extractor] = {
                    'count': 0,
                    'scores': [],
                    'times': [],
                    'issues': []
                }
            
            stats = extractor_stats[extractor]
            stats['count'] += 1
            stats['scores'].append(benchmark.quality_score)
            stats['times'].append(benchmark.extraction_time)
            stats['issues'].extend(benchmark.issues)
        
        # Calculate summary statistics
        for extractor, stats in extractor_stats.items():
            if stats['scores']:
                stats['avg_score'] = statistics.mean(stats['scores'])
                stats['avg_time'] = statistics.mean(stats['times'])
            else:
                stats['avg_score'] = 0
                stats['avg_time'] = 0
        
        return extractor_stats
    
    def _analyze_quality_distribution(self, benchmarks: List[ExtractionBenchmark]) -> Dict:
        """Analyze distribution of quality scores."""
        scores = [b.quality_score for b in benchmarks]
        
        return {
            "excellent": len([s for s in scores if s >= 0.9]),
            "good": len([s for s in scores if 0.7 <= s < 0.9]),
            "acceptable": len([s for s in scores if 0.5 <= s < 0.7]),
            "poor": len([s for s in scores if 0.2 <= s < 0.5]),
            "failed": len([s for s in scores if s < 0.2])
        }
    
    def _analyze_common_issues(self, benchmarks: List[ExtractionBenchmark]) -> List[Dict]:
        """Analyze common issues across extractions."""
        issue_counts = {}
        
        for benchmark in benchmarks:
            for issue in benchmark.issues:
                # Categorize issues
                if "failed" in issue.lower():
                    category = "extraction_failure"
                elif "table" in issue.lower():
                    category = "table_extraction"
                elif "memory" in issue.lower():
                    category = "memory_issue"
                else:
                    category = "other"
                
                if category not in issue_counts:
                    issue_counts[category] = 0
                issue_counts[category] += 1
        
        return [{"category": cat, "count": count} 
                for cat, count in sorted(issue_counts.items(), 
                                       key=lambda x: x[1], reverse=True)]


# Test configuration creation utility
def create_test_config(document_path: Path, 
                      expected_patterns: List[str] = None,
                      expected_headings: List[str] = None,
                      expected_tables: int = None,
                      reference_text: str = None) -> Dict:
    """
    Create test configuration for a document.
    
    Args:
        document_path: Path to the document
        expected_patterns: Regex patterns expected in the text
        expected_headings: Expected section headings
        expected_tables: Expected number of tables
        reference_text: Reference text for accuracy comparison
        
    Returns:
        Test configuration dictionary
    """
    config = {
        "document": document_path.name,
        "expected_patterns": expected_patterns or [],
        "expected_structure": {
            "headings": expected_headings or []
        },
        "expected_tables": expected_tables,
        "reference_text": reference_text or ""
    }
    
    return config


if __name__ == "__main__":
    import time
    
    # Example usage
    test_dir = Path("test_documents")
    if test_dir.exists():
        suite = DocumentTestSuite(test_dir)
        
        # Run batch validation
        benchmarks = suite.run_batch_validation()
        
        # Generate report
        report = suite.generate_validation_report(benchmarks)
        
        # Save report
        with open("extraction_validation_report.json", "w") as f:
            json.dump(report, f, indent=2)
        
        print("Validation complete! Report saved to extraction_validation_report.json")
