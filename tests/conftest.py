"""Pytest configuration for the submission tests.

The shipped tests are self-contained: they use only code in this repository and
need no sealed benchmark data and no third-party netlists.
"""
import os

os.environ.setdefault("OMP_NUM_THREADS", "4")
