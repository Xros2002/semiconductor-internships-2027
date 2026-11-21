#!/bin/bash
set -e
python3 -m unittest -q tests.test_tracker
PYTHONPATH=. python3 tools/probe.py
python3 -m tracker check
