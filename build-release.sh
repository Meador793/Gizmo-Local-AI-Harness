#!/bin/bash
# Builds the three downloads in dist/: Windows, Mac (Apple Silicon) and Mac (Intel).
# Each holds the same app; the Mac ones stop with a clear message on the other kind of Mac.
set -euo pipefail
cd "$(dirname "$0")"
rm -rf dist && mkdir -p dist/stage
pack() {  # pack <zip name> <installer file> [chip]
  local dir=dist/stage/$1/Gizmo
  mkdir -p "$dir"
  cp -R app "$dir/app"
  cp README.md LICENSE "$dir/"
  find "$dir" \( -name __pycache__ -o -name memory.json -o -name pace.json -o -name lessons -o -name saved -o -name .server.json -o -name .browser -o -name workspace -o -name mcp.json \) -prune -exec rm -rf {} +
  if [ -n "${3:-}" ]; then
    rm "$dir/app/install.ps1" "$dir/app/gizmo.ico"
    printf '#!/bin/bash\n# Double-click to install Gizmo on this Mac.\nGIZMO_ARCH=%s bash "$(dirname "$0")/app/install-mac.sh" || true\necho\nread -n 1 -s -r -p "Press any key to close this window."\n' "$3" > "$dir/$2"
    chmod +x "$dir/$2" "$dir/app/install-mac.sh"
  else
    # no installer in the Windows zip: a zip that double-clicks into a downloading script looks like malware to Defender
    rm "$dir/app/install-mac.sh" "$dir/app/gizmo.icns" "$dir/app/install.ps1"
  fi
  (cd "dist/stage/$1" && zip -qrX "../../$1.zip" Gizmo)
}
pack Gizmo-Windows -
pack Gizmo-Mac-Apple-Silicon "Install Gizmo (Mac).command" arm64
pack Gizmo-Mac-Intel "Install Gizmo (Mac).command" x86_64
rm -rf dist/stage
ls -l dist
