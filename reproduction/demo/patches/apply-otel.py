#!/usr/bin/env python3
"""Apply lightweight stdlib OTLP/HTTP JSON tracing hooks and demo stats to CODoH + ODoH baseline."""

import sys
from pathlib import Path

OTEL_HELPER = '''package {pkg}

import (
\t"bytes"
\t"crypto/rand"
\t"encoding/hex"
\t"encoding/json"
\t"fmt"
\t"net/http"
\t"os"
\t"strconv"
\t"strings"
\t"time"
)

var demoOtlpClient = &http.Client{{Timeout: 2 * time.Second}}

func demoParseTraceparent(tp string) (traceID, parentID string) {{
\tparts := strings.Split(strings.TrimSpace(tp), "-")
\tif len(parts) >= 3 && len(parts[1]) == 32 && len(parts[2]) == 16 {{
\t\treturn strings.ToLower(parts[1]), strings.ToLower(parts[2])
\t}}
\treturn "", ""
}}

func demoRandSpanID() string {{
\tvar b [8]byte
\t_, _ = rand.Read(b[:])
\treturn hex.EncodeToString(b[:])
}}

func demoMakeTraceparent(traceID, spanID string) string {{
\tif traceID == "" || spanID == "" {{
\t\treturn ""
\t}}
\treturn fmt.Sprintf("00-%s-%s-01", traceID, spanID)
}}

func demoEmitSpan(sync bool, service, traceID, spanID, parentID, name string, start, end time.Time, attrs map[string]string) {{
\tendpoint := strings.TrimSpace(os.Getenv("DEMO_OTLP_ENDPOINT"))
\tif endpoint == "" || traceID == "" {{
\t\treturn
\t}}
\tif spanID == "" {{
\t\tspanID = demoRandSpanID()
\t}}
\tattrList := make([]map[string]any, 0, len(attrs))
\tfor k, v := range attrs {{
\t\tattrList = append(attrList, map[string]any{{
\t\t\t"key":   k,
\t\t\t"value": map[string]any{{"stringValue": v}},
\t\t}})
\t}}
\tpayload := map[string]any{{
\t\t"resourceSpans": []any{{
\t\t\tmap[string]any{{
\t\t\t\t"resource": map[string]any{{
\t\t\t\t\t"attributes": []any{{
\t\t\t\t\t\tmap[string]any{{"key": "service.name", "value": map[string]any{{"stringValue": service}}}},
\t\t\t\t\t}},
\t\t\t\t}},
\t\t\t\t"scopeSpans": []any{{
\t\t\t\t\tmap[string]any{{
\t\t\t\t\t\t"spans": []any{{
\t\t\t\t\t\t\tmap[string]any{{
\t\t\t\t\t\t\t\t"traceId":           traceID,
\t\t\t\t\t\t\t\t"spanId":            spanID,
\t\t\t\t\t\t\t\t"parentSpanId":      parentID,
\t\t\t\t\t\t\t\t"name":              name,
\t\t\t\t\t\t\t\t"startTimeUnixNano": strconv.FormatInt(start.UnixNano(), 10),
\t\t\t\t\t\t\t\t"endTimeUnixNano":   strconv.FormatInt(end.UnixNano(), 10),
\t\t\t\t\t\t\t\t"attributes":        attrList,
\t\t\t\t\t\t\t}},
\t\t\t\t\t\t}},
\t\t\t\t\t}},
\t\t\t\t}},
\t\t\t}},
\t\t}},
\t}}
\tbody, err := json.Marshal(payload)
\tif err != nil {{
\t\treturn
\t}}
\tsend := func() {{
\t\tresp, err := demoOtlpClient.Post(endpoint, "application/json", bytes.NewReader(body))
\t\tif err == nil {{
\t\t\tresp.Body.Close()
\t\t}}
\t}}
\tif sync {{
\t\tsend()
\t}} else {{
\t\tgo send()
\t}}
}}
'''


def replace_once(path: Path, old: str, new: str, marker: str):
    text = path.read_text()
    if marker in text:
        return
    if old not in text:
        raise SystemExit(f"Anchor not found in {path}: {old[:80]!r}")
    path.write_text(text.replace(old, new, 1))


def patch_client(client_dir: Path):
    commands_dir = client_dir / "commands"
    (commands_dir / "demo_otel.go").write_text(
        OTEL_HELPER.format(pkg="commands")
        + '''
func demoFormatAnswer(msg interface{ String() string }) string {
\tif msg == nil {
\t\treturn ""
\t}
\tvar ips []string
\tfor _, line := range strings.Split(msg.String(), "\\n") {
\t\tif strings.Contains(line, "\\tIN\\tA\\t") {
\t\t\tfields := strings.Fields(line)
\t\t\tif len(fields) > 0 {
\t\t\t\tips = append(ips, fields[len(fields)-1])
\t\t\t}
\t\t}
\t}
\treturn strings.Join(ips, ", ")
}
'''
    )
    req = commands_dir / "request.go"
    replace_once(req, '\t"strings"\n', '\t"strings"\n\t"time"\n', '\t"time"\n')
    replace_once(
        req,
        '\t// CODoH: Add Q_E header (base64-encoded HPKE-encrypted query for enclave)\n'
        '\tif qeHeader != "" {\n'
        '\t\treq.Header.Set("X-CoDOH-Query", qeHeader)\n'
        '\t}\n',
        '\t// CODoH: Add Q_E header (base64-encoded HPKE-encrypted query for enclave)\n'
        '\tif qeHeader != "" {\n'
        '\t\treq.Header.Set("X-CoDOH-Query", qeHeader)\n'
        '\t}\n'
        '\tif tp := os.Getenv("DEMO_TRACEPARENT"); tp != "" {\n'
        '\t\treq.Header.Set("traceparent", tp)\n'
        '\t}\n',
        'DEMO_TRACEPARENT',
    )
    replace_once(
        req,
        '\t// Standard ODoH\n'
        '\todohMessage, err := resolveObliviousQuery(odohQuery, useproxy, targetName, proxy, &client)\n'
        '\tif err != nil {\n'
        '\t\tfmt.Println(err)\n'
        '\t\treturn err\n'
        '\t}\n\n'
        '\tdnsResponse, err := validateEncryptedResponse(odohMessage, queryContext)\n'
        '\tif err != nil {\n'
        '\t\tfmt.Println(err)\n'
        '\t\treturn err\n'
        '\t}\n\n'
        '\tfmt.Println(dnsResponse)\n',
        '\t// Standard ODoH\n'
        '\todohStart := time.Now()\n'
        '\todohMessage, err := resolveObliviousQuery(odohQuery, useproxy, targetName, proxy, &client)\n'
        '\tif err != nil {\n'
        '\t\tfmt.Println(err)\n'
        '\t\treturn err\n'
        '\t}\n\n'
        '\tdnsResponse, err := validateEncryptedResponse(odohMessage, queryContext)\n'
        '\tif err != nil {\n'
        '\t\tfmt.Println(err)\n'
        '\t\treturn err\n'
        '\t}\n'
        '\tif tid, sid := demoParseTraceparent(os.Getenv("DEMO_TRACEPARENT")); tid != "" {\n'
        '\t\tdemoEmitSpan(true, "codoh-client", tid, sid, "", "client.query", odohStart, time.Now(), map[string]string{\n'
        '\t\t\t"dns.domain":      domainName,\n'
        '\t\t\t"codoh.mode":      "odoh",\n'
        '\t\t\t"codoh.cache_hit": "false",\n'
        '\t\t\t"dns.answer":      demoFormatAnswer(dnsResponse),\n'
        '\t\t})\n'
        '\t}\n\n'
        '\tfmt.Println(dnsResponse)\n',
        'odohStart := time.Now()',
    )
    replace_once(
        req,
        '\t// Send request (pass EnclaveState for rotation handling)\n'
        '\tresult, err := resolveObliviousQueryWithEnclave(\n',
        '\tcodohStart := time.Now()\n'
        '\t// Send request (pass EnclaveState for rotation handling)\n'
        '\tresult, err := resolveObliviousQueryWithEnclave(\n',
        'codohStart := time.Now()',
    )
    replace_once(
        req,
        '\tif result.CacheHit {\n'
        '\t\tfmt.Println("[CACHE HIT]")\n'
        '\t} else {\n'
        '\t\tfmt.Println("[CACHE MISS]")\n'
        '\t}\n'
        '\tfmt.Println(dnsResponse)\n',
        '\tif tid, sid := demoParseTraceparent(os.Getenv("DEMO_TRACEPARENT")); tid != "" {\n'
        '\t\thitStr := "false"\n'
        '\t\tif result.CacheHit {\n'
        '\t\t\thitStr = "true"\n'
        '\t\t}\n'
        '\t\tdemoEmitSpan(true, "codoh-client", tid, sid, "", "client.query", codohStart, time.Now(), map[string]string{\n'
        '\t\t\t"dns.domain":      domainName,\n'
        '\t\t\t"codoh.mode":      "codoh",\n'
        '\t\t\t"codoh.cache_hit": hitStr,\n'
        '\t\t\t"dns.answer":      demoFormatAnswer(dnsResponse),\n'
        '\t\t})\n'
        '\t}\n'
        '\tif result.CacheHit {\n'
        '\t\tfmt.Println("[CACHE HIT]")\n'
        '\t} else {\n'
        '\t\tfmt.Println("[CACHE MISS]")\n'
        '\t}\n'
        '\tfmt.Println(dnsResponse)\n',
        'codohStart, time.Now()',
    )


def patch_enclave(coredns_dir: Path):
    main_go = coredns_dir / "enclave" / "cmd" / "main.go"
    replace_once(
        main_go,
        'type healthStats struct {\n'
        '\tStartedAt             string `json:"started_at"`\n'
        '\tQueueDepth            int    `json:"queue_depth"`\n'
        '\tTotalCommits          int64  `json:"total_commits"`\n'
        '\tTotalEntriesCommitted int64  `json:"total_entries_committed"`\n'
        '}\n\n'
        'func (h *EnclaveHandler) HandleHealth() *enclave.BinaryResponse {\n'
        '\tstats := healthStats{\n'
        '\t\tStartedAt:             h.startedAt,\n'
        '\t\tQueueDepth:            h.insertionQueue.Len(),\n'
        '\t\tTotalCommits:          h.totalCommits.Load(),\n'
        '\t\tTotalEntriesCommitted: h.totalEntriesCommitted.Load(),\n'
        '\t}\n',
        'type healthStats struct {\n'
        '\tStartedAt             string  `json:"started_at"`\n'
        '\tQueueDepth            int     `json:"queue_depth"`\n'
        '\tTotalCommits          int64   `json:"total_commits"`\n'
        '\tTotalEntriesCommitted int64   `json:"total_entries_committed"`\n'
        '\tCacheSize             int     `json:"cache_size"`\n'
        '\tWarmupThreshold       int     `json:"warmup_threshold"`\n'
        '\tDefensiveMode         bool    `json:"defensive_mode"`\n'
        '\tBatchSize             int     `json:"batch_size"`\n'
        '\tCommitProb            float64 `json:"commit_prob"`\n'
        '}\n\n'
        'func (h *EnclaveHandler) HandleHealth() *enclave.BinaryResponse {\n'
        '\th.mu.Lock()\n'
        '\tdefensive := h.defensiveMode\n'
        '\th.mu.Unlock()\n'
        '\tstats := healthStats{\n'
        '\t\tStartedAt:             h.startedAt,\n'
        '\t\tQueueDepth:            h.insertionQueue.Len(),\n'
        '\t\tTotalCommits:          h.totalCommits.Load(),\n'
        '\t\tTotalEntriesCommitted: h.totalEntriesCommitted.Load(),\n'
        '\t\tCacheSize:             h.cache.Size(),\n'
        '\t\tWarmupThreshold:       h.warmupThreshold,\n'
        '\t\tDefensiveMode:         defensive,\n'
        '\t\tBatchSize:             h.batchSize,\n'
        '\t\tCommitProb:            h.batchCommitProb,\n'
        '\t}\n',
        'json:"defensive_mode"',
    )


def patch_proxy(coredns_dir: Path):
    patch_enclave(coredns_dir)

    proxy_dir = coredns_dir / "plugin" / "codohproxy"
    (proxy_dir / "demo_otel.go").write_text(OTEL_HELPER.format(pkg="codohproxy"))

    enc_client = proxy_dir / "enclave_client.go"
    replace_once(
        enc_client,
        '// CheckHealth checks if the enclave is responding.\n'
        'func (c *EnclaveClient) CheckHealth() error {\n',
        '// GetHealthPayload returns the raw JSON health stats payload from the enclave.\n'
        'func (c *EnclaveClient) GetHealthPayload() ([]byte, error) {\n'
        '\tresp, err := c.sendBinaryRequest(enclave.BinMsgHealth, nil)\n'
        '\tif err != nil {\n'
        '\t\tc.setHealthy(false)\n'
        '\t\treturn nil, err\n'
        '\t}\n'
        '\tif resp.Status != enclave.BinStatusOK {\n'
        '\t\tc.setHealthy(false)\n'
        '\t\treturn nil, fmt.Errorf("health check failed: %s", string(resp.Payload))\n'
        '\t}\n'
        '\tc.setHealthy(true)\n'
        '\treturn resp.Payload, nil\n'
        '}\n\n'
        '// CheckHealth checks if the enclave is responding.\n'
        'func (c *EnclaveClient) CheckHealth() error {\n',
        'func (c *EnclaveClient) GetHealthPayload()',
    )

    proxy = proxy_dir / "proxy.go"
    replace_once(
        proxy,
        '\tif p.enclaveEnabled {\n'
        '\t\tp.mux.HandleFunc("/enclave-keys", p.enclaveKeysHandler)\n'
        '\t\tp.mux.HandleFunc("/cache-insert", p.cacheInsertHandler)\n'
        '\t\tlog.Infof("Registered /enclave-keys and /cache-insert endpoints")\n'
        '\t}\n',
        '\tif p.enclaveEnabled {\n'
        '\t\tp.mux.HandleFunc("/enclave-keys", p.enclaveKeysHandler)\n'
        '\t\tp.mux.HandleFunc("/cache-insert", p.cacheInsertHandler)\n'
        '\t\tp.mux.HandleFunc("/demo/stats", p.demoStatsHandler)\n'
        '\t\tlog.Infof("Registered /enclave-keys, /cache-insert, and /demo/stats endpoints")\n'
        '\t}\n',
        'p.demoStatsHandler',
    )
    replace_once(
        proxy,
        'func (p *odohProxy) healthHandler(w http.ResponseWriter, r *http.Request) {\n'
        '\tw.WriteHeader(http.StatusOK)\n'
        '\tio.WriteString(w, "OK")\n'
        '}\n',
        'func (p *odohProxy) healthHandler(w http.ResponseWriter, r *http.Request) {\n'
        '\tw.WriteHeader(http.StatusOK)\n'
        '\tio.WriteString(w, "OK")\n'
        '}\n\n'
        'func (p *odohProxy) demoStatsHandler(w http.ResponseWriter, r *http.Request) {\n'
        '\tif p.enclaveClient == nil {\n'
        '\t\thttp.Error(w, "Enclave not configured", http.StatusServiceUnavailable)\n'
        '\t\treturn\n'
        '\t}\n'
        '\tpayload, err := p.enclaveClient.GetHealthPayload()\n'
        '\tif err != nil {\n'
        '\t\thttp.Error(w, err.Error(), http.StatusServiceUnavailable)\n'
        '\t\treturn\n'
        '\t}\n'
        '\tw.Header().Set("Content-Type", "application/json")\n'
        '\tw.WriteHeader(http.StatusOK)\n'
        '\tw.Write(payload)\n'
        '}\n',
        'func (p *odohProxy) demoStatsHandler',
    )
    replace_once(
        proxy,
        '\t// Read Q_E from header (base64-encoded)\n'
        '\tqeHeader := r.Header.Get("X-CoDOH-Query")\n',
        '\ttraceID, parentSpanID := demoParseTraceparent(r.Header.Get("traceparent"))\n'
        '\tproxySpanID := demoRandSpanID()\n'
        '\t// Read Q_E from header (base64-encoded)\n'
        '\tqeHeader := r.Header.Get("X-CoDOH-Query")\n',
        'proxySpanID := demoRandSpanID()',
    )
    replace_once(
        proxy,
        '\t// Goroutine A: send Q_E to enclave (~1ms)\n'
        '\tgo func() {\n'
        '\t\tt0 := time.Now()\n'
        '\t\tresp, err := p.enclaveClient.ProcessQE(qeBytes)\n'
        '\t\tenclaveCh <- enclaveResult{resp, err, time.Since(t0)}\n'
        '\t}()\n',
        '\t// Goroutine A: send Q_E to enclave (~1ms)\n'
        '\tgo func() {\n'
        '\t\tt0 := time.Now()\n'
        '\t\tresp, err := p.enclaveClient.ProcessQE(qeBytes)\n'
        '\t\tdemoEmitSpan(false, "codoh-proxy", traceID, demoRandSpanID(), proxySpanID, "proxy.enclave_ipc", t0, time.Now(), nil)\n'
        '\t\tenclaveCh <- enclaveResult{resp, err, time.Since(t0)}\n'
        '\t}()\n',
        '"proxy.enclave_ipc"',
    )
    replace_once(
        proxy,
        '\t\treq.Header.Set("Content-Type", odohContentType)\n',
        '\t\treq.Header.Set("Content-Type", odohContentType)\n'
        '\t\tfwdSpanID := demoRandSpanID()\n'
        '\t\tif tp := demoMakeTraceparent(traceID, fwdSpanID); tp != "" {\n'
        '\t\t\treq.Header.Set("traceparent", tp)\n'
        '\t\t}\n',
        'fwdSpanID := demoRandSpanID()',
    )
    replace_once(
        proxy,
        '\t\trespBody, err := io.ReadAll(resp.Body)\n'
        '\t\ttargetCh <- targetResult{resp: resp, body: respBody, err: err, dur: time.Since(t0)}\n',
        '\t\trespBody, err := io.ReadAll(resp.Body)\n'
        '\t\tdemoEmitSpan(false, "codoh-proxy", traceID, fwdSpanID, proxySpanID, "proxy.forward_target", t0, time.Now(), nil)\n'
        '\t\ttargetCh <- targetResult{resp: resp, body: respBody, err: err, dur: time.Since(t0)}\n',
        '"proxy.forward_target"',
    )
    replace_once(
        proxy,
        '\tproxyLatencySeconds.Observe(time.Since(start).Seconds())\n}\n\n// forwardToTarget',
        '\tdemoEmitSpan(false, "codoh-proxy", traceID, proxySpanID, parentSpanID, "proxy.handle", start, time.Now(), map[string]string{"codoh.mode": "codoh"})\n'
        '\tproxyLatencySeconds.Observe(time.Since(start).Seconds())\n}\n\n// forwardToTarget',
        '"proxy.handle"',
    )
    replace_once(
        proxy,
        '\tif err := p.enclaveClient.StoreCacheInsert(blobBytes, sigBytes); err != nil {\n',
        '\tinsStart := time.Now()\n'
        '\tif err := p.enclaveClient.StoreCacheInsert(blobBytes, sigBytes); err != nil {\n',
        'insStart := time.Now()',
    )
    replace_once(
        proxy,
        '\tw.WriteHeader(http.StatusOK)\n}\n\n// resolveTargetURL',
        '\tif tid, pid := demoParseTraceparent(r.Header.Get("traceparent")); tid != "" {\n'
        '\t\tdemoEmitSpan(false, "codoh-proxy", tid, demoRandSpanID(), pid, "proxy.cache_insert", insStart, time.Now(), nil)\n'
        '\t}\n'
        '\tw.WriteHeader(http.StatusOK)\n}\n\n// resolveTargetURL',
        '"proxy.cache_insert"',
    )

    # Also instrument baseline ODoH proxy (plugin/odohproxy)
    odoh_proxy_dir = coredns_dir / "plugin" / "odohproxy"
    (odoh_proxy_dir / "demo_otel.go").write_text(OTEL_HELPER.format(pkg="odohproxy"))
    odoh_proxy = odoh_proxy_dir / "proxy.go"
    replace_once(
        odoh_proxy,
        '\treq.Header.Set("Content-Type", odohContentType)\n\n'
        '\tresp, err := p.client.Do(req)\n',
        '\treq.Header.Set("Content-Type", odohContentType)\n'
        '\ttraceID, parentSpanID := demoParseTraceparent(r.Header.Get("traceparent"))\n'
        '\tfwdSpanID := demoRandSpanID()\n'
        '\tif tp := demoMakeTraceparent(traceID, fwdSpanID); tp != "" {\n'
        '\t\treq.Header.Set("traceparent", tp)\n'
        '\t}\n\n'
        '\tresp, err := p.client.Do(req)\n',
        'fwdSpanID := demoRandSpanID()',
    )
    replace_once(
        odoh_proxy,
        '\tproxyRequestsTotal.WithLabelValues("success").Inc()\n'
        '\tproxyLatencySeconds.Observe(time.Since(start).Seconds())\n',
        '\tdemoEmitSpan(false, "codoh-proxy", traceID, fwdSpanID, parentSpanID, "proxy.forward_target", start, time.Now(), map[string]string{"codoh.mode": "odoh"})\n'
        '\tproxyRequestsTotal.WithLabelValues("success").Inc()\n'
        '\tproxyLatencySeconds.Observe(time.Since(start).Seconds())\n',
        '"proxy.forward_target"',
    )


def patch_target(coredns_dir: Path):
    target_dir = coredns_dir / "plugin" / "codohtarget"
    (target_dir / "demo_otel.go").write_text(OTEL_HELPER.format(pkg="codohtarget"))
    target = target_dir / "target.go"

    replace_once(target, '\t"strconv"\n', '\t"strconv"\n\t"strings"\n', '\t"strings"\n')
    replace_once(
        target,
        '\tstart := time.Now()\n',
        '\tstart := time.Now()\n'
        '\ttraceID, parentSpanID := demoParseTraceparent(r.Header.Get("traceparent"))\n'
        '\ttargetSpanID := demoRandSpanID()\n',
        'targetSpanID := demoRandSpanID()',
    )
    replace_once(
        target,
        '\ttargetDecryptSeconds.Observe(time.Since(decryptStart).Seconds())\n',
        '\ttargetDecryptSeconds.Observe(time.Since(decryptStart).Seconds())\n'
        '\tdemoEmitSpan(false, "codoh-target", traceID, demoRandSpanID(), targetSpanID, "target.decrypt", decryptStart, time.Now(), nil)\n',
        '"target.decrypt"',
    )
    replace_once(
        target,
        '\ttargetResolutionSeconds.Observe(time.Since(resolveStart).Seconds())\n',
        '\ttargetResolutionSeconds.Observe(time.Since(resolveStart).Seconds())\n'
        '\tqname := ""\n'
        '\tif len(dnsQuery.Question) > 0 {\n'
        '\t\tqname = dnsQuery.Question[0].Name\n'
        '\t}\n'
        '\tdemoEmitSpan(false, "codoh-target", traceID, demoRandSpanID(), targetSpanID, "target.unbound_resolve", resolveStart, time.Now(), map[string]string{"dns.question": qname})\n',
        '"target.unbound_resolve"',
    )
    replace_once(
        target,
        '\ttargetEncryptSeconds.Observe(time.Since(encryptStart).Seconds())\n',
        '\ttargetEncryptSeconds.Observe(time.Since(encryptStart).Seconds())\n'
        '\tdemoEmitSpan(false, "codoh-target", traceID, demoRandSpanID(), targetSpanID, "target.encrypt", encryptStart, time.Now(), nil)\n',
        '"target.encrypt"',
    )
    replace_once(
        target,
        '\ttargetRequestsTotal.WithLabelValues("success").Inc()\n'
        '\ttargetLatencySeconds.Observe(time.Since(start).Seconds())\n',
        '\tdemoEmitSpan(false, "codoh-target", traceID, targetSpanID, parentSpanID, "target.handle", start, time.Now(), nil)\n'
        '\ttargetRequestsTotal.WithLabelValues("success").Inc()\n'
        '\ttargetLatencySeconds.Observe(time.Since(start).Seconds())\n',
        '"target.handle"',
    )
    replace_once(
        target,
        '\t\t\tgo t.prepareCacheInsert(pubKeyBytes, dnsQuery, packedResponse, ttl)\n',
        '\t\t\tgo t.prepareCacheInsert(pubKeyBytes, dnsQuery, packedResponse, ttl, traceID, targetSpanID)\n',
        'traceID, targetSpanID)',
    )
    replace_once(
        target,
        'func (t *odohTarget) prepareCacheInsert(pubKeyBytes []byte, dnsQuery *dns.Msg, packedResponse []byte, ttl uint32) {',
        'func (t *odohTarget) prepareCacheInsert(pubKeyBytes []byte, dnsQuery *dns.Msg, packedResponse []byte, ttl uint32, traceID, parentSpanID string) {',
        'traceID, parentSpanID string)',
    )
    replace_once(
        target,
        '\t\tcoverDomains := t.coverSampler.Sample(t.coverCount, q.Name)\n'
        '\t\tresolved := t.coverResolver.Resolve(context.Background(), coverDomains)\n',
        '\t\tcoverStart := time.Now()\n'
        '\t\tcoverDomains := t.coverSampler.Sample(t.coverCount, q.Name)\n'
        '\t\tresolved := t.coverResolver.Resolve(context.Background(), coverDomains)\n'
        '\t\tresolvedNames := make([]string, 0, len(resolved))\n'
        '\t\tfor _, rc := range resolved {\n'
        '\t\t\tresolvedNames = append(resolvedNames, rc.Domain)\n'
        '\t\t}\n'
        '\t\tdemoEmitSpan(false, "codoh-target", traceID, demoRandSpanID(), parentSpanID, "target.cover_resolve", coverStart, time.Now(), map[string]string{\n'
        '\t\t\t"codoh.cover_sampled":  strings.Join(coverDomains, ", "),\n'
        '\t\t\t"codoh.cover_domains":  strings.Join(resolvedNames, ", "),\n'
        '\t\t})\n',
        '"target.cover_resolve"',
    )
    replace_once(
        target,
        '\tresp, err := t.callbackClient.Post(t.proxyCallbackURL+"/cache-insert", "application/json", bytes.NewReader(jsonBody))\n',
        '\tcbStart := time.Now()\n'
        '\tcbSpanID := demoRandSpanID()\n'
        '\tcbReq, err := http.NewRequest(http.MethodPost, t.proxyCallbackURL+"/cache-insert", bytes.NewReader(jsonBody))\n'
        '\tif err != nil {\n'
        '\t\tlog.Warningf("Failed to build cache-insert request: %v", err)\n'
        '\t\treturn\n'
        '\t}\n'
        '\tcbReq.Header.Set("Content-Type", "application/json")\n'
        '\tif tp := demoMakeTraceparent(traceID, cbSpanID); tp != "" {\n'
        '\t\tcbReq.Header.Set("traceparent", tp)\n'
        '\t}\n'
        '\tresp, err := t.callbackClient.Do(cbReq)\n'
        '\tdemoEmitSpan(false, "codoh-target", traceID, cbSpanID, parentSpanID, "target.cache_insert_callback", cbStart, time.Now(), nil)\n',
        '"target.cache_insert_callback"',
    )

    # Also instrument baseline ODoH target (plugin/odohtarget)
    odoh_target_dir = coredns_dir / "plugin" / "odohtarget"
    (odoh_target_dir / "demo_otel.go").write_text(OTEL_HELPER.format(pkg="odohtarget"))
    odoh_target = odoh_target_dir / "target.go"
    replace_once(
        odoh_target,
        '\tstart := time.Now()\n',
        '\tstart := time.Now()\n'
        '\ttraceID, parentSpanID := demoParseTraceparent(r.Header.Get("traceparent"))\n'
        '\ttargetSpanID := demoRandSpanID()\n',
        'targetSpanID := demoRandSpanID()',
    )
    replace_once(
        odoh_target,
        '\ttargetDecryptSeconds.Observe(time.Since(decryptStart).Seconds())\n',
        '\ttargetDecryptSeconds.Observe(time.Since(decryptStart).Seconds())\n'
        '\tdemoEmitSpan(false, "codoh-target", traceID, demoRandSpanID(), targetSpanID, "target.decrypt", decryptStart, time.Now(), nil)\n',
        '"target.decrypt"',
    )
    replace_once(
        odoh_target,
        '\ttargetResolutionSeconds.Observe(time.Since(resolveStart).Seconds())\n',
        '\ttargetResolutionSeconds.Observe(time.Since(resolveStart).Seconds())\n'
        '\tqname := ""\n'
        '\tif len(dnsQuery.Question) > 0 {\n'
        '\t\tqname = dnsQuery.Question[0].Name\n'
        '\t}\n'
        '\tdemoEmitSpan(false, "codoh-target", traceID, demoRandSpanID(), targetSpanID, "target.unbound_resolve", resolveStart, time.Now(), map[string]string{"dns.question": qname})\n',
        '"target.unbound_resolve"',
    )
    replace_once(
        odoh_target,
        '\ttargetEncryptSeconds.Observe(time.Since(encryptStart).Seconds())\n',
        '\ttargetEncryptSeconds.Observe(time.Since(encryptStart).Seconds())\n'
        '\tdemoEmitSpan(false, "codoh-target", traceID, demoRandSpanID(), targetSpanID, "target.encrypt", encryptStart, time.Now(), nil)\n',
        '"target.encrypt"',
    )
    replace_once(
        odoh_target,
        '\ttargetRequestsTotal.WithLabelValues("success").Inc()\n'
        '\ttargetLatencySeconds.Observe(time.Since(start).Seconds())\n',
        '\tdemoEmitSpan(false, "codoh-target", traceID, targetSpanID, parentSpanID, "target.handle", start, time.Now(), map[string]string{"codoh.mode": "odoh"})\n'
        '\ttargetRequestsTotal.WithLabelValues("success").Inc()\n'
        '\ttargetLatencySeconds.Observe(time.Since(start).Seconds())\n',
        '"target.handle"',
    )


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: apply-otel.py <client|proxy|target> <artifact_dir>")
    role, artifact = sys.argv[1], Path(sys.argv[2])
    if role == "client":
        patch_client(artifact / "repos" / "codoh-client")
    elif role == "proxy":
        patch_proxy(artifact / "repos" / "coredns")
    elif role == "target":
        patch_target(artifact / "repos" / "coredns")
    else:
        raise SystemExit(f"Unknown role: {role}")
    print(f"Applied OTel demo hooks for {role}")


if __name__ == "__main__":
    main()
