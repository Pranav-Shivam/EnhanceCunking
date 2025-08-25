"""
Batch Processing and Scalability Optimizations for Document Chunking

This module provides scalable batch processing capabilities for large-scale
document chunking operations with memory management and parallel processing.
"""

import asyncio
import concurrent.futures
import logging
import multiprocessing
import os
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import List, Dict, Optional, Callable, Iterator
import psutil

from .chunking_strategy import UniversalChunker


@dataclass
class ProcessingStats:
    """Statistics for batch processing operations."""
    total_files: int = 0
    processed_files: int = 0
    failed_files: int = 0
    total_chunks: int = 0
    total_processing_time: float = 0.0
    avg_time_per_file: float = 0.0
    memory_peak_mb: float = 0.0
    errors: List[Dict] = None
    
    def __post_init__(self):
        if self.errors is None:
            self.errors = []


class MemoryMonitor:
    """Monitor memory usage during batch processing."""
    
    def __init__(self, threshold_mb: float = 1024):
        self.threshold_mb = threshold_mb
        self.peak_usage = 0.0
        
    def check_memory(self) -> float:
        """Check current memory usage in MB."""
        process = psutil.Process()
        memory_mb = process.memory_info().rss / (1024 * 1024)
        self.peak_usage = max(self.peak_usage, memory_mb)
        return memory_mb
    
    def should_pause(self) -> bool:
        """Check if processing should pause due to memory pressure."""
        return self.check_memory() > self.threshold_mb


class BatchProcessor:
    """Scalable batch processor for document chunking."""
    
    def __init__(self, 
                 max_workers: Optional[int] = None,
                 memory_limit_mb: float = 2048,
                 chunk_batch_size: int = 100,
                 use_multiprocessing: bool = True):
        """
        Initialize batch processor.
        
        Args:
            max_workers: Maximum number of worker processes/threads
            memory_limit_mb: Memory limit before pausing processing
            chunk_batch_size: Number of files to process in each batch
            use_multiprocessing: Use multiprocessing vs threading
        """
        self.max_workers = max_workers or min(multiprocessing.cpu_count(), 8)
        self.memory_monitor = MemoryMonitor(memory_limit_mb)
        self.chunk_batch_size = chunk_batch_size
        self.use_multiprocessing = use_multiprocessing
        self.logger = logging.getLogger("batch_processor")
        
        # Create chunker instance for single-threaded operations
        self.chunker = UniversalChunker()
    
    def process_files_batch(self, 
                           file_paths: List[Path],
                           output_directory: Optional[Path] = None,
                           progress_callback: Optional[Callable] = None) -> ProcessingStats:
        """
        Process a batch of files with parallel processing.
        
        Args:
            file_paths: List of file paths to process
            output_directory: Directory for output files
            progress_callback: Optional callback for progress updates
            
        Returns:
            ProcessingStats with processing results
        """
        start_time = time.time()
        stats = ProcessingStats(total_files=len(file_paths))
        
        if self.use_multiprocessing:
            return self._process_with_multiprocessing(file_paths, output_directory, 
                                                    progress_callback, stats, start_time)
        else:
            return self._process_with_threading(file_paths, output_directory,
                                              progress_callback, stats, start_time)
    
    def _process_with_multiprocessing(self, file_paths: List[Path], 
                                    output_directory: Optional[Path],
                                    progress_callback: Optional[Callable],
                                    stats: ProcessingStats, 
                                    start_time: float) -> ProcessingStats:
        """Process files using multiprocessing for CPU-bound tasks."""
        
        # Split files into chunks to manage memory
        file_chunks = [file_paths[i:i + self.chunk_batch_size] 
                      for i in range(0, len(file_paths), self.chunk_batch_size)]
        
        with ProcessPoolExecutor(max_workers=self.max_workers) as executor:
            for chunk in file_chunks:
                # Check memory before processing next chunk
                if self.memory_monitor.should_pause():
                    self.logger.warning("Pausing due to memory pressure")
                    time.sleep(5)  # Brief pause to allow garbage collection
                
                # Submit chunk for processing
                futures = []
                for file_path in chunk:
                    output_path = None
                    if output_directory:
                        output_path = output_directory / f"{file_path.stem}_chunks.json"
                    
                    future = executor.submit(
                        _process_single_file_worker, 
                        str(file_path), 
                        str(output_path) if output_path else None
                    )
                    futures.append((future, file_path))
                
                # Collect results
                for future, file_path in futures:
                    try:
                        result = future.result(timeout=300)  # 5 minute timeout
                        if result['success']:
                            stats.processed_files += 1
                            stats.total_chunks += result.get('chunk_count', 0)
                        else:
                            stats.failed_files += 1
                            stats.errors.append({
                                'file': str(file_path),
                                'error': result.get('error', 'Unknown error')
                            })
                    except Exception as e:
                        stats.failed_files += 1
                        stats.errors.append({
                            'file': str(file_path),
                            'error': str(e)
                        })
                    
                    # Update progress
                    if progress_callback:
                        progress_callback(stats.processed_files + stats.failed_files, stats.total_files)
        
        # Calculate final stats
        total_time = time.time() - start_time
        stats.total_processing_time = total_time
        stats.avg_time_per_file = total_time / max(stats.total_files, 1)
        stats.memory_peak_mb = self.memory_monitor.peak_usage
        
        return stats
    
    def _process_with_threading(self, file_paths: List[Path],
                              output_directory: Optional[Path],
                              progress_callback: Optional[Callable],
                              stats: ProcessingStats,
                              start_time: float) -> ProcessingStats:
        """Process files using threading for I/O-bound tasks."""
        
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = []
            
            for file_path in file_paths:
                output_path = None
                if output_directory:
                    output_path = output_directory / f"{file_path.stem}_chunks.json"
                
                future = executor.submit(
                    self._process_single_file,
                    file_path,
                    output_path
                )
                futures.append((future, file_path))
            
            # Collect results
            for future, file_path in futures:
                try:
                    result = future.result(timeout=300)
                    if result['success']:
                        stats.processed_files += 1
                        stats.total_chunks += result.get('chunk_count', 0)
                    else:
                        stats.failed_files += 1
                        stats.errors.append({
                            'file': str(file_path),
                            'error': result.get('error', 'Unknown error')
                        })
                except Exception as e:
                    stats.failed_files += 1
                    stats.errors.append({
                        'file': str(file_path),
                        'error': str(e)
                    })
                
                # Update progress
                if progress_callback:
                    progress_callback(stats.processed_files + stats.failed_files, stats.total_files)
        
        # Calculate final stats
        total_time = time.time() - start_time
        stats.total_processing_time = total_time
        stats.avg_time_per_file = total_time / max(stats.total_files, 1)
        stats.memory_peak_mb = self.memory_monitor.peak_usage
        
        return stats
    
    def _process_single_file(self, file_path: Path, output_path: Optional[Path]) -> Dict:
        """Process a single file (used in threading mode)."""
        try:
            result = self.chunker.process_file(str(file_path))
            
            if output_path:
                self.chunker.save_to_json(result, str(output_path))
            
            return {
                'success': True,
                'chunk_count': result.get('total_chunks', 0),
                'file_path': str(file_path)
            }
            
        except Exception as e:
            self.logger.error(f"Error processing {file_path}: {e}")
            return {
                'success': False,
                'error': str(e),
                'file_path': str(file_path)
            }
    
    def process_directory(self, 
                         directory: Path,
                         output_directory: Optional[Path] = None,
                         file_patterns: List[str] = None,
                         recursive: bool = True,
                         progress_callback: Optional[Callable] = None) -> ProcessingStats:
        """
        Process all supported files in a directory.
        
        Args:
            directory: Source directory
            output_directory: Output directory for chunks
            file_patterns: File patterns to match (e.g., ['*.pdf', '*.docx'])
            recursive: Process subdirectories recursively
            progress_callback: Progress update callback
            
        Returns:
            ProcessingStats with results
        """
        if not file_patterns:
            file_patterns = ['*.pdf', '*.docx', '*.doc', '*.txt', '*.md']
        
        # Find all matching files
        files = []
        for pattern in file_patterns:
            if recursive:
                files.extend(directory.rglob(pattern))
            else:
                files.extend(directory.glob(pattern))
        
        self.logger.info(f"Found {len(files)} files to process in {directory}")
        
        if output_directory:
            output_directory.mkdir(parents=True, exist_ok=True)
        
        return self.process_files_batch(files, output_directory, progress_callback)


def _process_single_file_worker(file_path_str: str, output_path_str: Optional[str]) -> Dict:
    """
    Worker function for multiprocessing (must be at module level).
    
    Args:
        file_path_str: File path as string
        output_path_str: Output path as string or None
        
    Returns:
        Dictionary with processing results
    """
    try:
        # Create new chunker instance in worker process
        chunker = UniversalChunker()
        result = chunker.process_file(file_path_str)
        
        if output_path_str:
            chunker.save_to_json(result, output_path_str)
        
        return {
            'success': True,
            'chunk_count': result.get('total_chunks', 0),
            'file_path': file_path_str
        }
        
    except Exception as e:
        return {
            'success': False,
            'error': str(e),
            'file_path': file_path_str
        }


# Streaming processor for very large files
class StreamingProcessor:
    """Process very large documents in streaming fashion to manage memory."""
    
    def __init__(self, chunk_size_mb: int = 10):
        self.chunk_size_mb = chunk_size_mb
        self.chunker = UniversalChunker()
    
    def process_large_pdf(self, file_path: Path, output_callback: Callable) -> None:
        """
        Process large PDF in chunks to avoid memory issues.
        
        Args:
            file_path: Path to large PDF file
            output_callback: Callback to handle each chunk batch
        """
        # This would require more sophisticated PDF handling
        # For now, use regular processing with memory monitoring
        try:
            result = self.chunker.process_file(str(file_path))
            output_callback(result)
        except MemoryError:
            # Implement page-by-page processing here
            self._process_pdf_by_pages(file_path, output_callback)
    
    def _process_pdf_by_pages(self, file_path: Path, output_callback: Callable) -> None:
        """Process PDF page by page for very large files."""
        # This is a placeholder for page-by-page processing
        # Would need to be implemented based on specific requirements
        pass


# Example usage and utility functions
def create_progress_callback(total_files: int) -> Callable:
    """Create a simple progress callback for console output."""
    def callback(processed: int, total: int):
        percentage = (processed / total) * 100
        print(f"\rProgress: {processed}/{total} files ({percentage:.1f}%)", end="", flush=True)
        if processed == total:
            print()  # New line when complete
    return callback


if __name__ == "__main__":
    # Example batch processing
    processor = BatchProcessor(max_workers=4)
    
    # Process a directory
    input_dir = Path("input_documents")
    output_dir = Path("output_chunks")
    
    if input_dir.exists():
        stats = processor.process_directory(
            input_dir,
            output_dir,
            progress_callback=create_progress_callback(0)  # Will be updated with actual count
        )
        
        print(f"Batch processing complete!")
        print(f"Processed: {stats.processed_files} files")
        print(f"Failed: {stats.failed_files} files")
        print(f"Total chunks: {stats.total_chunks}")
        print(f"Processing time: {stats.total_processing_time:.2f}s")
        print(f"Peak memory: {stats.memory_peak_mb:.1f}MB")
