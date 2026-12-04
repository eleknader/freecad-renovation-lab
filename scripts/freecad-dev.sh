#!/bin/bash
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 || ( "$1" != gui && "$1" != check ) || ( "$1" == check && $# -ne 1 ) ]]; then
    printf 'Usage: %s gui [document-or-macro] | check\n' "$0" >&2
    exit 2
fi

workspace="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
app_bundle="${FREECAD_APP:-/Applications/FreeCAD.app}"
bin_dir="$app_bundle/Contents/Resources/bin"
reference_model="$workspace/examples/Window Opening Renovation - BIM.FCStd"
dev_root="${RENOVATION_DEV_ROOT:-$workspace/.freecad-dev}"

if [[ "$1" == gui ]]; then
    binary="$bin_dir/freecad"
    profile="$dev_root/gui"
else
    binary="$bin_dir/freecadcmd"
    mkdir -p "$dev_root"
    profile="$(mktemp -d "$dev_root/check.XXXXXX")"
    trap 'rm -rf -- "$profile"' EXIT
fi

if [[ ! -x "$binary" ]]; then
    printf 'FreeCAD executable not found: %s\nSet FREECAD_APP to the installed .app bundle.\n' "$binary" >&2
    exit 1
fi

mkdir -p "$profile/Mod"
module_link="$profile/Mod/RenovationLab"
if [[ -L "$module_link" && "$(readlink "$module_link")" == "$workspace/addon" ]]; then
    :
elif [[ -e "$module_link" || -L "$module_link" ]]; then
    printf 'Development module path is already in use: %s\n' "$module_link" >&2
    exit 1
else
    ln -s "$workspace/addon" "$module_link"
fi

export FREECAD_USER_HOME="$profile"
export PYTHONDONTWRITEBYTECODE=1
if [[ "$1" == gui ]]; then
    if [[ $# -eq 2 ]]; then
        exec "$binary" "$2"
    fi
    working_model="$profile/$(basename -- "$reference_model")"
    cp -n "$reference_model" "$working_model"
    exec "$binary" "$working_model"
fi

export RENOVATION_REFERENCE_MODEL="$reference_model"
export RENOVATION_CHECK_SCRIPT="$workspace/scripts/check_model.py"
entry="import os, runpy; _ = runpy.run_path(os.environ['RENOVATION_CHECK_SCRIPT'], run_name='__main__')"
if ! output="$(printf '%s\n' "$entry" | "$binary" -c 2>&1)"; then
    printf '%s\n' "$output" >&2
    exit 1
fi
printf '%s\n' "$output"
if [[ "$output" != *"RENOVATION_CHECK_OK"* ]]; then
    printf 'The FreeCAD comparison did not finish successfully.\n' >&2
    exit 1
fi
