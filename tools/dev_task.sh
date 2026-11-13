#!/bin/bash
set -e
python3 -m unittest -q tests.test_tracker
time python3 -m tracker check
