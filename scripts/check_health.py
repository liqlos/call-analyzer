#!/usr/bin/env python3
"""
Health check script for the Call Analyzer system.
Verifies that all required services are running and accessible.
"""

import sys
import time
import json
import logging
import requests
import socket
from typing import Dict, Any, Optional, Tuple
from urllib.parse import urljoin, urlparse

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('health_check.log')
    ]
)
logger = logging.getLogger(__name__)

class HealthChecker:
    """Health check utility for the Call Analyzer system."""
    
    def __init__(self, base_url: str = "http://localhost:8000"):
        """Initialize the health checker with the API base URL."""
        self.base_url = base_url.rstrip('/')
        self.api_url = f"{self.base_url}/api"
        self.session = requests.Session()
        self.session.headers.update({
            'accept': 'application/json',
        })
        self.results = {
            'services': {},
            'overall_status': 'healthy',
            'timestamp': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        }
    
    def check_service(self, name: str, check_func, *args, **kwargs) -> Dict[str, Any]:
        """Run a health check and record the result."""
        logger.info(f"Checking {name}...")
        try:
            start_time = time.time()
            result = check_func(*args, **kwargs)
            elapsed = (time.time() - start_time) * 1000  # Convert to milliseconds
            
            if result.get('status') == 'healthy':
                logger.info(f"✓ {name} is healthy ({elapsed:.2f}ms)")
            else:
                logger.warning(f"⚠️ {name} has issues: {result.get('message', 'Unknown error')}")
            
            result['response_time_ms'] = round(elapsed, 2)
            self.results['services'][name] = result
            
            if result['status'] != 'healthy':
                self.results['overall_status'] = 'degraded'
                
            return result
            
        except Exception as e:
            error_msg = str(e)
            logger.error(f"✗ {name} check failed: {error_msg}")
            
            self.results['services'][name] = {
                'status': 'unhealthy',
                'message': error_msg,
                'response_time_ms': -1
            }
            self.results['overall_status'] = 'unhealthy'
            
            return self.results['services'][name]
    
    def check_api_health(self) -> Dict[str, Any]:
        """Check if the API is responding."""
        try:
            response = self.session.get(f"{self.base_url}/health", timeout=5)
            response.raise_for_status()
            return {
                'status': 'healthy',
                'message': 'API is responding',
                'version': response.json().get('version', 'unknown')
            }
        except Exception as e:
            return {
                'status': 'unhealthy',
                'message': f'API health check failed: {str(e)}'
            }
    
    def check_redis_connection(self) -> Dict[str, Any]:
        """Check if Redis is accessible."""
        try:
            response = self.session.get(f"{self.api_url}/health/redis", timeout=5)
            response.raise_for_status()
            data = response.json()
            
            return {
                'status': 'healthy' if data.get('redis_status') == 'ok' else 'degraded',
                'message': data.get('message', 'Redis check completed'),
                'redis_version': data.get('redis_version')
            }
        except Exception as e:
            return {
                'status': 'unhealthy',
                'message': f'Redis check failed: {str(e)}'
            }
    
    def check_disk_space(self) -> Dict[str, Any]:
        """Check available disk space."""
        try:
            response = self.session.get(f"{self.api_url}/health/disk", timeout=5)
            response.raise_for_status()
            data = response.json()
            
            return {
                'status': 'healthy' if data.get('status') == 'ok' else 'degraded',
                'message': data.get('message', 'Disk check completed'),
                'total_gb': data.get('total_gb'),
                'used_gb': data.get('used_gb'),
                'free_gb': data.get('free_gb'),
                'free_percent': data.get('free_percent')
            }
        except Exception as e:
            return {
                'status': 'degraded',
                'message': f'Disk check failed: {str(e)}'
            }
    
    def check_models_loaded(self) -> Dict[str, Any]:
        """Check if required ML models are loaded."""
        try:
            response = self.session.get(f"{self.api_url}/health/models", timeout=10)
            response.raise_for_status()
            data = response.json()
            
            all_loaded = all(model['loaded'] for model in data.get('models', []))
            
            return {
                'status': 'healthy' if all_loaded else 'degraded',
                'message': 'All models loaded' if all_loaded else 'Some models failed to load',
                'models': data.get('models', [])
            }
        except Exception as e:
            return {
                'status': 'degraded',
                'message': f'Model check failed: {str(e)}'
            }
    
    def check_network_connectivity(self, host: str, port: int) -> Dict[str, Any]:
        """Check network connectivity to a host and port."""
        try:
            start_time = time.time()
            
            # Parse the host from URL if needed
            parsed = urlparse(host)
            hostname = parsed.hostname or host
            
            # Try to resolve the hostname
            ip = socket.gethostbyname(hostname)
            
            # Try to connect to the port
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(5)
            sock.connect((ip, port))
            sock.close()
            
            elapsed = (time.time() - start_time) * 1000  # Convert to milliseconds
            
            return {
                'status': 'healthy',
                'message': f'Successfully connected to {hostname}:{port}',
                'ip': ip,
                'response_time_ms': round(elapsed, 2)
            }
            
        except socket.gaierror:
            return {
                'status': 'unhealthy',
                'message': f'Could not resolve hostname: {hostname}'
            }
        except socket.timeout:
            return {
                'status': 'unhealthy',
                'message': f'Connection to {hostname}:{port} timed out'
            }
        except Exception as e:
            return {
                'status': 'unhealthy',
                'message': f'Connection to {hostname}:{port} failed: {str(e)}'
            }
    
    def run_all_checks(self) -> Dict[str, Any]:
        """Run all health checks."""
        logger.info("\n" + "="*60)
        logger.info("RUNNING SYSTEM HEALTH CHECKS")
        logger.info("="*60)
        
        # Reset results
        self.results = {
            'services': {},
            'overall_status': 'healthy',
            'timestamp': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        }
        
        # Run checks
        self.check_service('api_health', self.check_api_health)
        self.check_service('redis_connection', self.check_redis_connection)
        self.check_service('disk_space', self.check_disk_space)
        self.check_service('models_loaded', self.check_models_loaded)
        
        # Check external services if configured
        if hasattr(self, 'external_services'):
            for name, (host, port) in self.external_services.items():
                self.check_service(
                    f'external_{name}',
                    self.check_network_connectivity,
                    host, port
                )
        
        logger.info("\n" + "="*60)
        logger.info(f"HEALTH CHECK COMPLETE: {self.results['overall_status'].upper()}")
        logger.info("="*60 + "\n")
        
        return self.results
    
    def print_summary(self):
        """Print a summary of the health check results."""
        print("\n" + "="*60)
        print(f"CALL ANALYZER - SYSTEM HEALTH CHECK ({self.results['timestamp']})")
        print("="*60)
        
        status_emoji = {
            'healthy': '✅',
            'degraded': '⚠️',
            'unhealthy': '❌'
        }
        
        overall_status = self.results['overall_status']
        print(f"\nOVERALL STATUS: {status_emoji.get(overall_status, '❓')} {overall_status.upper()}\n")
        
        print("SERVICES:")
        print("-" * 60)
        
        for service, result in self.results['services'].items():
            status = result.get('status', 'unknown')
            emoji = status_emoji.get(status, '❓')
            message = result.get('message', 'No details available')
            response_time = result.get('response_time_ms', 0)
            
            if response_time > 0:
                print(f"{emoji} {service.replace('_', ' ').title()}: {status.upper()} ({response_time}ms)")
            else:
                print(f"{emoji} {service.replace('_', ' ').title()}: {status.upper()}")
            
            print(f"   → {message}")
            
            # Print additional details if available
            if 'details' in result:
                print(f"   Details: {result['details']}")
            
            print()
        
        print("="*60)
        
        # Print recommendations if any issues were found
        if overall_status != 'healthy':
            print("\nRECOMMENDATIONS:")
            print("-" * 60)
            
            if any(s['status'] != 'healthy' for s in self.results['services'].values()):
                print("• Review the service logs for more details")
                print("• Check that all required services are running")
                print("• Verify network connectivity between services")
            
            if 'disk_space' in self.results['services'] and \
               self.results['services']['disk_space']['status'] != 'healthy':
                print("• Free up disk space or increase storage capacity")
            
            print()

def main():
    """Main function to run health checks."""
    import argparse
    
    parser = argparse.ArgumentParser(description='Check the health of the Call Analyzer system.')
    parser.add_argument('--base-url', type=str, default='http://localhost:8000',
                       help='Base URL of the API (default: http://localhost:8000)')
    parser.add_argument('--output', type=str, choices=['text', 'json'], default='text',
                       help='Output format (default: text)')
    
    args = parser.parse_args()
    
    checker = HealthChecker(base_url=args.base_url)
    
    # Add external services to check (example)
    checker.external_services = {
        'huggingface': ('huggingface.co', 443),
        'openai': ('api.openai.com', 443)
    }
    
    results = checker.run_all_checks()
    
    if args.output == 'json':
        print(json.dumps(results, indent=2))
    else:
        checker.print_summary()
    
    # Return appropriate exit code
    if results['overall_status'] == 'unhealthy':
        return 2
    elif results['overall_status'] == 'degraded':
        return 1
    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nHealth check interrupted.")
        sys.exit(1)
