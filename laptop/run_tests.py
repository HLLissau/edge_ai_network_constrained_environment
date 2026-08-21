#!/usr/bin/env python3
"""
Test runner for Edge AI Laptop Component

Usage:
    python run_tests.py          # Run all tests
    python run_tests.py --cov    # Run with coverage
    python run_tests.py --quick  # Run fast tests only
"""

import sys
import subprocess
import argparse


def run_tests(cov: bool = False, quick: bool = False) -> int:
    """Run pytest with appropriate arguments.
    
    Returns:
        Exit code from pytest
    """
    cmd = [sys.executable, "-m", "pytest", "tests/", "-v"]
    
    if cov:
        cmd.extend(["--cov=src", "--cov-report=term-missing", "--cov-fail-under=80"])
    
    if quick:
        cmd.extend(["-m", "not slow and not integration and not database"])
    
    result = subprocess.run(cmd)
    return result.returncode


def main():
    parser = argparse.ArgumentParser(description="Run Edge AI Laptop tests")
    parser.add_argument("--cov", action="store_true", help="Run with coverage")
    parser.add_argument("--quick", action="store_true", help="Run fast tests only")
    args = parser.parse_args()
    
    exit_code = run_tests(cov=args.cov, quick=args.quick)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
