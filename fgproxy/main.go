package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"syscall"
	"time"
)

const (
	maxRequestBody = 1 << 20
	studentHeader  = "X-QPC-Student"
)

type proxy struct {
	routes    *routeTable
	client    *http.Client
	studentID string
	bulkheads *bulkheads
}

func (p *proxy) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	headers := w.Header()
	headers.Set(studentHeader, p.studentID)
	headers.Set("Access-Control-Allow-Origin", "*")
	headers.Set("Access-Control-Expose-Headers", studentHeader+", Retry-After")
	headers.Set("Cache-Control", "no-store")

	if r.URL.Path == "/health" || r.URL.Path == "/routes" {
		if r.Method != http.MethodGet {
			headers.Set("Allow", "GET")
			writeError(w, http.StatusMethodNotAllowed, "Use GET for this endpoint.")
			return
		}
		if r.URL.Path == "/health" {
			writeJSON(w, http.StatusOK, map[string]string{"status": "ok"})
			return
		}
		writeJSON(w, http.StatusOK, map[string][]routeStatus{"routes": p.routes.list()})
		return
	}

	route, ok := p.routes.lookup(r.URL.Path)
	if !ok {
		writeError(w, http.StatusNotFound, "No route is configured for this path.")
		return
	}
	switch r.Method {
	case http.MethodOptions:
		headers.Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
		headers.Set("Access-Control-Allow-Headers", "Content-Type")
		w.WriteHeader(http.StatusNoContent)
	case http.MethodGet, http.MethodPost:
		if !p.bulkheads.tryAcquire(route.origin) {
			headers.Set("Retry-After", p.bulkheads.retryAfter)
			writeError(w, http.StatusServiceUnavailable, "The service is busy at its concurrency limit.")
			return
		}
		defer p.bulkheads.release(route.origin)
		p.forward(w, r, route)
	default:
		headers.Set("Allow", "GET, POST, OPTIONS")
		writeError(w, http.StatusMethodNotAllowed, "Use GET or POST for this route.")
	}
}

func (p *proxy) forward(w http.ResponseWriter, r *http.Request, route routeConfig) {
	body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, maxRequestBody))
	if err != nil {
		var tooLarge *http.MaxBytesError
		if errors.As(err, &tooLarge) {
			writeError(w, http.StatusRequestEntityTooLarge, "Request body exceeds 1 MiB.")
			return
		}
		writeError(w, http.StatusBadRequest, "Could not read the request body.")
		return
	}

	out, err := http.NewRequestWithContext(r.Context(), r.Method, route.Target, bytes.NewReader(body))
	if err != nil {
		log.Printf("Could not create upstream request for %s: %v", r.URL.Path, err)
		writeError(w, http.StatusBadGateway, "Could not forward to the configured backend.")
		return
	}
	out.URL.RawQuery = r.URL.RawQuery
	for _, name := range []string{"Content-Type", "Accept"} {
		if value := r.Header.Get(name); value != "" {
			out.Header.Set(name, value)
		}
	}

	response, err := p.client.Do(out)
	if err != nil {
		log.Printf("Request to backend for %s failed: %v", r.URL.Path, err)
		var networkError net.Error
		if errors.As(err, &networkError) && networkError.Timeout() {
			writeError(w, http.StatusGatewayTimeout, "The backend timed out.")
			return
		}
		writeError(w, http.StatusBadGateway, "The backend could not be reached.")
		return
	}
	defer response.Body.Close()

	if response.StatusCode >= 300 && response.StatusCode < 400 {
		writeError(w, http.StatusBadGateway, "The backend returned an unexpected redirect.")
		return
	}
	for _, name := range []string{"Content-Type", "Content-Encoding", "Retry-After"} {
		if value := response.Header.Get(name); value != "" {
			w.Header().Set(name, value)
		}
	}
	w.WriteHeader(response.StatusCode)
	if _, err := io.Copy(w, response.Body); err != nil {
		log.Printf("Response for %s interrupted: %v", r.URL.Path, err)
		// Abort the HTTP stream so a client cannot mistake a truncated reply for success.
		panic(http.ErrAbortHandler)
	}
}

func writeError(w http.ResponseWriter, status int, message string) {
	writeJSON(w, status, map[string]string{"error": message})
}

func writeJSON(w http.ResponseWriter, status int, body any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	if err := json.NewEncoder(w).Encode(body); err != nil {
		log.Printf("Could not write JSON: %v", err)
	}
}

func newClient(timeout time.Duration, transport *http.Transport) *http.Client {
	return &http.Client{
		Timeout:   timeout,
		Transport: transport,
		CheckRedirect: func(_ *http.Request, _ []*http.Request) error {
			return http.ErrUseLastResponse
		},
	}
}

func checkHealth(ctx context.Context, client *http.Client, table *routeTable) {
	// Reuse the result when several public paths share a health endpoint.
	statuses := make(map[string]string)
	for _, route := range table.list() {
		health, checked := statuses[route.HealthURL]
		if !checked {
			health = "down"
			request, err := http.NewRequestWithContext(ctx, http.MethodGet, route.HealthURL, nil)
			if err == nil {
				response, err := client.Do(request)
				if err == nil {
					if response.StatusCode >= 200 && response.StatusCode < 300 {
						health = "up"
					}
					response.Body.Close()
				}
			}
			statuses[route.HealthURL] = health
		}
		table.setHealth(route, health, time.Now().UTC())
	}
}

func probeBackends(ctx context.Context, client *http.Client, table *routeTable, interval time.Duration) {
	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	for {
		checkHealth(ctx, client, table)
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
		}
	}
}

func envOr(key, fallback string) string {
	if value := os.Getenv(key); value != "" {
		return value
	}
	return fallback
}

func secondsSetting(key, fallback string) int {
	value := envOr(key, fallback)
	seconds, err := strconv.Atoi(value)
	if err != nil || seconds < 1 || seconds > 3600 {
		log.Fatalf("%s must be an integer from 1 to 3600 seconds", key)
	}
	return seconds
}

func durationSetting(key, fallback string) time.Duration {
	return time.Duration(secondsSetting(key, fallback)) * time.Second
}

func main() {
	studentID := strings.TrimSpace(os.Getenv("QPC_STUDENT"))
	if studentID == "" || strings.ContainsAny(studentID, "\r\n") {
		log.Fatal("Set QPC_STUDENT to your student number")
	}
	file := envOr("ROUTES_FILE", "routes.json")
	data, err := os.ReadFile(file)
	if err != nil {
		log.Fatal(err)
	}
	config, err := parseRoutes(data)
	if err != nil {
		log.Fatalf("Invalid initial route configuration: %v", err)
	}
	table := &routeTable{}
	table.replace(config)
	limits, err := newBulkheads(envOr("BACKEND_CONCURRENCY_LIMITS", "{}"), secondsSetting("OVERLOAD_RETRY_AFTER_SECONDS", "2"))
	if err != nil {
		log.Fatalf("Invalid BACKEND_CONCURRENCY_LIMITS: %v", err)
	}

	port := envOr("PORT", "8080")
	timeout := durationSetting("UPSTREAM_TIMEOUT_SECONDS", "15")
	reloadInterval := durationSetting("RELOAD_INTERVAL_SECONDS", "2")
	probeInterval := durationSetting("HEALTH_INTERVAL_SECONDS", "5")
	probeTimeout := durationSetting("HEALTH_TIMEOUT_SECONDS", "2")
	transport := http.DefaultTransport.(*http.Transport).Clone()
	transport.Proxy = nil

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	go watchRoutes(ctx, file, reloadInterval, data, table)
	go probeBackends(ctx, newClient(probeTimeout, transport), table, probeInterval)

	server := &http.Server{
		Addr:              fmt.Sprintf(":%s", port),
		Handler:           &proxy{routes: table, client: newClient(timeout, transport), studentID: studentID, bulkheads: limits},
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       15 * time.Second,
		WriteTimeout:      20*time.Second + timeout,
		IdleTimeout:       30 * time.Second,
	}
	shutdownDone := make(chan struct{})
	go func() {
		defer close(shutdownDone)
		<-ctx.Done()
		shutdown, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		if err := server.Shutdown(shutdown); err != nil {
			log.Printf("Server shutdown: %v", err)
		}
	}()
	log.Printf("fgproxy listening on :%s with %d route(s)", port, len(config))
	if err := server.ListenAndServe(); !errors.Is(err, http.ErrServerClosed) {
		log.Fatal(err)
	}
	<-shutdownDone
}
