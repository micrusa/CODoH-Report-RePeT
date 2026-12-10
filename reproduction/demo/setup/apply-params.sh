#!/usr/bin/env bash
set -euo pipefail

# Restart the demo stack with a chosen preset or explicit B/p/k/warmup overrides.
# Also acts as a clean cache reset before going on stage.
#
# Examples:
#   ./setup/apply-params.sh --preset live
#   ./setup/apply-params.sh --preset paper
#   ./setup/apply-params.sh --preset live --batch-size 8 --commit-prob 0.5

demo_setup="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --preset)      export DEMO_PRESET="$2"; shift 2 ;;
        --batch-size)  export CODOH_BATCH_SIZE="$2"; shift 2 ;;
        --commit-prob) export CODOH_BATCH_COMMIT_PROB="$2"; shift 2 ;;
        --cover-count) export CODOH_COVER_COUNT="$2"; shift 2 ;;
        --warmup)      export CODOH_WARMUP_THRESHOLD="$2"; shift 2 ;;
        -h|--help)
            echo "Usage: $0 [--preset live|paper] [--batch-size N] [--commit-prob P] [--cover-count K] [--warmup N]"
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            exit 2
            ;;
    esac
done

# Keep the freshly reset enclave cache/queue empty for stage walkthroughs.
export DEMO_SKIP_CODOH_SMOKE=${DEMO_SKIP_CODOH_SMOKE:-true}
exec "$demo_setup/start.sh"
