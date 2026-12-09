#!/bin/bash
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 || ( "$1" != gui && "$1" != check ) || ( "$1" == check && $# -ne 1 ) ]]; then
    printf 'Usage: %s gui [--example | document-or-macro] | check\n' "$0" >&2
    exit 2
fi

workspace="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
app_bundle="${FREECAD_APP:-/Applications/FreeCAD.app}"
bin_dir="$app_bundle/Contents/Resources/bin"
reference_model="$workspace/examples/Window Opening Renovation - BIM.FCStd"
dev_root="${RENOVATION_DEV_ROOT:-$workspace/.freecad-dev}"

if [[ "$1" == gui ]]; then
    binary="$app_bundle/Contents/MacOS/FreeCAD"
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
profile="$(cd -- "$profile" && pwd -P)"
module_link="$profile/Mod/RenovationLab"
if [[ -L "$module_link" && "$(readlink "$module_link")" == "$workspace" ]]; then
    :
elif [[ -L "$module_link" && "$(readlink "$module_link")" == "$workspace/addon" ]]; then
    ln -sfn "$workspace" "$module_link"
elif [[ -e "$module_link" || -L "$module_link" ]]; then
    printf 'Development module path is already in use: %s\n' "$module_link" >&2
    exit 1
else
    ln -s "$workspace" "$module_link"
fi

export FREECAD_USER_HOME="$profile"
export PYTHONDONTWRITEBYTECODE=1
if [[ "$1" == gui ]]; then
    # Launch Services opens documents in the running app and applies the
    # development environment when it launches FreeCAD.
    launcher=(/usr/bin/open -a "$app_bundle"
        --env "FREECAD_USER_HOME=$profile"
        --env "PYTHONDONTWRITEBYTECODE=1"
        --env "RENOVATION_DEV=1")
    if [[ $# -eq 1 ]]; then
        exec "${launcher[@]}"
    elif [[ "$2" == --example ]]; then
        working_model="$profile/$(basename -- "$reference_model")"
        if [[ ! -e "$working_model" ]]; then
            cp -n "$reference_model" "$working_model"
        fi
        exec "${launcher[@]}" "$working_model"
    fi
    if [[ ! -f "$2" ]]; then
        printf 'FreeCAD file not found: %s\n' "$2" >&2
        exit 1
    fi
    exec "${launcher[@]}" -- "$2"
fi

export RENOVATION_REFERENCE_MODEL="$reference_model"
export RENOVATION_CHECK_SCRIPT="$workspace/scripts/check_model.py"
export RENOVATION_OPENING_CHECK_SCRIPT="$workspace/scripts/check_opening.py"
export RENOVATION_HISTORY_CHECK_SCRIPT="$workspace/scripts/check_history.py"
entry="import os, runpy, sys; sys.path.insert(0, os.path.dirname(os.environ['RENOVATION_CHECK_SCRIPT'])); _ = runpy.run_path(os.environ['RENOVATION_CHECK_SCRIPT'], run_name='__main__'); _ = runpy.run_path(os.environ['RENOVATION_OPENING_CHECK_SCRIPT'], run_name='__main__'); _ = runpy.run_path(os.environ['RENOVATION_HISTORY_CHECK_SCRIPT'], run_name='__main__')"
if ! output="$(printf '%s\n' "$entry" | "$binary" -c 2>&1)"; then
    printf '%s\n' "$output" >&2
    exit 1
fi
printf '%s\n' "$output"
if [[ "$output" != *"RENOVATION_CHECK_OK"* || "$output" != *"MODIFY_OPENING_CHECK_OK"* ||
      "$output" != *"OPENING_HISTORY_CHECK_OK"* || "$output" != *"FULL_HOST_EXCHANGE_CHECK_OK"* ||
      "$output" != *"PHASE_SUMMARY_CHECK_OK"* || "$output" != *"PHASE_OPENINGS_CHECK_OK"* ||
      "$output" != *"FIT_WINDOW_CHECK_OK"* || "$output" != *"FITTED_REMOVAL_CHECK_OK"* ||
      "$output" != *"BIM_ELEMENT_HISTORY_CHECK_OK"* ]]; then
    printf 'The FreeCAD checks did not finish successfully.\n' >&2
    exit 1
fi
