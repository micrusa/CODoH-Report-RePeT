# Shared helpers for demo setup/start/stop/apply-params scripts.
demo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
repro_root="$(cd "$demo_root/.." && pwd)"
env_file="$demo_root/.env"

load_demo_env() {
    local require_env=${1:-false}
    local cli_preset=${DEMO_PRESET:-}
    local cli_b=${CODOH_BATCH_SIZE:-}
    local cli_p=${CODOH_BATCH_COMMIT_PROB:-}
    local cli_k=${CODOH_COVER_COUNT:-}
    local cli_w=${CODOH_WARMUP_THRESHOLD:-}
    if [[ -f "$env_file" ]]; then
        set -a
        # shellcheck source=/dev/null
        source "$env_file"
        set +a
    elif [[ "$require_env" == true ]]; then
        echo "Missing $env_file. Copy .env.example to .env and set DEMO_PASSWORD first." >&2
        exit 1
    fi
    if [[ -n "$cli_preset" ]]; then DEMO_PRESET=$cli_preset; fi
    if [[ -n "$cli_b" ]]; then CODOH_BATCH_SIZE=$cli_b; fi
    if [[ -n "$cli_p" ]]; then CODOH_BATCH_COMMIT_PROB=$cli_p; fi
    if [[ -n "$cli_k" ]]; then CODOH_COVER_COUNT=$cli_k; fi
    if [[ -n "$cli_w" ]]; then CODOH_WARMUP_THRESHOLD=$cli_w; fi
}

resolve_demo_params() {
    DEMO_PRESET=${DEMO_PRESET:-live}
    local def_b def_p def_k def_w
    case "$DEMO_PRESET" in
        live)
            def_b=4
            def_p=1.0
            def_k=3
            def_w=1
            ;;
        paper)
            def_b=10
            def_p=0.1
            def_k=3
            def_w=100
            ;;
        *)
            echo "Unknown DEMO_PRESET '$DEMO_PRESET' (expected 'live' or 'paper')." >&2
            exit 2
            ;;
    esac
    CODOH_BATCH_SIZE=${CODOH_BATCH_SIZE:-$def_b}
    CODOH_BATCH_COMMIT_PROB=${CODOH_BATCH_COMMIT_PROB:-$def_p}
    CODOH_COVER_COUNT=${CODOH_COVER_COUNT:-$def_k}
    CODOH_WARMUP_THRESHOLD=${CODOH_WARMUP_THRESHOLD:-$def_w}
}

load_demo_hosts() {
    ssh_user=${BENCH_SSH_USER:-ubuntu}
    ssh_key=${BENCH_SSH_KEY:-$HOME/.ssh/id_rsa}
    options=(-i "$ssh_key" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10)
    tf=(terraform "-chdir=$demo_root/terraform")
    hosts=$("${tf[@]}" output -json hosts)
    sgx=$("${tf[@]}" output -raw enable_sgx)
    client=$(jq -er '.client.ip' <<< "$hosts")
    proxy=$(jq -er '.proxy.ip' <<< "$hosts")
    target=$(jq -er '.target.ip' <<< "$hosts")
    base="\$HOME/codoh-demo"
    core="$base/artifact/repos/coredns"
}

remote() {
    local ip=$1
    shift
    ssh "${options[@]}" "$ssh_user@$ip" "$@"
}

wait_remote_check() {
    local ip=$1
    local check_cmd=$2
    local log_path=$3
    local timeout_s=$4
    local label=$5
    for _ in $(seq 1 "$timeout_s"); do
        if remote "$ip" "$check_cmd"; then
            return 0
        fi
        sleep 1
    done
    echo "ERROR: Timed out waiting for $label on $ip." >&2
    if [[ -n "$log_path" ]]; then
        echo "--- Last 40 lines of $log_path ---" >&2
        remote "$ip" "tail -n 40 '$log_path' 2>/dev/null || true" >&2
    fi
    return 1
}
