#!/bin/bash
set -e
PYTHONPATH=. python3 tools/probe.py
python3 -m unittest -q tests.test_tracker
time python3 -m tracker check
