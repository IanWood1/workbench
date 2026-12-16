#!/usr/bin/env bash
# Independent source, corpus, and shared SDK environments for rocjitsu wrappers.

# shellcheck source=project-env.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/project-env.sh"
project_task_context

ROCJITSU_SDK_REQUIREMENTS="$PROJECT_META_ROOT/scripts/requirements/rocjitsu-sdk.txt"
ROCJITSU_SDK_KEY="py312-$(sha256sum "$ROCJITSU_SDK_REQUIREMENTS" | cut -d ' ' -f 1)"
ROCJITSU_SDK_CACHE="${ROCJITSU_SDK_CACHE:-$HOME/.cache/rocjitsu/sdk}"
if [[ $ROCJITSU_SDK_CACHE != /* ]]; then
  echo "ROCJITSU_SDK_CACHE must be an absolute path." >&2
  return 1
fi
ROCJITSU_SDK_VENV="$ROCJITSU_SDK_CACHE/$ROCJITSU_SDK_KEY"

rocjitsu_no_args() {
  project_no_args "$@"
}

rocjitsu_source_context() {
  if [[ ${PROJECT_SELECTOR##*/} == rocm-systems ]]; then
    ROCJITSU_PROJECT_DIR="$(project_task_dir rocm-systems)"
    export ROCJITSU_SOURCE_DIR="$ROCJITSU_PROJECT_DIR/emulation/rocjitsu"
  elif [[ -n ${ROCJITSU_SOURCE_DIR:-} ]]; then
    ROCJITSU_SOURCE_DIR="$(realpath "$ROCJITSU_SOURCE_DIR")"
    ROCJITSU_PROJECT_DIR="$(git -C "$ROCJITSU_SOURCE_DIR" rev-parse --show-toplevel)"
    local canonical="$SUPER_WORKSPACE/$PROJECT_FAMILY/rocm-systems"
    if ! same_project_repository "$canonical" "$ROCJITSU_PROJECT_DIR" \
      || ! registered_project_worktree "$canonical" "$ROCJITSU_PROJECT_DIR" \
      || [[ $(realpath "$canonical") == "$ROCJITSU_PROJECT_DIR" ]] \
      || ! git -C "$ROCJITSU_PROJECT_DIR" symbolic-ref -q HEAD >/dev/null; then
      echo "ROCJITSU_SOURCE_DIR must select a registered branch-backed rocjitsu task worktree." >&2
      return 1
    fi
  else
    ROCJITSU_PROJECT_DIR="$(project_task_dir rocm-systems)" || return 1
    export ROCJITSU_SOURCE_DIR="$ROCJITSU_PROJECT_DIR/emulation/rocjitsu"
  fi
  if [[ ! -f "$ROCJITSU_SOURCE_DIR/CMakeLists.txt" ]]; then
    echo "Missing rocjitsu source: $ROCJITSU_SOURCE_DIR" >&2
    return 1
  fi
  export ROCJITSU_BUILD_DIR="$ROCJITSU_SOURCE_DIR/build"
  ROCJITSU_VENV="$ROCJITSU_PROJECT_DIR/.venv"
}

rocjitsu_corpus_context() {
  export CORPUS_SOURCE_DIR
  CORPUS_SOURCE_DIR="$(project_task_dir rocjitsu-test-corpus)" || return 1
  if [[ ! -f "$CORPUS_SOURCE_DIR/benchmarks/requirements.txt" ]]; then
    echo "Missing corpus requirements: $CORPUS_SOURCE_DIR/benchmarks/requirements.txt" >&2
    return 1
  fi
  CORPUS_VENV="$CORPUS_SOURCE_DIR/.venv"
}

rocjitsu_sdk_activate() {
  if [[ ! -f "$ROCJITSU_SDK_VENV/.ready" || ! -x "$ROCJITSU_SDK_VENV/bin/rocm-sdk" ]]; then
    echo "Run rocjitsu-sdk-setup.sh to install the shared pinned SDK." >&2
    return 1
  fi
  export ROCM_PATH
  ROCM_PATH="$("$ROCJITSU_SDK_VENV/bin/rocm-sdk" path --root)"
  export PATH="$ROCM_PATH/lib/llvm/bin:$ROCM_PATH/bin:$PATH"
  export LD_LIBRARY_PATH="$ROCM_PATH/lib:$ROCM_PATH/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
}

rocjitsu_activate() {
  rocjitsu_source_context || return 1
  if [[ ! -x "$ROCJITSU_VENV/bin/python" ]]; then
    echo "Run rocjitsu-env-setup.sh (or rocjitsu-setup.sh) to create this source worktree's environment." >&2
    return 1
  fi
  # shellcheck source=/dev/null
  source "$ROCJITSU_VENV/bin/activate"
  rocjitsu_sdk_activate || return 1
  export PATH="$ROCJITSU_BUILD_DIR/tools/rocjitsu:$PATH"
  export PYTHONPATH="$ROCJITSU_SOURCE_DIR/lib/python${PYTHONPATH:+:$PYTHONPATH}"
  export CCACHE_DIR="${CCACHE_DIR:-$HOME/.cache/ccache}"
  export CCACHE_BASEDIR="$ROCJITSU_PROJECT_DIR"
  # Preserve the absolute compilation directory so debuggers can find .dwo files.
  # The build directory map overrides the broader source path map.
  export ROCJITSU_DEBUG_FLAGS="\"-fdebug-prefix-map=$ROCJITSU_PROJECT_DIR=../../..\" \"-fdebug-prefix-map=$ROCJITSU_BUILD_DIR=$ROCJITSU_BUILD_DIR\""
  unset CCACHE_NOHASHDIR
  export CCACHE_HASHDIR=1
  project_parallelism
}

rocjitsu_corpus_activate() {
  rocjitsu_corpus_context || return 1
  rocjitsu_source_context || return 1
  if [[ ! -x "$CORPUS_VENV/bin/python" ]]; then
    echo "Run rocjitsu-corpus-setup.sh to create this corpus worktree's environment." >&2
    return 1
  fi
  # shellcheck source=/dev/null
  source "$CORPUS_VENV/bin/activate"
  rocjitsu_sdk_activate || return 1
  export PATH="$ROCJITSU_BUILD_DIR/tools/rocjitsu:$PATH"
  export PYTHONPATH="$ROCJITSU_SOURCE_DIR/lib/python${PYTHONPATH:+:$PYTHONPATH}"
  project_parallelism
}

rocjitsu_private_runtime() {
  ROCJITSU_RUN_RUNTIME_DIR="$(mktemp -d "${TMPDIR:-/tmp}/rocjitsu-workspace.XXXXXX")"
  export ROCJITSU_RUNTIME_DIR="$ROCJITSU_RUN_RUNTIME_DIR"
  trap 'rm -rf -- "$ROCJITSU_RUN_RUNTIME_DIR"' EXIT
}
