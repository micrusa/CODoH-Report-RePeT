#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
load_demo_env false
resolve_demo_params
load_demo_hosts

otlp="http://$client:4318/v1/traces"

# Stop any previous demo processes cleanly
"$demo_root/setup/stop.sh"

printf 'Starting demo with preset=%s (B=%s, p=%s, k=%s, warmup=%s, sgx=%s)\n' \
    "$DEMO_PRESET" "$CODOH_BATCH_SIZE" "$CODOH_BATCH_COMMIT_PROB" "$CODOH_COVER_COUNT" "$CODOH_WARMUP_THRESHOLD" "$sgx"

# 1. Start demo dashboard + OTLP receiver on Client VM
echo "Starting demo dashboard + OTLP collector on client ($client)..."
remote "$client" "nohup env \
    DEMO_CLIENT_BIN=\$HOME/codoh-demo/artifact/repos/codoh-client/odoh-client \
    DEMO_PROXY_ADDR=$proxy:8080 \
    DEMO_TARGET_ADDR=$target:8443 \
    DEMO_ODOH_PROXY_ADDR=$proxy:9080 \
    DEMO_ODOH_TARGET_ADDR=$target:9443 \
    DEMO_CERT_PATH=\$HOME/codoh-demo/artifact/repos/coredns/localhost.pem \
    DEMO_HOSTS_JSON=\$HOME/codoh-demo/hosts.json \
    DEMO_OTLP_ENDPOINT=http://127.0.0.1:4318/v1/traces \
    DEMO_SGX_MODE=$sgx \
    DEMO_PRESET=$DEMO_PRESET \
    CODOH_BATCH_SIZE=$CODOH_BATCH_SIZE \
    CODOH_BATCH_COMMIT_PROB=$CODOH_BATCH_COMMIT_PROB \
    CODOH_COVER_COUNT=$CODOH_COVER_COUNT \
    CODOH_WARMUP_THRESHOLD=$CODOH_WARMUP_THRESHOLD \
    \$HOME/codoh-demo/codoh-demo-server > /tmp/codoh-demo-server.log 2>&1 </dev/null &"
wait_remote_check "$client" "ss -tln | grep -q ':8090 ' && ss -tln | grep -q ':4318 '" "/tmp/codoh-demo-server.log" 20 "demo dashboard"

# 2. Start SGX enclave (or simulator) on Proxy VM
echo "Starting enclave on proxy ($proxy, sgx=$sgx)..."
enclave_env="CODOH_USE_ORAM=true CODOH_CACHE_SIZE=1024 CODOH_BATCH_SIZE=$CODOH_BATCH_SIZE CODOH_BATCH_COMMIT_PROB=$CODOH_BATCH_COMMIT_PROB CODOH_WARMUP_THRESHOLD=$CODOH_WARMUP_THRESHOLD"
if [[ "$sgx" == true ]]; then
    remote "$proxy" "cd $core; nohup env $enclave_env ego run $core/enclave/enclave > /tmp/demo-enclave.log 2>&1 </dev/null &"
    wait_remote_check "$proxy" "ss -tln | grep -q ':8444 '" "/tmp/demo-enclave.log" 60 "SGX enclave attestation listener (:8444)"
else
    remote "$proxy" "cd $core; nohup env $enclave_env $core/enclave-sim > /tmp/demo-enclave.log 2>&1 </dev/null &"
    wait_remote_check "$proxy" "test -S /tmp/codoh-enclave.sock" "/tmp/demo-enclave.log" 30 "enclave-sim IPC socket"
fi

# 3. Start Targets on Target VM: CODoH (:8443, triggers SGX attestation) + ODoH baseline (:9443)
echo "Starting CODoH target (:8443) and ODoH baseline target (:9443) on $target..."
target_cf="$base/Corefile.target"
[[ "$sgx" == true ]] || target_cf="$base/Corefile.target-nosgx"
remote "$target" "cd $core; nohup env \
    DEMO_OTLP_ENDPOINT=$otlp \
    CODOH_COVER_COUNT=$CODOH_COVER_COUNT \
    CODOH_COVER_DOMAIN_FILE=$core/benchmark/top-10k-resolvable.csv \
    CODOH_COVER_POPULAR_CUTOFF=1000 \
    CODOH_PROXY_CALLBACK_URL=https://$proxy:8080 \
    CODOH_COVER_RESOLVER=127.0.0.1:5353 \
    CODOH_COVER_TIMEOUT_MS=2000 \
    ./coredns-test -conf $target_cf > /tmp/demo-target.log 2>&1 </dev/null &"
remote "$target" "cd $core; nohup env \
    DEMO_OTLP_ENDPOINT=$otlp \
    ./coredns-test -conf $base/Corefile.odoh-target > /tmp/demo-odoh-target.log 2>&1 </dev/null &"

wait_remote_check "$target" "ss -tln | grep -q ':8443 '" "/tmp/demo-target.log" 30 "CODoH target (:8443)"
wait_remote_check "$target" "ss -tln | grep -q ':9443 '" "/tmp/demo-odoh-target.log" 20 "ODoH target (:9443)"

# Wait for enclave IPC socket AFTER target provisions signing key so codohproxy never starts unhealthy!
wait_remote_check "$proxy" "test -S /tmp/codoh-enclave.sock" "/tmp/demo-enclave.log" 30 "enclave IPC socket (/tmp/codoh-enclave.sock)"

# 4. Start Proxies on Proxy VM: CODoH (:8080) + ODoH baseline (:9080)
echo "Starting CODoH proxy (:8080) and ODoH baseline proxy (:9080) on $proxy..."
remote "$proxy" "cd $core; nohup env DEMO_OTLP_ENDPOINT=$otlp ./coredns-test -conf $base/Corefile.proxy > /tmp/demo-proxy.log 2>&1 </dev/null &"
remote "$proxy" "cd $core; nohup env DEMO_OTLP_ENDPOINT=$otlp ./coredns-test -conf $base/Corefile.odoh-proxy > /tmp/demo-odoh-proxy.log 2>&1 </dev/null &"

wait_remote_check "$proxy" "ss -tln | grep -q ':8080 '" "/tmp/demo-proxy.log" 20 "CODoH proxy (:8080)"
wait_remote_check "$proxy" "ss -tln | grep -q ':9080 '" "/tmp/demo-odoh-proxy.log" 20 "ODoH proxy (:9080)"

# 5. End-to-end smoke checks (proxy health, dashboard API, ODoH baseline, and CODoH query)
echo "Running smoke checks..."
remote "$client" "curl -kfsS https://$proxy:8080/enclave-keys >/dev/null" || {
    echo "ERROR: /enclave-keys check failed on proxy ($proxy:8080)." >&2
    remote "$proxy" "tail -n 30 /tmp/demo-proxy.log /tmp/demo-enclave.log 2>/dev/null || true" >&2
    exit 1
}
remote "$client" "curl -kfsS https://$proxy:8080/demo/stats | jq -e '.queue_depth != null and .cache_size != null and .defensive_mode != null' >/dev/null" || {
    echo "ERROR: /demo/stats check failed on proxy ($proxy:8080)." >&2
    exit 1
}
remote "$client" "curl -fsS http://127.0.0.1:8090/api/config | jq -e '.preset != null' >/dev/null" || {
    echo "ERROR: dashboard /api/config check failed on client ($client:8090)." >&2
    exit 1
}
remote "$client" "\$HOME/codoh-demo/artifact/repos/codoh-client/odoh-client odoh --proxy $proxy:9080 --target $target:9443 --customcert $core/localhost.pem --domain example.com. --dnstype A >/dev/null" || {
    echo "ERROR: ODoH baseline smoke query failed." >&2
    exit 1
}
if [[ "${DEMO_SKIP_CODOH_SMOKE:-false}" != true ]]; then
    remote "$client" "\$HOME/codoh-demo/artifact/repos/codoh-client/odoh-client odoh --enclave --proxy $proxy:8080 --target $target:8443 --customcert $core/localhost.pem --domain example.com. --dnstype A >/dev/null" || {
        echo "ERROR: CODoH smoke query failed." >&2
        exit 1
    }
fi

domain=${DEMO_DOMAIN:-"${client//./-}.sslip.io"}
printf '\nCODoH Live Demo is running and verified!\n  URL:    https://%s\n  User:   %s\n  Preset: %s (B=%s, p=%s, k=%s, warmup=%s)\n' \
    "$domain" "${DEMO_USER:-demo}" "$DEMO_PRESET" "$CODOH_BATCH_SIZE" "$CODOH_BATCH_COMMIT_PROB" "$CODOH_COVER_COUNT" "$CODOH_WARMUP_THRESHOLD"
