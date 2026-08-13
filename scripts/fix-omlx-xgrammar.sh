#!/bin/bash
# Repair xgrammar in a Homebrew oMLX install.
#
# Two upstream packaging defects, both in the xgrammar wheel:
#   1. Its dist-info has no RECORD, so tvm_ffi's loader - which finds the
#      native library by reading RECORD - falls through to directories that
#      do not contain it.
#   2. libxgrammar_bindings.dylib links @rpath/libtvm_ffi.dylib but carries
#      no LC_RPATH at all, so that reference can never resolve.
#
# Re-run after any `brew upgrade omlx` / `brew reinstall omlx --with-grammar`.
set -euo pipefail

# Resolve through the symlink: an rpath recorded under the Cellar path
# will not match a check written against /opt/homebrew/opt, and the
# script would then add a second rpath on every run.
CELLAR=$(cd "$(brew --prefix omlx)/libexec" && pwd -P)
SP="$CELLAR/lib/python3.11/site-packages"
DIST=$(ls -d "$SP"/xgrammar-*.dist-info | head -1)
DYLIB="$SP/xgrammar/libxgrammar_bindings.dylib"
TVM="$SP/tvm_ffi/lib"

[ -f "$DYLIB" ] || { echo "No xgrammar dylib. Run: brew reinstall omlx --with-grammar"; exit 1; }

# 1. Make the dylib discoverable via RECORD.
if ! grep -q "libxgrammar_bindings.dylib" "$DIST/RECORD" 2>/dev/null; then
  echo "xgrammar/libxgrammar_bindings.dylib,," >> "$DIST/RECORD"
  echo "  RECORD: added the dylib entry"
fi

# 2. Make it loadable by giving @rpath somewhere to point.
if ! otool -l "$DYLIB" | grep -q "tvm_ffi/lib"; then
  cp -p "$DYLIB" "$DYLIB.bak-$(date +%Y%m%d%H%M%S)"
  install_name_tool -add_rpath "$TVM" "$DYLIB" 2>/dev/null
  codesign -f -s - "$DYLIB"
  echo "  dylib: added rpath -> $TVM and re-signed"
fi

"$CELLAR/bin/python" -c "
from xgrammar import Grammar
Grammar.from_json_schema('{\"type\":\"object\"}')
print('  verified: xgrammar imports and compiles a grammar')
"
echo "Now restart the server:  pkill -f omlx-server; omlx serve"
