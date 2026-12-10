#!/usr/bin/env bash
set -euo pipefail
umask 077

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
load_demo_env true

if [[ -z "${DEMO_PASSWORD:-}" || "$DEMO_PASSWORD" == "change-me-before-demo" ]]; then
    echo "Set a non-default DEMO_PASSWORD in $env_file." >&2
    exit 1
fi
DEMO_USER=${DEMO_USER:-demo}

load_demo_hosts

for ip in "$client" "$proxy" "$target"; do
    for attempt in {1..30}; do
        if remote "$ip" "cloud-init status --wait && mkdir -p $base"; then
            break
        fi
        if [[ "$attempt" == 30 ]]; then
            echo "SSH or cloud-init failed on $ip" >&2
            exit 1
        fi
        sleep 5
    done
    tar -C "$repro_root/internal" -cf - common.sh | remote "$ip" "tar -xf - -C $base"
    tar -C "$demo_root/patches" -cf - apply-otel.py | remote "$ip" "tar -xf - -C $base"
    tar -C "$demo_root/setup" -cf - prepare-node.sh | remote "$ip" "tar -xf - -C $base"
done

# Copy demo dashboard Go app to client
tar -C "$demo_root" -cf - app | remote "$client" "tar -xf - -C $base"
remote "$client" "cat > $base/hosts.json" <<< "$hosts"

for role in target proxy client; do
    ip=$(jq -er --arg role "$role" '.[$role].ip' <<< "$hosts")
    remote "$ip" "bash $base/prepare-node.sh '$role' '$client' '$proxy' '$target' '$sgx'"
done

# Distribute proxy self-signed cert to target and client (for internal CODoH/ODoH TLS)
remote "$proxy" "tar -C $core -cf - localhost.pem localhost-key.pem" |
    remote "$target" "tar -xf - -C $core"
remote "$proxy" "cat $core/localhost.pem" |
    remote "$client" "cat > $core/localhost.pem"

# Configure Caddy with automatic HTTPS (<ip-dashes>.sslip.io or DEMO_DOMAIN) + Basic Auth
domain=${DEMO_DOMAIN:-"${client//./-}.sslip.io"}
pw_hash=$(printf '%s\n' "$DEMO_PASSWORD" | remote "$client" "caddy hash-password")
remote "$client" "sudo tee /etc/caddy/Caddyfile >/dev/null" <<CADDY
$domain {
    basic_auth * {
        $DEMO_USER $pw_hash
    }
    reverse_proxy 127.0.0.1:8090 {
        flush_interval -1
    }
}
CADDY
remote "$client" "sudo systemctl enable --now caddy && sudo systemctl reload caddy"

printf '\nDemo prepared! Next run: ./demo/setup/start.sh\nDashboard URL: https://%s (user: %s)\n' "$domain" "$DEMO_USER"
