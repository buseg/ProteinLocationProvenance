#!/usr/bin/env bash
# Record the checksum of a release file in scripts/data_release.sha256 (in git), which download_data.sh checks against.
set -euo pipefail
cd "$(dirname "$0")/.."
SUMS=scripts/data_release.sha256
NAME=$(basename "$1")
touch $SUMS
{ grep -v "  $NAME\$" $SUMS || true; echo "$(sha256sum "$1" | cut -d' ' -f1)  $NAME"; } | sort -k2 > $SUMS.new
mv $SUMS.new $SUMS
