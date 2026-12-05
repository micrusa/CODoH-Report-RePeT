# CODoH Reproduction on IBM Cloud

**Report:** [Reproduction Report (PDF)](../reproduction_report/report-template.pdf)  
**Presentation:** [Project Presentation (PDF)](../presentations/CrucesSanchez-Miguel-CODoH-presentation-project.pdf)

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
| `./runs/table3.sh` | Table 2 | Slide 5 | End-to-end latency across C1–C5 (Cold, Zipf, Warm) |
| `./runs/table4.sh` | Table 3 | — | Cryptographic operations in plain and SGX modes (10k ops) |
| `./runs/table4_1M_ops.sh` | Table 4 | Slide 7 (top) | Cryptographic operations in plain and SGX modes (1M ops, warmup trial + 5 trials) |
| `./batch_runs/prepare_and_table4_1m_kernel_6_11.sh` | Table 5, Figure 1 | Slide 7 (bottom) | Installs Ubuntu 24.04 HWE kernel (`>= 6.11`, via `./setup/install_kernel_6_11.sh`), prepares nodes, and runs Table 4 (1M ops) |
| `./runs/table5.sh` | Table 6, Figure 2 | Slide 6 | Cache read latency (LRU vs. ORAM plain/SGX), 5 trials |
| `./runs/table6.sh` | Section 3.4 | — | Initial PathORAM vs. linear scan run (not tabulated due to 1 ms enclave clock step) |
| `./runs/table6_1M_ops.sh` | Table 7, Figure 3 | — | PathORAM vs. linear scan under SGX (1M ops, warmup trial + 5 trials) |
| `./runs/batch-size.sh` | Tables 8 & 10, Figure 4 | Slide 8 | C5 batch-size sweep (`B ∈ {10, 20, 50, 256}`, `p = 0.1`, 5 trials) |
| `./runs/batch-size-plus-probability.sh` | Tables 9 & 11, Figure 5 | Slides 9 & 10 | C5 batch-size sweep with constant insertion budget (`p = 1/B`, 5 trials) |

### Destroy

```bash
terraform -chdir=terraform destroy
```

## Results

| Report | Presentation | Description | Result Folder |
| --- | --- | --- | --- |
| Table 2 | Slide 5 | End-to-end latency (C1–C5; Slide 5: [`odoh-vs-codoh-original-vs-replication.png`](results/table3-e2e-20261120T143950Z-16482/plots/odoh-vs-codoh-original-vs-replication.png) via [`plot-table3-odoh-vs-codoh.py`](analysis/plot-table3-odoh-vs-codoh.py)) | [`results/table3-e2e-20261120T143950Z-16482/`](results/table3-e2e-20261120T143950Z-16482/) |
| Table 3 | — | Cryptographic operations (10k ops) | [`results/table4-crypto-20261120T133543Z-112714/`](results/table4-crypto-20261120T133543Z-112714/) |
| Table 4 | Slide 7 (top) | Cryptographic operations (1M ops, Linux 6.8; Slide 7: [`nonce-gen-plain-vs-sgx.png`](results/table4-1m-20261122T102039Z-33581/nonce-gen-plain-vs-sgx.png) via [`plot-nonce-sgx-vs-plain.py`](analysis/plot-nonce-sgx-vs-plain.py)) | [`results/table4-1m-20261122T102039Z-33581/`](results/table4-1m-20261122T102039Z-33581/) |
| Table 5, Figure 1 | Slide 7 (bottom) | Cryptographic operations (1M ops, Linux 7.0 HWE) & nonce comparison (Slide 7: [`nonce-gen-plain-vs-sgx.png`](results/table4-1m-20261127T183247Z-274340/nonce-gen-plain-vs-sgx.png) via [`plot-nonce-sgx-vs-plain.py`](analysis/plot-nonce-sgx-vs-plain.py)) | [`results/table4-1m-20261127T183247Z-274340/`](results/table4-1m-20261127T183247Z-274340/) |
| Table 6, Figure 2 | Slide 6 | Cache read latency (Slide 6: [`cache-read-og-vs-replication.png`](results/table5-cache-reads-20261122T111252Z-84017/cache-read-og-vs-replication.png) via [`plot-cache-read-og-vs-ours.py`](analysis/plot-cache-read-og-vs-ours.py)) | [`results/table5-cache-reads-20261122T111252Z-84017/`](results/table5-cache-reads-20261122T111252Z-84017/) |
| Section 3.4 | — | Initial PathORAM vs. linear scan (not tabulated) | [`results/table6-oram-vs-linear-scan-20261120T133701Z-113249/`](results/table6-oram-vs-linear-scan-20261120T133701Z-113249/) |
| Table 7, Figure 3 | — | PathORAM vs. linear scan (1M ops) | [`results/table6-1m-20261122T111409Z-84991/`](results/table6-1m-20261122T111409Z-84991/) |
| Tables 8 & 10, Figure 4 | Slide 8 | Batch-size latency & cache hit rates (`p = 0.1`; Slide 8: [`cache-hit-rates.png`](results/batch-size-comparison-20261121T090954Z-28651/cache-hit-rates.png)) | [`results/batch-size-comparison-20261121T090954Z-28651/`](results/batch-size-comparison-20261121T090954Z-28651/) (raw trials: `results/batch-size-c5-b*-trial*-20261121T090954Z-28651/`) |
| Tables 9 & 11, Figure 5 | Slides 9 & 10 | Batch-size latency & cache hit rates (`p = 1/B`; Slide 9: [`cache-hit-rates.png`](results/batch-size-plus-probability-comparison-20261122T161404Z-233772/cache-hit-rates.png); Slide 10: [`warm-latency-percentiles.png`](results/batch-size-plus-probability-comparison-20261122T161404Z-233772/warm-latency-percentiles.png) via [`plot-warm-latency-budget.py`](analysis/plot-warm-latency-budget.py) & [`warm-latency-cdf-zoomed.png`](results/batch-size-plus-probability-comparison-20261122T161404Z-233772/warm-latency-cdf-zoomed.png) via [`plot-warm-cdf-budget.py`](analysis/plot-warm-cdf-budget.py)) | [`results/batch-size-plus-probability-comparison-20261122T161404Z-233772/`](results/batch-size-plus-probability-comparison-20261122T161404Z-233772/) (raw trials: `results/batch-size-plus-probability-c5-b*-trial*-20261122T161404Z-233772/`) |
