package main

import (
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestBulkheadConfiguration(t *testing.T) {
	tests := []string{
		`null`,
		`{"http://screening":0}`,
		`{"http://screening/screen":2}`,
		`{"http://screening":2,"http://SCREENING:80":3}`,
	}
	for _, value := range tests {
		if _, err := newBulkheads(value, 2); err == nil {
			t.Errorf("accepted invalid concurrency config %s", value)
		}
	}
}

func TestScreeningSaturationDoesNotBlockTally(t *testing.T) {
	started := make(chan struct{}, 2)
	unblock := make(chan struct{})
	var releaseOnce sync.Once
	finishUpstream := func() { releaseOnce.Do(func() { close(unblock) }) }
	screening := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		select {
		case started <- struct{}{}:
		default:
		}
		select {
		case <-unblock:
			writeJSON(w, http.StatusOK, map[string]int{"total_checked": 1})
		case <-r.Context().Done():
		}
	}))
	defer screening.Close()
	defer finishUpstream()
	tally := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, map[string]int{"total_checked": 1})
	}))
	defer tally.Close()

	config := fmt.Sprintf(`{"routes":{
		"/screen":{"target":%q,"health_url":%q},
		"/screen-demo":{"target":%q,"health_url":%q},
		"/tally":{"target":%q,"health_url":%q}}}`,
		screening.URL+"/screen", screening.URL+"/health",
		screening.URL+"/screen", screening.URL+"/health",
		tally.URL+"/tally", tally.URL+"/health")
	routes, err := parseRoutes([]byte(config))
	if err != nil {
		t.Fatal(err)
	}
	table := &routeTable{}
	table.replace(routes)
	limits, err := newBulkheads(fmt.Sprintf(`{%q:2,%q:4}`, screening.URL, tally.URL), 2)
	if err != nil {
		t.Fatal(err)
	}
	handler := &proxy{studentID: "12345678", routes: table, bulkheads: limits,
		client: newClient(5*time.Second, http.DefaultTransport.(*http.Transport).Clone())}
	post := func(path string) *httptest.ResponseRecorder {
		result := httptest.NewRecorder()
		handler.ServeHTTP(result, httptest.NewRequest(http.MethodPost, path, strings.NewReader(`{"items":"100-1234-UK"}`)))
		return result
	}
	completed := make(chan *httptest.ResponseRecorder, 2)
	for range 2 {
		go func() { completed <- post("/screen") }()
	}
	for range 2 {
		select {
		case <-started:
		case <-time.After(time.Second):
			t.Fatal("the admitted screening request did not reach its backend")
		}
	}

	// A route reload must not reset the in-flight count for that backend.
	table.replace(routes)
	for _, path := range []string{"/screen", "/screen-demo"} {
		response := post(path)
		if response.Code != http.StatusServiceUnavailable ||
			response.Header().Get("Retry-After") != "2" ||
			response.Header().Get(studentHeader) != "12345678" ||
			response.Header().Get("Content-Type") != "application/json" ||
			!strings.Contains(response.Body.String(), "concurrency limit") {
			t.Fatalf("%s: got %d %v %s", path, response.Code, response.Header(), response.Body.String())
		}
	}
	if got := post("/tally"); got.Code != http.StatusOK {
		t.Fatalf("tally while screening is saturated: %d %s", got.Code, got.Body.String())
	}
	finishUpstream()
	for range 2 {
		if response := <-completed; response.Code != http.StatusOK {
			t.Fatalf("admitted screening response: %d %s", response.Code, response.Body.String())
		}
	}
	if got := post("/screen-demo"); got.Code != http.StatusOK {
		t.Fatalf("screening slot was not released: %d %s", got.Code, got.Body.String())
	}
}
