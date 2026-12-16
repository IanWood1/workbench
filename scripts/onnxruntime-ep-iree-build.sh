#!/usr/bin/env bash
# Incremental build via dev_me.py. On first invocation (no build/cmake tree)
# this performs the initial configure + editable install. On subsequent
# invocations it just rebuilds the configured variants.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_no_args "$@"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir onnxruntime-ep-iree)"
cd "$PROJ_DIR"
IREE_DIR=""
if [[ -d "$(project_worktree_root "$SUPER_WORKSPACE" "$PROJECT_FAMILY/iree")/$PROJECT_TASK" ]]; then
  IREE_DIR="$(project_task_dir iree)"
fi

# shellcheck disable=SC1091
source "$PROJ_DIR/.venv/bin/activate"

export CCACHE_DIR="${CCACHE_DIR:-$HOME/.cache/ccache}"
export CCACHE_BASEDIR="$PROJ_DIR"
export CCACHE_SLOPPINESS="time_macros"

# CMake initializes these from the environment on the first configure and
# bakes them into the cache, so incremental rebuilds keep the same wrappers.
export CMAKE_C_COMPILER_LAUNCHER=ccache
export CMAKE_CXX_COMPILER_LAUNCHER=ccache
export LDFLAGS="${LDFLAGS:-} -fuse-ld=lld"

DEV_ARGS=()
if CLANG_PATH="$(command -v clang 2>/dev/null)"; then
  DEV_ARGS+=(--clang "$CLANG_PATH")
  unset CCACHE_NOHASHDIR
  export CCACHE_HASHDIR=1
  export CFLAGS="${CFLAGS:+$CFLAGS }-gsplit-dwarf"
  export CXXFLAGS="${CXXFLAGS:+$CXXFLAGS }-gsplit-dwarf"
else
  export CCACHE_NOHASHDIR=1
fi
if [[ -d $IREE_DIR ]]; then
  DEV_ARGS+=(--iree "$IREE_DIR")
fi

workspace_run "onnxruntime-ep-iree build" python "$PROJ_DIR/dev_me.py" "${DEV_ARGS[@]}" "$@"

COMPILE_COMMANDS="$PROJ_DIR/build/cmake/default/compile_commands.json"
if [[ -f "$COMPILE_COMMANDS" ]]; then
  ln -sfn "build/cmake/default/compile_commands.json" "$PROJ_DIR/compile_commands.json"
else
  echo "warning: expected compile_commands.json not found at $COMPILE_COMMANDS" >&2
fi
