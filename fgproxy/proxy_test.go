package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestParseRoutes(t *testing.T) {
	tests := map[string]string{
		"valid":        cfg("/screen", "http://backend"),
		"empty":        `{"routes":{}}`,
		"reserved":     cfg("/routes", "http://backend"),
		"missing host": cfg("/screen", "http://"),
		"credentials":  cfg("/screen", "http://secret@backend"),
		"trailing":     cfg("/screen", "http://backend") + "{}",
		"partial file": `{"routes":{`,
		"bad health":   `{"routes":{"/screen":{"target":"http://backend/screen","health_url":"http://other/health"}}}`,
	}
	for name, data := range tests {
		t.Run(name, func(t *testing.T) {
			_, err := parseRoutes([]byte(data))
			if (err == nil) != (name == "valid") {
				t.Fatalf("parseRoutes error = %v", err)
			}
		})
	}
}

func TestWatcherKeepsLastValidFile(t *testing.T) {
	path := filepath.Join(t.TempDir(), "routes.json")
	initial := writeConfig(t, path, cfg("/screen", "http://backend"))
	routes, err := parseRoutes(initial)
	if err != nil {
		t.Fatal(err)
	}
	table := &routeTable{}
	table.replace(routes)
	probed := table.list()[0]
	table.setHealth(probed, "up", time.Now())

	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() {
		defer close(done)
		watchRoutes(ctx, path, 5*time.Millisecond, initial, table)
	}()
	defer func() {
		cancel()
		<-done
	}()

	writeConfig(t, path, `{"routes":{`)
	time.Sleep(30 * time.Millisecond)
	if got, ok := table.lookup("/screen"); !ok || got.Target != "http://backend/screen" {
		t.Fatalf("invalid configuration replaced the active route: %+v", got)
	}

	writeConfig(t, path, cfg("/alias", "http://second"))
	deadline := time.Now().Add(2 * time.Second)
	for {
		if _, ok := table.lookup("/alias"); ok {
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("valid configuration was not reloaded")
		}
		time.Sleep(5 * time.Millisecond)
	}
	table.setHealth(probed, "down", time.Now())
	if rows := table.list(); len(rows) != 1 || rows[0].Path != "/alias" || rows[0].Health != "unknown" {
		t.Fatalf("unexpected route state after reload: %+v", rows)
	}
}

func cfg(route, origin string) string {
	return fmt.Sprintf(`{"routes":{%q:{"target":%q,"health_url":%q}}}`,
		route, origin+"/screen", origin+"/health")
}

func writeConfig(t *testing.T, path, config string) []byte {
	t.Helper()
	data := []byte(config)
	if err := os.WriteFile(path, data, 0600); err != nil {
		t.Fatal(err)
	}
	return data
}

func TestProxyHandling(t *testing.T) {
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/health" {
			w.WriteHeader(http.StatusOK)
			return
		}
		if r.URL.Path != "/screen" || r.URL.Query().Get("case") != "a+b" ||
			r.Method != http.MethodPost || r.Header.Get("Content-Type") != "application/json" {
			http.Error(w, "unexpected forwarded request", http.StatusBadRequest)
			return
		}
		var body map[string]string
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body["items"] != "5000-1234-UK" {
			http.Error(w, "unexpected forwarded body", http.StatusBadRequest)
			return
		}
		w.Header().Set(studentHeader, "upstream")
		writeError(w, http.StatusTooManyRequests, "upstream example error")
	}))
	defer upstream.Close()

	table := &routeTable{}
	routes, err := parseRoutes([]byte(cfg("/other", upstream.URL)))
	if err != nil {
		t.Fatal(err)
	}
	table.replace(routes)
	limits, err := newBulkheads("{}", 2)
	if err != nil {
		t.Fatal(err)
	}
	client := newClient(time.Second, http.DefaultTransport.(*http.Transport).Clone())
	checkHealth(context.Background(), client, table)
	handler := &proxy{studentID: "12345678", routes: table, client: client, bulkheads: limits}

	tests := []struct {
		method string
		path   string
		body   string
		status int
		want   string
	}{
		{"GET", "/health", "", 200, `"status":"ok"`},
		{"GET", "/routes", "", 200, `"health":"up"`},
		{"GET", "/missing", "", 404, `"error"`},
		{"PUT", "/other", "", 405, `"error"`},
		{"OPTIONS", "/other", "", 204, ""},
		{"POST", "/other", strings.Repeat("x", maxRequestBody+1), 413, `"error"`},
		{"POST", "/other?case=a%2Bb", `{"items":"5000-1234-UK"}`, 429, "upstream example error"},
	}
	for _, test := range tests {
		t.Run(fmt.Sprintf("%s %s %d", test.method, test.path, test.status), func(t *testing.T) {
			req := httptest.NewRequest(test.method, test.path, strings.NewReader(test.body))
			req.Header.Set("Content-Type", "application/json")
			response := httptest.NewRecorder()
			handler.ServeHTTP(response, req)
			if response.Code != test.status || !strings.Contains(response.Body.String(), test.want) {
				t.Fatalf("response = %d %s, expected %d containing %q",
					response.Code, response.Body.String(), test.status, test.want)
			}
			if id := response.Header().Get(studentHeader); id != "12345678" {
				t.Fatalf("student header = %q", id)
			}
		})
	}

	upstream.Close()
	checkHealth(context.Background(), client, table)
	if got := table.list()[0].Health; got != "down" {
		t.Fatalf("health of offline backend = %q", got)
	}
	response := httptest.NewRecorder()
	handler.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/other", nil))
	if response.Code != http.StatusBadGateway || response.Header().Get(studentHeader) != "12345678" {
		t.Fatalf("offline response = %d with headers %v", response.Code, response.Header())
	}
}
