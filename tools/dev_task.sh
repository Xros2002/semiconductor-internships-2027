#!/bin/bash
set -e
PYTHONPATH=. python3 tools/probe.py
time python3 -m tracker check
