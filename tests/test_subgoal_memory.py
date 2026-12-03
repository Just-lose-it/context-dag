"""Discover the canonical General DAG memory tests from the repository suite."""
from pathlib import Path
import sys
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1]/"src")]
from context_optimization.general_dag.test_runtime import MemoryTests

if __name__ == "__main__":
    import unittest
    unittest.main()
