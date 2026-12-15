#!/bin/bash
# Double-click to install Gizmo on this Mac.
bash "$(dirname "$0")/app/install-mac.sh" || true
echo
read -n 1 -s -r -p "Press any key to close this window."
