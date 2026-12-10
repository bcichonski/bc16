#!/bin/sh
# Spike (#263): vendor Pyodide 314.0.8 from npm into ./pyodide (gitignored).
#   ./fetch_pyodide.sh               -> npm pack pyodide@314.0.8, then extract
#   ./fetch_pyodide.sh FILE.tgz      -> extract an already downloaded npm tarball
set -e
cd "$(dirname "$0")"
VERSION=314.0.8
TGZ="$1"
if [ -z "$TGZ" ]; then
  mkdir -p .npm-pack
  (cd .npm-pack && npm pack "pyodide@$VERSION")
  TGZ=".npm-pack/pyodide-$VERSION.tgz"
fi
rm -rf pyodide .pyodide-extract
mkdir .pyodide-extract
tar xzf "$TGZ" -C .pyodide-extract
mv .pyodide-extract/package pyodide
rmdir .pyodide-extract
echo "pyodide $VERSION in $(pwd)/pyodide"
