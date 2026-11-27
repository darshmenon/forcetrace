#!/bin/sh
# Copy the pure-Python package and example logs next to the page, so it can be hosted as static files.
set -e
cd "$(dirname "$0")"
rm -rf forcetrace examples && mkdir -p forcetrace examples
for f in __init__ io metrics plot viz cli; do cp ../forcetrace/$f.py forcetrace/; done
cp ../examples/data/gazebo_ur3_off4mm_spiral.csv ../examples/data/gazebo_ur3_off4mm_plain.csv examples/
