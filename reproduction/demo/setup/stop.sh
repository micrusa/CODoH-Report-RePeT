#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
load_demo_env false
load_demo_hosts

remote "$client" "pkill -f '[c]odoh-demo-server' 2>/dev/null || true"
remote "$proxy" "pkill -9 coredns-test 2>/dev/null || true; pkill -9 enclave-sim 2>/dev/null || true; killall -9 ego-host 2>/dev/null || true; rm -f /tmp/codoh-enclave.sock"
remote "$target" "pkill -9 coredns-test 2>/dev/null || true"
echo "Stopped demo processes."
