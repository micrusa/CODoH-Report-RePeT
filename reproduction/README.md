# CODoH Reproduction on IBM Cloud

**Report:** [Reproduction Report (PDF)](./report.pdf)  

Replicates the [CODoH artifact](https://github.com/etclab/codoh-artifact/tree/4fd30adbd237100399e8ea5a3ed6378196695346) on three IBM Cloud VMs (client in `us-east`, SGX proxy in `us-south`, target in `ca-tor`).

## Reproducing

**Prerequisites:** Bash, Terraform 1.5+, OpenSSH, `jq`, `tar`, Python 3 with Matplotlib, and an IBM Cloud API key exported as `IBMCLOUD_API_KEY` (or run `ibmcloud login` and `source ./create-api-key.sh`).

### Provision

```bash
cp terraform/terraform.tfvars.example terraform/terraform.tfvars
# Set resource_group_id, operator_cidr (/32), and ssh_public_key_file
terraform -chdir=terraform init
terraform -chdir=terraform plan -out=reproduction.tfplan
terraform -chdir=terraform apply reproduction.tfplan
./setup/prepare.sh
```

By default SSH uses `ubuntu` and `~/.ssh/id_rsa` (override with `BENCH_SSH_USER` and `BENCH_SSH_KEY`).

### Run experiments

| Script | Report | Presentation | Experiment |
| --- | --- | --- | --- |
| [`./runs/table3.sh`](runs/table3.sh) | Table 2, Figure 1 | Slide 5 | End-to-end latency across C1–C5 (Cold, Zipf, Warm) |
| [`./runs/table4.sh`](runs/table4.sh) | Table 3 | — | Cryptographic operations in plain and SGX modes (10k ops) |
| [`./runs/table4_1M_ops.sh`](runs/table4_1M_ops.sh) | Table 4 | Slide 7 (top) | Cryptographic operations in plain and SGX modes (1M ops, warmup trial + 5 trials) |
| [`./batch_runs/prepare_and_table4_1m_kernel_6_11.sh`](batch_runs/prepare_and_table4_1m_kernel_6_11.sh) | Table 5, Figure 2 | Slide 7 (bottom) | Installs Ubuntu 24.04 HWE kernel (`>= 6.11`, via [`./setup/install_kernel_6_11.sh`](setup/install_kernel_6_11.sh)), prepares nodes, and runs Table 4 (1M ops) |
| [`./runs/table5.sh`](runs/table5.sh) | Table 6, Figure 3 | Slide 6 | Cache read latency (LRU vs. ORAM plain/SGX), 5 trials |
| [`./runs/table6.sh`](runs/table6.sh) | Section 3.4 | — | Initial PathORAM vs. linear scan run (not tabulated due to 1 ms enclave clock step) |
| [`./runs/table6_1M_ops.sh`](runs/table6_1M_ops.sh) | Table 7, Figure 4 | — | PathORAM vs. linear scan under SGX (1M ops, warmup trial + 5 trials) |
| [`./runs/batch-size.sh`](runs/batch-size.sh) | Tables 8 & 10, Figure 5 | Slide 8 | C5 batch-size sweep (`B ∈ {10, 20, 50, 256}`, `p = 0.1`, 5 trials) |
| [`./runs/batch-size-plus-probability.sh`](runs/batch-size-plus-probability.sh) | Tables 9 & 11, Figures 6–8 | Slides 9 & 10 | C5 batch-size sweep with constant insertion budget (`p = 1/B`, 5 trials) |

### Destroy

```bash
terraform -chdir=terraform destroy
```

## Results

| Report | Presentation | Description | Plotting scripts | Result Folder |
| --- | --- | --- | --- | --- |
| Table 2, Figure 1 | Slide 5 | End-to-end latency (C1–C5) | [`plot-table3-odoh-vs-codoh.py`](analysis/plot-table3-odoh-vs-codoh.py) | [`results/table3-e2e-20261120T143950Z-16482/`](results/table3-e2e-20261120T143950Z-16482/) |
| Table 3 | — | Cryptographic operations (10k ops) | [`plot-microbench.py`](analysis/plot-microbench.py) | [`results/table4-crypto-20261120T133543Z-112714/`](results/table4-crypto-20261120T133543Z-112714/) |
| Table 4 | Slide 7 (top) | Cryptographic operations (1M ops, Linux 6.8) | [`plot-microbench.py`](analysis/plot-microbench.py), [`plot-nonce-sgx-vs-plain.py`](analysis/plot-nonce-sgx-vs-plain.py) | [`results/table4-1m-20261122T102039Z-33581/`](results/table4-1m-20261122T102039Z-33581/) |
| Table 5, Figure 2 | Slide 7 (bottom) | Cryptographic operations (1M ops, Linux 7.0 HWE) | [`plot-microbench.py`](analysis/plot-microbench.py), [`plot-nonce-kernel-comparison.py`](analysis/plot-nonce-kernel-comparison.py), [`plot-nonce-sgx-vs-plain.py`](analysis/plot-nonce-sgx-vs-plain.py) | [`results/table4-1m-20261127T183247Z-274340/`](results/table4-1m-20261127T183247Z-274340/) |
| Table 6, Figure 3 | Slide 6 | Cache read latency | [`plot-microbench.py`](analysis/plot-microbench.py), [`plot-cache-read-og-vs-ours.py`](analysis/plot-cache-read-og-vs-ours.py) | [`results/table5-cache-reads-20261122T111252Z-84017/`](results/table5-cache-reads-20261122T111252Z-84017/) |
| Section 3.4 | — | Initial PathORAM vs. linear scan (not tabulated) | [`plot-microbench.py`](analysis/plot-microbench.py) | [`results/table6-oram-vs-linear-scan-20261120T133701Z-113249/`](results/table6-oram-vs-linear-scan-20261120T133701Z-113249/) |
| Table 7, Figure 4 | — | PathORAM vs. linear scan (1M ops) | [`plot-pathoram-read-latency.py`](analysis/plot-pathoram-read-latency.py) | [`results/table6-1m-20261122T111409Z-84991/`](results/table6-1m-20261122T111409Z-84991/) |
| Tables 8 & 10, Figure 5 | Slide 8 | Batch-size latency & cache hit rates (`p = 0.1`) | [`plot-batch-size.py`](analysis/plot-batch-size.py), [`plot-batch-size-cache-hits.py`](analysis/plot-batch-size-cache-hits.py) | [`results/batch-size-comparison-20261121T090954Z-28651/`](results/batch-size-comparison-20261121T090954Z-28651/) |
| Tables 9 & 11, Figures 6–8 | Slides 9 & 10 | Batch-size latency & cache hit rates (`p = 1/B`) | [`plot-batch-size-cache-hits.py`](analysis/plot-batch-size-cache-hits.py), [`plot-warm-latency-budget.py`](analysis/plot-warm-latency-budget.py), [`plot-warm-cdf-budget.py`](analysis/plot-warm-cdf-budget.py) | [`results/batch-size-plus-probability-comparison-20261122T161404Z-233772/`](results/batch-size-plus-probability-comparison-20261122T161404Z-233772/) |

# CODoH Demo

[`demo/`](demo/) provides a live demo of Full CODoH (Config 5 with Intel SGX) alongside a real ODoH baseline, with distributed OpenTelemetry traces and a web dashboard.

## Architecture

- **Lighter 3-region IBM Cloud infrastructure** ([`demo/terraform/`](demo/terraform/)): reuses the shared VPC node module with smaller profiles — `cx2-2x4` (2 vCPU, 4 GiB) for **Client** (`us-east-1`) and **Target** (`ca-tor-1`), and `cx3dc-2x5` (2 vCPU, 5 GiB, 2 GB SGX EPC) for the **SGX Proxy** (`us-south-1`). Runs both CODoH (`8080`/`8443`) and the unpadded ODoH baseline (`9080`/`9443`) on the same VMs.
- **OpenTelemetry tracing & live enclave stats** ([`demo/patches/apply-otel.py`](demo/patches/apply-otel.py)): patches the artifacts to propagate `traceparent` headers across Client → Proxy → Target (and the Target's async `/cache-insert` callback), exports spans via Go stdlib OTLP/HTTP JSON, and exposes enclave queue/commit/cache stats on `/demo/stats`. This deliberately breaks unlinkability for demo visualization.
- **Collector & dashboard at the client** ([`demo/app/`](demo/app/)): a Go binary on the Client VM ingests OTLP traces on `:4318`, polls live enclave stats, streams traces via SSE to a single-page dashboard on `127.0.0.1:8090` (side-by-side ODoH/Miss/Hit latency cards, live batch queue slots, and a 3-swimlane waterfall with a "Client answered" marker), and triggers live `odoh-client` queries.
- **Public HTTPS + Basic Auth**: Caddy on the Client VM serves the dashboard publicly on ports `80`/`443` with automatic Let's Encrypt HTTPS (`<client-ip-dashes>.sslip.io` or `DEMO_DOMAIN`) protected by HTTP Basic Auth configured from `demo/.env`.

## Running the Demo

```bash
cd demo
cp .env.example .env
# Edit .env and set DEMO_PASSWORD (and optionally DEMO_USER / DEMO_DOMAIN / DEMO_PRESET)

cp terraform/terraform.tfvars.example terraform/terraform.tfvars
# Set resource_group_id, operator_cidr (/32), and ssh_public_key_file

terraform -chdir=terraform init
terraform -chdir=terraform apply
./setup/prepare.sh
./setup/start.sh
```

`./setup/start.sh` defaults to `DEMO_PRESET=live` (`B=4, p=1.0, k=3, warmup=1`), runs end-to-end smoke checks (ODoH + CODoH queries, `/enclave-keys`, `/demo/stats`, and dashboard API), and prints the public `https://<client-ip-dashes>.sslip.io` URL. Because cache inserts and batch commits run asynchronously, watch the **Live Enclave & Batch Queue** panel (`4 / 4` queued → commit increment → `Cache Active`) between the miss, commit, and hit queries. To switch presets or reset the cache:

```bash
./setup/apply-params.sh --preset live
./setup/apply-params.sh --preset paper          # B=10, p=0.1, k=3, warmup=100
./setup/apply-params.sh --preset live --batch-size 8 --commit-prob 0.5
```

### Destroy

```bash
./setup/stop.sh
terraform -chdir=terraform destroy
```
