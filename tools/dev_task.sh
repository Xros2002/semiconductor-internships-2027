#!/bin/bash
set -e
python3 tools/probe.py
time python3 -m tracker check
