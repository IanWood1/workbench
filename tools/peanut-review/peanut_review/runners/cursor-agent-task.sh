#!/usr/bin/env bash
# Modified for Workbench from sjain-stanford/claude-workspace (Apache-2.0).
set -euo pipefail

usage() {
    cat <<'EOF'
Usage: cursor-task [OPTIONS] --workspace DIR [PROMPT...]

Run a Cursor agent non-interactively to produce a markdown file.

The agent's event stream is captured in stream.jsonl and stderr in stderr.log.
The supervisor derives output.md from the structured events.

The workspace must contain .cursor/cli.json with a non-empty deny list.

Options:
  --model MODEL       Model to use (default: sonnet-4)
  --resume-session ID  Resume this exact conversation ID (optional)
  --workspace DIR     Workspace directory (required)
  --output-dir DIR    Output directory (default: <workspace>/.cursor/tasks)
  --name NAME         Task name for the output subdirectory (default: timestamp)
  --timeout SECS      Timeout in seconds (default: 480)
  --prompt TEXT|FILE  Prompt text, or path to a prompt file (if a single word
                      matching an existing file)
  --prompt-file FILE  Read prompt from FILE
  --dry-run           Print the command without executing
  -h, --help          Show this help

The prompt can be provided as: --prompt, --prompt-file, or trailing positional
arguments. If multiple sources are given, the first one wins (in that order).

Examples:
  cursor-task --workspace /path/to/workspace \
    --prompt "Review the recent changes to the compiler pipeline"

  cursor-task --workspace /path/to/workspace \
    --prompt-file /tmp/review/prompt.txt

  cursor-task --model gpt-5 --workspace /path/to/workspace --name test-analysis \
    "Analyze test failures in the GPU backend"
EOF
    exit "${1:-0}"
}

model="sonnet-4"
workspace=""
output_dir=""
task_name=""
timeout_secs=480
opt_prompt=""
opt_prompt_file=""
resume_session=""
dry_run=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --resume-session)
            if [[ $# -lt 2 || -z "$2" || "$2" == -* ]]; then
                echo "Error: --resume-session requires a non-empty conversation ID." >&2
                exit 1
            fi
            resume_session="$2"; shift 2 ;;
        --model)       model="$2"; shift 2 ;;
        --workspace)   workspace="$2"; shift 2 ;;
        --output-dir)  output_dir="$2"; shift 2 ;;
        --name)        task_name="$2"; shift 2 ;;
        --timeout)     timeout_secs="$2"; shift 2 ;;
        --prompt)      opt_prompt="$2"; shift 2 ;;
        --prompt-file) opt_prompt_file="$2"; shift 2 ;;
        --dry-run)     dry_run=1; shift ;;
        -h|--help)     usage 0 ;;
        --)            shift; break ;;
        -*)            echo "Error: Unknown option: $1" >&2; usage 1 ;;
        *)             break ;;
    esac
done

positional_prompt="$*"

# Resolve prompt: --prompt > --prompt-file > positional
resolve_prompt_arg() {
    local text="$1"
    # Single token (no spaces) that exists as a file → read it
    if [[ "$text" != *" "* && -f "$text" ]]; then
        cat "$text"
    else
        printf '%s' "$text"
    fi
}

if [[ -n "$opt_prompt" ]]; then
    prompt="$(resolve_prompt_arg "$opt_prompt")"
elif [[ -n "$opt_prompt_file" ]]; then
    if [[ ! -f "$opt_prompt_file" ]]; then
        echo "Error: --prompt-file not found: $opt_prompt_file" >&2
        exit 1
    fi
    prompt="$(cat "$opt_prompt_file")"
elif [[ -n "$positional_prompt" ]]; then
    prompt="$positional_prompt"
else
    prompt=""
fi

if [[ -z "$workspace" || -z "$prompt" ]]; then
    echo "Error: --workspace and a prompt are required." >&2
    usage 1
fi

workspace="$(realpath "$workspace")"

if [[ ! -d "$workspace" ]]; then
    echo "Error: workspace does not exist: $workspace" >&2
    exit 1
fi

# --- Validate cli.json ---

cli_json="$workspace/.cursor/cli.json"

if [[ ! -f "$cli_json" ]]; then
    echo "Error: $cli_json not found." >&2
    echo "Create it with appropriate permissions before running cursor-task." >&2
    exit 1
fi

if ! command -v jq &>/dev/null; then
    echo "Error: jq is required but not found." >&2
    exit 1
fi

deny_count=$(jq '.permissions.deny | length' "$cli_json")
if [[ "$deny_count" -eq 0 ]]; then
    echo "Error: $cli_json has an empty deny list." >&2
    echo "Add deny rules (e.g. Write(**), Delete(**), Shell(**)) for safety." >&2
    exit 1
fi

# --- Create task output directory ---

if [[ -z "$output_dir" ]]; then
    output_dir="$workspace/.cursor/tasks"
fi
if [[ -z "$task_name" ]]; then
    task_name="$(date +%Y%m%d-%H%M%S)"
fi
task_dir="$output_dir/$task_name"
output_file="$task_dir/output.md"
stream_file="$task_dir/stream.jsonl"
stderr_file="$task_dir/stderr.log"
mkdir -p "$task_dir"

# --- Log metadata ---

meta_file="$task_dir/meta.json"
start_time="$(date -Iseconds)"
pgid="$(ps -o pgid= -p "$$" | tr -d ' ' || true)"

jq -n \
    --arg resume_session "$resume_session" \
    --arg model "$model" \
    --arg workspace "$workspace" \
    --arg prompt "$prompt" \
    --arg start "$start_time" \
    --arg timeout "$timeout_secs" \
    --arg pid "$$" \
    --arg pgid "$pgid" \
    --arg supervisor_pid "${PEANUT_SUPERVISOR_PID:-}" \
    --arg cursor_home "${PEANUT_CURSOR_HOME:-}" \
    '{runner: "cursor", model: $model, workspace: $workspace, prompt: $prompt,
      resume_session: (if $resume_session == "" then null else $resume_session end),
      start: $start, timeout: ($timeout | tonumber),
      pid: ($pid | tonumber),
      pgid: (if $pgid == "" then null else ($pgid | tonumber) end),
      supervisor_pid: (if $supervisor_pid == "" then null else ($supervisor_pid | tonumber) end),
      cursor_home: (if $cursor_home == "" then null else $cursor_home end)}' \
    > "$meta_file"

# --- Run the agent ---

echo "cursor-task" >&2
echo "  Model:     $model" >&2
echo "  Workspace: $workspace" >&2
echo "  Output:    $output_file" >&2
echo "  Timeout:   ${timeout_secs}s" >&2
echo "" >&2

cmd=(cursor-agent --print
     --model "$model"
     --force
     --trust
     --output-format stream-json
     --workspace "$workspace")
if [[ -n "$resume_session" ]]; then
    cmd+=(--resume "$resume_session")
fi
cmd+=("$prompt")

if (( dry_run )); then
    printf '%q ' "${cmd[@]}" >&2
    echo >&2
    exit 0
fi

exec "${cmd[@]}" > "$stream_file" 2> "$stderr_file"
