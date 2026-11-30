#!/usr/bin/env bash
# Run with: source ./source.sh
# A child shell cannot modify the environment of its parent terminal.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    echo "Run: source ./source.sh (not bash source.sh)" >&2
    exit 1
fi

source /opt/ros/humble/setup.bash || return

# Resolve the workspace from this script, regardless of the current directory.
if [[ -f "$(dirname "${BASH_SOURCE[0]}")/install/setup.bash" ]]; then
    source "$(dirname "${BASH_SOURCE[0]}")/install/setup.bash" || return
else
    echo "Workspace not built yet. Run bash colcon.sh, then source ./source.sh again." >&2
fi
