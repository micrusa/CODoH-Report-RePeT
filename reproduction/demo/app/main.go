package main

import (
	"context"
	"crypto/rand"
	"crypto/tls"
	"embed"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"os/exec"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
)

//go:embed static/index.html
var staticFS embed.FS

var domainPattern = regexp.MustCompile(`^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*\.?$`)

var workloadDomains = []string{
	"example.com",
	"cloudflare.com",
	"wikipedia.org",
	"github.com",
	"iana.org",
	"mozilla.org",
	"kernel.org",
	"debian.org",
	"ethz.ch",
	"unibas.ch",
}

// --- OTLP/HTTP JSON minimal schema ---

type otlpRequest struct {
	ResourceSpans []struct {
		Resource struct {
			Attributes []otlpAttr `json:"attributes"`
		} `json:"resource"`
		ScopeSpans []struct {
			Spans []otlpSpan `json:"spans"`
		} `json:"scopeSpans"`
	} `json:"resourceSpans"`
}

type otlpAttr struct {
	Key   string `json:"key"`
	Value struct {
		StringValue *string  `json:"stringValue,omitempty"`
		BoolValue   *bool    `json:"boolValue,omitempty"`
		IntValue    *string  `json:"intValue,omitempty"`
		DoubleValue *float64 `json:"doubleValue,omitempty"`
	} `json:"value"`
}

type otlpSpan struct {
	TraceID           string     `json:"traceId"`
	SpanID            string     `json:"spanId"`
	ParentSpanID      string     `json:"parentSpanId"`
	Name              string     `json:"name"`
	StartTimeUnixNano string     `json:"startTimeUnixNano"`
	EndTimeUnixNano   string     `json:"endTimeUnixNano"`
	Attributes        []otlpAttr `json:"attributes"`
}

// --- Internal trace representation pushed to the dashboard ---

type Span struct {
	TraceID      string            `json:"traceId"`
	SpanID       string            `json:"spanId"`
	ParentSpanID string            `json:"parentSpanId,omitempty"`
	Service      string            `json:"service"`
	Name         string            `json:"name"`
	StartNs      int64             `json:"startNs"`
	EndNs        int64             `json:"endNs"`
	DurationMs   float64           `json:"durationMs"`
	Attrs        map[string]string `json:"attrs,omitempty"`
}

type Trace struct {
	TraceID      string  `json:"traceId"`
	Domain       string  `json:"domain"`
	Mode         string  `json:"mode"`
	Outcome      string  `json:"outcome"` // hit | miss | odoh | error | pending
	Error        string  `json:"error,omitempty"`
	Answer       string  `json:"answer,omitempty"`
	CoverDomains string  `json:"coverDomains,omitempty"`
	ClientMs     float64 `json:"clientMs"`
	FirstSeenNs  int64   `json:"firstSeenNs"`
	Spans        []Span  `json:"spans"`
}

func cloneTrace(tr *Trace) Trace {
	cp := *tr
	cp.Spans = make([]Span, len(tr.Spans))
	for i, sp := range tr.Spans {
		cpSp := sp
		if sp.Attrs != nil {
			cpSp.Attrs = make(map[string]string, len(sp.Attrs))
			for k, v := range sp.Attrs {
				cpSp.Attrs[k] = v
			}
		}
		cp.Spans[i] = cpSp
	}
	return cp
}

type Store struct {
	mu          sync.RWMutex
	traces      map[string]*Trace
	order       []string
	maxSize     int
	clearedAtNs int64
	subs        map[chan []byte]struct{}
}

func newStore(maxSize int) *Store {
	return &Store{
		traces:  make(map[string]*Trace),
		maxSize: maxSize,
		subs:    make(map[chan []byte]struct{}),
	}
}

func (s *Store) subscribe() chan []byte {
	ch := make(chan []byte, 128)
	s.mu.Lock()
	s.subs[ch] = struct{}{}
	s.mu.Unlock()
	return ch
}

func (s *Store) unsubscribe(ch chan []byte) {
	s.mu.Lock()
	delete(s.subs, ch)
	close(ch)
	s.mu.Unlock()
}

func (s *Store) broadcastLocked(tr *Trace) {
	payload, err := json.Marshal(cloneTrace(tr))
	if err != nil {
		return
	}
	for ch := range s.subs {
		select {
		case ch <- payload:
		default:
		}
	}
}

func (s *Store) ensureTraceLocked(traceID string, nowNs int64) *Trace {
	tr, ok := s.traces[traceID]
	if ok {
		return tr
	}
	tr = &Trace{
		TraceID:     traceID,
		Outcome:     "pending",
		Mode:        "codoh",
		FirstSeenNs: nowNs,
	}
	s.traces[traceID] = tr
	s.order = append(s.order, traceID)
	if len(s.order) > s.maxSize {
		evict := s.order[0]
		s.order = s.order[1:]
		delete(s.traces, evict)
	}
	return tr
}

func (s *Store) recordError(traceID, domain, mode, errMsg string, durMs float64) {
	s.mu.Lock()
	defer s.mu.Unlock()
	tr := s.ensureTraceLocked(traceID, time.Now().UnixNano())
	tr.Domain = strings.TrimSuffix(domain, ".")
	tr.Mode = mode
	tr.Outcome = "error"
	tr.Error = errMsg
	if tr.ClientMs == 0 {
		tr.ClientMs = durMs
	}
	s.broadcastLocked(tr)
}

func (s *Store) addSpans(spans []Span) {
	s.mu.Lock()
	defer s.mu.Unlock()
	touched := make(map[string]*Trace)
	for _, sp := range spans {
		if s.clearedAtNs > 0 && sp.StartNs < s.clearedAtNs {
			continue
		}
		tr := s.ensureTraceLocked(sp.TraceID, sp.StartNs)
		if sp.StartNs < tr.FirstSeenNs || tr.FirstSeenNs == 0 {
			tr.FirstSeenNs = sp.StartNs
		}
		replaced := false
		for i := range tr.Spans {
			if tr.Spans[i].SpanID == sp.SpanID {
				tr.Spans[i] = sp
				replaced = true
				break
			}
		}
		if !replaced {
			tr.Spans = append(tr.Spans, sp)
		}
		if d := sp.Attrs["dns.domain"]; d != "" {
			tr.Domain = strings.TrimSuffix(d, ".")
		} else if d := sp.Attrs["dns.question"]; d != "" && tr.Domain == "" {
			tr.Domain = strings.TrimSuffix(d, ".")
		}
		if m := sp.Attrs["codoh.mode"]; m != "" {
			tr.Mode = m
		}
		if ans := sp.Attrs["dns.answer"]; ans != "" {
			tr.Answer = ans
		}
		if cov := sp.Attrs["codoh.cover_domains"]; cov != "" {
			tr.CoverDomains = cov
		}
		if sp.Name == "client.query" {
			tr.ClientMs = sp.DurationMs
			if tr.Mode == "odoh" {
				tr.Outcome = "odoh"
			} else if sp.Attrs["codoh.cache_hit"] == "true" {
				tr.Outcome = "hit"
			} else if sp.Attrs["codoh.cache_hit"] == "false" {
				tr.Outcome = "miss"
			}
		}
		touched[tr.TraceID] = tr
	}
	for _, tr := range touched {
		sort.Slice(tr.Spans, func(i, j int) bool {
			return tr.Spans[i].StartNs < tr.Spans[j].StartNs
		})
		s.broadcastLocked(tr)
	}
}

func (s *Store) list() []Trace {
	s.mu.RLock()
	defer s.mu.RUnlock()
	out := make([]Trace, 0, len(s.order))
	for i := len(s.order) - 1; i >= 0; i-- {
		if tr, ok := s.traces[s.order[i]]; ok {
			out = append(out, cloneTrace(tr))
		}
	}
	return out
}

func (s *Store) clear() {
	s.mu.Lock()
	s.traces = make(map[string]*Trace)
	s.order = nil
	s.clearedAtNs = time.Now().UnixNano()
	s.mu.Unlock()
}

func attrMap(attrs []otlpAttr) map[string]string {
	if len(attrs) == 0 {
		return nil
	}
	m := make(map[string]string, len(attrs))
	for _, a := range attrs {
		switch {
		case a.Value.StringValue != nil:
			m[a.Key] = *a.Value.StringValue
		case a.Value.BoolValue != nil:
			m[a.Key] = strconv.FormatBool(*a.Value.BoolValue)
		case a.Value.IntValue != nil:
			m[a.Key] = *a.Value.IntValue
		case a.Value.DoubleValue != nil:
			m[a.Key] = strconv.FormatFloat(*a.Value.DoubleValue, 'f', 3, 64)
		}
	}
	return m
}

func parseNano(s string) int64 {
	v, _ := strconv.ParseInt(s, 10, 64)
	return v
}

func randHex(nBytes int) string {
	b := make([]byte, nBytes)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}

// --- Demo runner calling odoh-client locally on the Client VM ---

type Config struct {
	ClientBin       string
	ProxyAddr       string
	TargetAddr      string
	ODoHProxyAddr   string
	ODoHTargetAddr  string
	CertPath        string
	OTLPURL         string
	HostsJSON       string
	SGXMode         string
	Preset          string
	BatchSize       string
	CommitProb      string
	CoverCount      string
	WarmupThreshold string
	UIListen        string
	OTLPListen      string
}

func loadConfig() Config {
	env := func(k, def string) string {
		if v := strings.TrimSpace(os.Getenv(k)); v != "" {
			return v
		}
		return def
	}
	return Config{
		ClientBin:       env("DEMO_CLIENT_BIN", "/home/ubuntu/codoh-demo/artifact/repos/codoh-client/odoh-client"),
		ProxyAddr:       env("DEMO_PROXY_ADDR", "127.0.0.1:8080"),
		TargetAddr:      env("DEMO_TARGET_ADDR", "127.0.0.1:8443"),
		ODoHProxyAddr:   env("DEMO_ODOH_PROXY_ADDR", "127.0.0.1:9080"),
		ODoHTargetAddr:  env("DEMO_ODOH_TARGET_ADDR", "127.0.0.1:9443"),
		CertPath:        env("DEMO_CERT_PATH", "/home/ubuntu/codoh-demo/artifact/repos/coredns/localhost.pem"),
		OTLPURL:         env("DEMO_OTLP_ENDPOINT", "http://127.0.0.1:4318/v1/traces"),
		HostsJSON:       env("DEMO_HOSTS_JSON", "/home/ubuntu/codoh-demo/hosts.json"),
		SGXMode:         env("DEMO_SGX_MODE", "true"),
		Preset:          env("DEMO_PRESET", "live"),
		BatchSize:       env("CODOH_BATCH_SIZE", "4"),
		CommitProb:      env("CODOH_BATCH_COMMIT_PROB", "1.0"),
		CoverCount:      env("CODOH_COVER_COUNT", "3"),
		WarmupThreshold: env("CODOH_WARMUP_THRESHOLD", "1"),
		UIListen:        env("DEMO_UI_LISTEN", "127.0.0.1:8090"),
		OTLPListen:      env("DEMO_OTLP_LISTEN", ":4318"),
	}
}

type queryResult struct {
	TraceID    string  `json:"traceId"`
	Domain     string  `json:"domain"`
	Mode       string  `json:"mode"`
	CacheHit   bool    `json:"cacheHit"`
	DurationMs float64 `json:"durationMs"`
	Answer     string  `json:"answer"`
	Error      string  `json:"error,omitempty"`
}

func runClientQuery(ctx context.Context, cfg Config, store *Store, domain, mode string) queryResult {
	traceID := randHex(16)
	spanID := randHex(8)
	tp := fmt.Sprintf("00-%s-%s-01", traceID, spanID)

	fqdn := strings.TrimSuffix(domain, ".") + "."
	proxyAddr := cfg.ProxyAddr
	targetAddr := cfg.TargetAddr
	if mode == "odoh" {
		proxyAddr = cfg.ODoHProxyAddr
		targetAddr = cfg.ODoHTargetAddr
	} else {
		mode = "codoh"
	}

	args := []string{
		"odoh",
		"--proxy", proxyAddr,
		"--target", targetAddr,
		"--customcert", cfg.CertPath,
		"--domain", fqdn,
		"--dnstype", "A",
	}
	if mode == "codoh" {
		args = append(args, "--enclave")
	}

	start := time.Now()
	cmd := exec.CommandContext(ctx, cfg.ClientBin, args...)
	cmd.Env = append(os.Environ(),
		"DEMO_TRACEPARENT="+tp,
		"DEMO_OTLP_ENDPOINT="+cfg.OTLPURL,
	)
	out, err := cmd.CombinedOutput()
	durMs := float64(time.Since(start).Microseconds()) / 1000.0

	res := queryResult{
		TraceID:    traceID,
		Domain:     strings.TrimSuffix(domain, "."),
		Mode:       mode,
		DurationMs: durMs,
	}
	text := string(out)
	if strings.Contains(text, "[CACHE HIT]") || strings.Contains(text, "Cache HIT") {
		res.CacheHit = true
	}
	res.Answer = extractAnswer(text)
	if err != nil {
		res.Error = fmt.Sprintf("%v: %s", err, strings.TrimSpace(text))
		store.recordError(traceID, domain, mode, res.Error, durMs)
	}
	return res
}

func extractAnswer(output string) string {
	var ips []string
	for _, line := range strings.Split(output, "\n") {
		if strings.Contains(line, "\tIN\tA\t") {
			fields := strings.Fields(line)
			if len(fields) > 0 {
				ips = append(ips, fields[len(fields)-1])
			}
		}
	}
	if len(ips) > 0 {
		return strings.Join(ips, ", ")
	}
	return ""
}

func main() {
	cfg := loadConfig()
	store := newStore(50)
	proxyHTTP := &http.Client{
		Timeout: 2 * time.Second,
		Transport: &http.Transport{
			TLSClientConfig: &tls.Config{InsecureSkipVerify: true},
		},
	}

	// 1. OTLP/HTTP JSON receiver (port 4318, restricted to Proxy + Target + localhost)
	otlpMux := http.NewServeMux()
	otlpMux.HandleFunc("/v1/traces", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		body, err := io.ReadAll(io.LimitReader(r.Body, 4<<20))
		if err != nil {
			http.Error(w, "bad body", http.StatusBadRequest)
			return
		}
		var req otlpRequest
		if err := json.Unmarshal(body, &req); err != nil {
			http.Error(w, "invalid otlp json", http.StatusBadRequest)
			return
		}
		var parsed []Span
		for _, rs := range req.ResourceSpans {
			resAttrs := attrMap(rs.Resource.Attributes)
			svc := resAttrs["service.name"]
			if svc == "" {
				svc = "unknown"
			}
			for _, ss := range rs.ScopeSpans {
				for _, sp := range ss.Spans {
					if sp.TraceID == "" || sp.SpanID == "" {
						continue
					}
					startNs := parseNano(sp.StartTimeUnixNano)
					endNs := parseNano(sp.EndTimeUnixNano)
					durMs := float64(endNs-startNs) / 1e6
					if durMs < 0 {
						durMs = 0
					}
					parsed = append(parsed, Span{
						TraceID:      strings.ToLower(sp.TraceID),
						SpanID:       strings.ToLower(sp.SpanID),
						ParentSpanID: strings.ToLower(sp.ParentSpanID),
						Service:      svc,
						Name:         sp.Name,
						StartNs:      startNs,
						EndNs:        endNs,
						DurationMs:   durMs,
						Attrs:        attrMap(sp.Attributes),
					})
				}
			}
		}
		if len(parsed) > 0 {
			store.addSpans(parsed)
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{}`))
	})

	go func() {
		log.Printf("OTLP/HTTP JSON collector listening on %s", cfg.OTLPListen)
		if err := http.ListenAndServe(cfg.OTLPListen, otlpMux); err != nil {
			log.Fatalf("OTLP server error: %v", err)
		}
	}()

	// 2. Dashboard + API server (localhost:8090, fronted by Caddy with Basic Auth + HTTPS)
	uiMux := http.NewServeMux()
	uiMux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" {
			http.NotFound(w, r)
			return
		}
		data, err := staticFS.ReadFile("static/index.html")
		if err != nil {
			http.Error(w, "missing index.html", http.StatusInternalServerError)
			return
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		_, _ = w.Write(data)
	})

	uiMux.HandleFunc("/api/config", func(w http.ResponseWriter, r *http.Request) {
		hostsRaw, _ := os.ReadFile(cfg.HostsJSON)
		var hosts any
		_ = json.Unmarshal(hostsRaw, &hosts)
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{
			"hosts":           hosts,
			"sgxMode":         cfg.SGXMode == "true",
			"preset":          cfg.Preset,
			"batchSize":       cfg.BatchSize,
			"commitProb":      cfg.CommitProb,
			"coverCount":      cfg.CoverCount,
			"warmupThreshold": cfg.WarmupThreshold,
		})
	})

	uiMux.HandleFunc("/api/enclave-stats", func(w http.ResponseWriter, r *http.Request) {
		resp, err := proxyHTTP.Get("https://" + cfg.ProxyAddr + "/demo/stats")
		if err != nil {
			http.Error(w, err.Error(), http.StatusBadGateway)
			return
		}
		defer resp.Body.Close()
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(resp.StatusCode)
		_, _ = io.Copy(w, io.LimitReader(resp.Body, 1<<16))
	})

	uiMux.HandleFunc("/api/traces", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(store.list())
	})

	uiMux.HandleFunc("/api/clear", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		store.clear()
		w.WriteHeader(http.StatusNoContent)
	})

	uiMux.HandleFunc("/events", func(w http.ResponseWriter, r *http.Request) {
		flusher, ok := w.(http.Flusher)
		if !ok {
			http.Error(w, "streaming unsupported", http.StatusInternalServerError)
			return
		}
		w.Header().Set("Content-Type", "text/event-stream")
		w.Header().Set("Cache-Control", "no-cache")
		w.Header().Set("Connection", "keep-alive")
		w.Header().Set("X-Accel-Buffering", "no")

		ch := store.subscribe()
		defer store.unsubscribe(ch)

		_, _ = fmt.Fprintf(w, ": connected\n\n")
		flusher.Flush()

		ticker := time.NewTicker(15 * time.Second)
		defer ticker.Stop()
		for {
			select {
			case <-r.Context().Done():
				return
			case msg := <-ch:
				_, _ = fmt.Fprintf(w, "event: trace\ndata: %s\n\n", msg)
				flusher.Flush()
			case <-ticker.C:
				_, _ = fmt.Fprintf(w, ": keepalive\n\n")
				flusher.Flush()
			}
		}
	})

	uiMux.HandleFunc("/api/query", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		var body struct {
			Domain string `json:"domain"`
			Mode   string `json:"mode"`
		}
		if err := json.NewDecoder(io.LimitReader(r.Body, 4096)).Decode(&body); err != nil {
			http.Error(w, "invalid json", http.StatusBadRequest)
			return
		}
		domain := strings.TrimSpace(body.Domain)
		if domain == "" || len(domain) > 253 || !domainPattern.MatchString(domain) {
			http.Error(w, "invalid domain", http.StatusBadRequest)
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
		defer cancel()
		res := runClientQuery(ctx, cfg, store, domain, body.Mode)
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(res)
	})

	uiMux.HandleFunc("/api/workload", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		var body struct {
			Domain string `json:"domain"`
			Count  int    `json:"count"`
		}
		_ = json.NewDecoder(io.LimitReader(r.Body, 4096)).Decode(&body)
		if body.Count <= 0 || body.Count > 20 {
			body.Count = 5
		}
		targetDomain := strings.TrimSpace(body.Domain)
		if targetDomain != "" && !domainPattern.MatchString(targetDomain) {
			http.Error(w, "invalid domain", http.StatusBadRequest)
			return
		}

		ctx, cancel := context.WithTimeout(r.Context(), 60*time.Second)
		defer cancel()
		results := make([]queryResult, 0, body.Count)
		for i := 0; i < body.Count; i++ {
			d := workloadDomains[i%len(workloadDomains)]
			if i == 0 && targetDomain != "" {
				d = targetDomain
			}
			results = append(results, runClientQuery(ctx, cfg, store, d, "codoh"))
			time.Sleep(150 * time.Millisecond)
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(results)
	})

	log.Printf("Demo dashboard listening on %s", cfg.UIListen)
	if err := http.ListenAndServe(cfg.UIListen, uiMux); err != nil {
		log.Fatalf("UI server error: %v", err)
	}
}
