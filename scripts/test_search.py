#!/usr/bin/env python3
"""
Test script for the Call Analyzer search functionality.
This script tests the search API with various queries and verifies the results.
"""

import sys
import json
import time
import logging
import argparse
from typing import List, Dict, Any, Optional
from pathlib import Path
from urllib.parse import urljoin

import requests

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class SearchTester:
    """Test harness for the Call Analyzer search functionality."""
    
    def __init__(self, base_url: str = "http://localhost:8000"):
        """Initialize the search tester with the API base URL."""
        self.base_url = base_url.rstrip('/')
        self.api_url = f"{self.base_url}/api"
        self.session = requests.Session()
        self.session.headers.update({
            'accept': 'application/json',
            'Content-Type': 'application/json'
        })
    
    def search(
        self, 
        query: str, 
        limit: int = 5,
        threshold: float = 0.5,
        include_audio: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Execute a search query against the API."""
        url = f"{self.api_url}/search"
        
        try:
            payload = {
                'query': query,
                'limit': limit,
                'similarity_threshold': threshold,
                'include_audio': include_audio
            }
            
            logger.info(f"Searching for: '{query}'")
            response = self.session.post(url, json=payload, timeout=30)
            response.raise_for_status()
            
            results = response.json()
            logger.info(f"Found {len(results.get('results', []))} results")
            return results
            
        except Exception as e:
            logger.error(f"Search failed: {e}")
            if hasattr(e, 'response') and e.response is not None:
                logger.error(f"Response: {e.response.text}")
            return None
    
    def get_audio_segment(
        self, 
        file_path: str, 
        start_time: float, 
        end_time: float,
        save_path: Optional[str] = None
    ) -> Optional[bytes]:
        """Retrieve an audio segment using the API."""
        url = f"{self.api_url}/audio/segment"
        
        try:
            params = {
                'file_path': file_path,
                'start_time': start_time,
                'end_time': end_time
            }
            
            logger.info(f"Fetching audio segment: {file_path} ({start_time:.2f}s - {end_time:.2f}s)")
            response = self.session.get(url, params=params, timeout=30, stream=True)
            response.raise_for_status()
            
            audio_data = response.content
            
            if save_path:
                with open(save_path, 'wb') as f:
                    f.write(audio_data)
                logger.info(f"Saved audio segment to: {save_path}")
            
            return audio_data
            
        except Exception as e:
            logger.error(f"Failed to get audio segment: {e}")
            if hasattr(e, 'response') and e.response is not None:
                logger.error(f"Response: {e.response.text}")
            return None
    
    def test_search_queries(
        self, 
        queries: List[str], 
        limit: int = 5,
        threshold: float = 0.5
    ) -> Dict[str, Any]:
        """Test multiple search queries and collect results."""
        results = {}
        
        for query in queries:
            logger.info(f"\n{'='*80}")
            logger.info(f"TESTING QUERY: '{query}'")
            logger.info("="*80)
            
            start_time = time.time()
            search_results = self.search(
                query=query,
                limit=limit,
                threshold=threshold
            )
            elapsed = time.time() - start_time
            
            if search_results:
                results[query] = {
                    'success': True,
                    'query_time_seconds': round(elapsed, 3),
                    'result_count': len(search_results.get('results', [])),
                    'results': search_results.get('results', [])
                }
                
                # Print a summary of the results
                print(f"\nResults for: '{query}' ({elapsed:.3f}s)")
                print("-" * 80)
                
                for i, result in enumerate(search_results.get('results', [])[:5], 1):
                    text = result.get('text', '').replace('\n', ' ')[:150]
                    if len(result.get('text', '')) > 150:
                        text += "..."
                    
                    print(f"{i}. [{result.get('speaker', 'Unknown')}] "
                          f"({result.get('start_time', 0):.1f}s - {result.get('end_time', 0):.1f}s) "
                          f"Score: {result.get('score', 0):.3f}")
                    print(f"   {text}\n")
                
                if len(search_results.get('results', [])) > 5:
                    print(f"... and {len(search_results['results']) - 5} more results")
                
                print()
                
                # Optionally download the first audio segment
                if search_results.get('results') and '--download-audio' in sys.argv:
                    first_result = search_results['results'][0]
                    audio_path = first_result.get('file_path')
                    start = first_result.get('start_time', 0)
                    end = first_result.get('end_time', start + 10)
                    
                    if audio_path and start is not None and end is not None:
                        output_file = f"audio_segment_{int(time.time())}.wav"
                        self.get_audio_segment(audio_path, start, end, output_file)
            else:
                results[query] = {
                    'success': False,
                    'error': 'Search failed'
                }
                logger.error(f"Search failed for query: {query}")
        
        return results

def load_test_queries(file_path: str) -> List[str]:
    """Load test queries from a file (one query per line)."""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return [line.strip() for line in f if line.strip() and not line.startswith('#')]
    except Exception as e:
        logger.error(f"Failed to load test queries: {e}")
        return []

def main():
    """Main function to run search tests."""
    parser = argparse.ArgumentParser(description='Test the Call Analyzer search functionality.')
    parser.add_argument('--base-url', type=str, default='http://localhost:8000',
                       help='Base URL of the API (default: http://localhost:8000)')
    parser.add_argument('--limit', type=int, default=5,
                       help='Maximum number of results to return (default: 5)')
    parser.add_argument('--threshold', type=float, default=0.5,
                       help='Similarity threshold (0.0 to 1.0, default: 0.5)')
    parser.add_argument('--queries-file', type=str,
                       help='File containing test queries (one per line)')
    parser.add_argument('--query', type=str, action='append',
                       help='Individual query to test (can be used multiple times)')
    parser.add_argument('--download-audio', action='store_true',
                       help='Download audio segments for the first result of each query')
    
    args = parser.parse_args()
    
    # Collect queries from command line and/or file
    queries = []
    
    if args.query:
        queries.extend(args.query)
    
    if args.queries_file:
        file_queries = load_test_queries(args.queries_file)
        queries.extend(file_queries)
    
    if not queries:
        # Default test queries if none provided
        queries = [
            "customer service issue",
            "technical support request",
            "billing question",
            "product return policy"
        ]
        logger.warning("No queries provided, using default test queries")
    
    # Run the tests
    tester = SearchTester(base_url=args.base_url)
    results = tester.test_search_queries(
        queries=queries,
        limit=args.limit,
        threshold=args.threshold
    )
    
    # Print a summary
    print("\n" + "="*80)
    print("SEARCH TEST SUMMARY")
    print("="*80)
    
    success_count = sum(1 for r in results.values() if r.get('success'))
    total_queries = len(queries)
    
    print(f"\nCompleted {success_count} of {total_queries} queries successfully\n")
    
    for query, result in results.items():
        status = "✓ SUCCESS" if result.get('success') else "✗ FAILED"
        time_taken = f"{result.get('query_time_seconds', 0):.3f}s" if 'query_time_seconds' in result else "N/A"
        result_count = result.get('result_count', 0) if result.get('success') else 0
        
        print(f"{status} - '{query}'")
        print(f"   Time: {time_taken}, Results: {result_count}")
    
    print("\n" + "="*80 + "\n")
    
    return 0 if success_count == total_queries else 1

if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nSearch test interrupted.")
        sys.exit(1)
