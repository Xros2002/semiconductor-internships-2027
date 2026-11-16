#!/bin/bash
set -e
python3 -m unittest -q tests.test_tracker
python3 -m tracker check
