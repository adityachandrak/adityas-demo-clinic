#!/bin/sh
# Collects the API and its libraries into backend/dist for Lambda (Linux, ARM, Python 3.13).
# Every version is pinned in requirements.txt, so the Python on this computer does not matter.
set -eu
cd "$(dirname "$0")"
rm -rf dist
python3 -m pip install --quiet --disable-pip-version-check --target dist \
  --platform manylinux2014_aarch64 --platform manylinux_2_28_aarch64 --platform manylinux_2_34_aarch64 \
  --implementation cp --python-version 3.13 --only-binary=:all: \
  --no-deps --no-compile --ignore-requires-python -r requirements.txt
cp app/*.py app/regions.bin dist/
rm -rf dist/bin
find dist -name RECORD -delete # Differs between pip versions and is not needed at run time.
echo "Built backend/dist ($(du -sh dist | cut -f1 | tr -d ' '))"
