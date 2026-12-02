#!/bin/bash
# Dry-run the reviewer over every PR in calibration/prs.txt; save JSON to calibration/out/<timestamp>/.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
out="$here/out/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$out"
while IFS= read -r pr; do
  [[ -z "$pr" || "$pr" == \#* ]] && continue
  name="$(echo "$pr" | tr -c 'A-Za-z0-9\n' '_')"
  echo "reviewing $pr"
  "$here/../.venv/bin/reviewer" "$pr" --json > "$out/$name.json" 2> "$out/$name.err" || echo "  exit $? (see $name.err)"
done < "$here/prs.txt"
echo "results in $out"
