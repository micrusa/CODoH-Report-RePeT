#!/usr/bin/env bash
set -euo pipefail
umask 077
role=$1
client_ip=$2
proxy_ip=$3
target_ip=$4
sgx=$5
base="$HOME/codoh-demo"
source "$base/common.sh"

export DEBIAN_FRONTEND=noninteractive
if [[ "$(id -u)" == 0 ]] && ! command -v sudo >/dev/null; then
    apt-get update
    apt-get install -y sudo
fi
sudo apt-get update
sudo apt-get install -y ca-certificates curl wget git build-essential pkg-config \
    openssl lsb-release dnsutils python3 jq lsof psmisc

export PATH="/usr/local/go/bin:$PATH"
if [[ "$(go version 2>/dev/null || true)" != 'go version go1.25.1 linux/amd64' ]]; then
    download=$(mktemp -d)
    trap 'rm -rf "$download"' EXIT
    archive=go1.25.1.linux-amd64.tar.gz
    curl --fail --location --retry 3 -o "$download/$archive" "https://go.dev/dl/$archive"
    (cd "$download" && echo "7716a0d940a0f6ae8e1f3b3f4f36299dc53e31b16840dbd171254312c41ca12e  $archive" | sha256sum -c -)
    sudo rm -rf /usr/local/go
    sudo tar -C /usr/local -xzf "$download/$archive"
fi

repo="$base/artifact"
fetch_artifact "$repo" repos/coredns repos/codoh-client repos/codoh-evals
core="$repo/repos/coredns"
client_dir="$repo/repos/codoh-client"
git -C "$core" checkout -- .
git -C "$client_dir" checkout -- .
cp "$repo/repos/codoh-evals/data/umbrella-top-10k-resolvable.csv" "$core/benchmark/top-10k-resolvable.csv"

python3 "$base/apply-otel.py" "$role" "$repo"

if [[ "$role" == client ]]; then
    (cd "$client_dir" && go build -o odoh-client ./cmd)
    (cd "$base/app" && go build -o "$base/codoh-demo-server" .)

    if ! command -v caddy >/dev/null; then
        sudo apt-get install -y debian-keyring debian-archive-keyring apt-transport-https
        curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' |
            sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
        curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' |
            sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
        sudo apt-get update
        sudo apt-get install -y caddy
    fi
else
    (cd "$core" && go build -o coredns-test .)
fi

if [[ "$role" == target ]]; then
    sudo apt-get install -y unbound
    sudo tee /etc/unbound/unbound.conf.d/codoh.conf >/dev/null <<'UNBOUND'
server:
    interface: 127.0.0.1
    port: 5353
    access-control: 127.0.0.0/8 allow
remote-control:
    control-enable: yes
UNBOUND
    sudo systemctl restart unbound
    sudo unbound-control status

    sed -e "s|https://127\.0\.0\.1:8444|https://$proxy_ip:8444|g" \
        "$core/Corefile.target" > "$base/Corefile.target"
    cp "$core/benchmark/Corefile.target-nosgx" "$base/Corefile.target-nosgx"
    cp "$core/benchmark/Corefile.odoh-target" "$base/Corefile.odoh-target"
fi

if [[ "$role" == proxy ]]; then
    (cd "$core" && go build -o enclave-sim ./enclave/cmd)
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
        -keyout "$core/localhost-key.pem" -out "$core/localhost.pem" -days 30 \
        -subj /CN=codoh-demo \
        -addext "subjectAltName=DNS:localhost,IP:127.0.0.1,IP:$proxy_ip,IP:$target_ip"

    sed -e "s|https://127\.0\.0\.1:8443|https://$target_ip:8443|g" \
        "$core/Corefile.proxy" > "$base/Corefile.proxy"
    sed -e "s|https://127\.0\.0\.1:9443|https://$target_ip:9443|g" \
        "$core/benchmark/Corefile.odoh-proxy" > "$base/Corefile.odoh-proxy"

    if [[ "$sgx" == true ]]; then
        sudo test -c /dev/sgx_enclave
        sudo install -d /etc/apt/keyrings
        curl -fsSL https://download.01.org/intel-sgx/sgx_repo/ubuntu/intel-sgx-deb.key |
            sudo tee /etc/apt/keyrings/intel-sgx-keyring.asc >/dev/null
        printf 'deb [signed-by=/etc/apt/keyrings/intel-sgx-keyring.asc arch=amd64] https://download.01.org/intel-sgx/sgx_repo/ubuntu %s main\n' "$(lsb_release -cs)" |
            sudo tee /etc/apt/sources.list.d/intel-sgx.list >/dev/null
        sudo apt-get update
        ego_package="ego_1.8.1_amd64_ubuntu-$(lsb_release -rs).deb"
        curl -fsSL "https://github.com/edgelesssys/ego/releases/download/v1.8.1/$ego_package" -o "$base/$ego_package"
        sudo apt-get install -y "$base/$ego_package" libssl-dev \
            libsgx-enclave-common libsgx-dcap-ql libsgx-dcap-default-qpl
        sudo test -c /dev/sgx_provision
        sudo test -d /root/.dcap-qcnl
        if [[ "$(id -u)" != 0 ]]; then
            sudo cp -a /root/.dcap-qcnl "$HOME/"
            sudo chown -R "$(id -u):$(id -g)" "$HOME/.dcap-qcnl"
            for device in /dev/sgx_enclave /dev/sgx_provision; do
                group=$(stat -c %G "$device")
                if [[ "$group" == sgx || "$group" == sgx_prv ]]; then
                    sudo usermod -aG "$group" "$(id -un)"
                fi
            done
        fi
        sudo python3 - <<'PYTHON'
import pathlib, re
path = pathlib.Path("/etc/sgx_default_qcnl.conf")
config = path.read_text()
for key, value in {"use_secure_cert": "false", "local_cache_only": "true"}.items():
    pattern = rf'("{key}"\s*:\s*)(?:true|false)'
    config, changed = re.subn(pattern, rf"\g<1>{value}", config)
    if not changed:
        config = config.replace("{", f'{{\n    "{key}": {value},', 1)
path.write_text(config)
PYTHON
        sudo systemctl restart aesmd
        (cd "$core/enclave" && ego-go build -tags ego -o enclave ./cmd && ego sign enclave.json)
    fi
fi

printf 'Prepared demo %s (%s)\n' "$role" "$client_ip"
