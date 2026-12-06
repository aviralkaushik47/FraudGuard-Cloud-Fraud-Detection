package main

import (
	"encoding/json"
	"fmt"
	"net"
	"net/url"
	"strconv"
	"strings"
	"sync"
)

const defaultBackendLimit = 4

type bulkheads struct {
	limits     map[string]int
	retryAfter string
	mu         sync.Mutex
	active     map[string]int
}

func newBulkheads(limitsJSON string, retryAfterSeconds int) (*bulkheads, error) {
	var configured map[string]int
	if err := json.Unmarshal([]byte(limitsJSON), &configured); err != nil {
		return nil, fmt.Errorf("expected an object mapping backend origins to limits: %w", err)
	}
	if configured == nil {
		return nil, fmt.Errorf("expected an object mapping backend origins to limits")
	}
	limits := make(map[string]int, len(configured))
	for value, limit := range configured {
		if !validBackendURL(value) || limit < 1 {
			return nil, fmt.Errorf("invalid backend origin or concurrency limit for %q", value)
		}
		u, _ := url.Parse(value)
		if u.Path != "" && u.Path != "/" {
			return nil, fmt.Errorf("backend origin %q must omit the route path", value)
		}
		origin := backendOrigin(u)
		if _, exists := limits[origin]; exists {
			return nil, fmt.Errorf("backend origin %q has more than one limit", value)
		}
		limits[origin] = limit
	}
	return &bulkheads{
		limits:     limits,
		retryAfter: strconv.Itoa(retryAfterSeconds),
		active:     make(map[string]int),
	}, nil
}

func backendOrigin(u *url.URL) string {
	port := u.Port()
	if port == "" {
		port = "80"
		if u.Scheme == "https" {
			port = "443"
		}
	}
	return u.Scheme + "://" + net.JoinHostPort(strings.ToLower(u.Hostname()), port)
}

func (b *bulkheads) tryAcquire(origin string) bool {
	limit, configured := b.limits[origin]
	if !configured {
		limit = defaultBackendLimit
	}

	b.mu.Lock()
	defer b.mu.Unlock()
	if b.active[origin] >= limit {
		return false
	}
	b.active[origin]++
	return true
}

func (b *bulkheads) release(origin string) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if b.active[origin] == 1 {
		delete(b.active, origin)
		return
	}
	b.active[origin]--
}
