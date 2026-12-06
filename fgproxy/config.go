package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/url"
	"os"
	"path"
	"sort"
	"strings"
	"sync"
	"time"
)

type routeConfig struct {
	Target    string `json:"target"`
	HealthURL string `json:"health_url"`
	origin    string
}

type routeStatus struct {
	Path string `json:"path"`
	routeConfig
	Health    string     `json:"health"`
	CheckedAt *time.Time `json:"checked_at,omitempty"`
}

type routeTable struct {
	mu     sync.RWMutex
	routes map[string]routeStatus
}

func parseRoutes(data []byte) (map[string]routeConfig, error) {
	var config struct {
		Routes map[string]routeConfig `json:"routes"`
	}
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&config); err != nil {
		return nil, err
	}
	if err := decoder.Decode(new(any)); err != io.EOF {
		return nil, fmt.Errorf("expected a single JSON object")
	}
	if len(config.Routes) == 0 {
		return nil, fmt.Errorf("at least one route is required")
	}
	for name, route := range config.Routes {
		if !strings.HasPrefix(name, "/") || path.Clean(name) != name ||
			strings.ContainsAny(name, "?#%\\ \t\r\n") || name == "/routes" || name == "/health" {
			return nil, fmt.Errorf("invalid or reserved route path %q", name)
		}
		if !validBackendURL(route.Target) || !validBackendURL(route.HealthURL) {
			return nil, fmt.Errorf("route %q needs valid HTTP target and health URLs", name)
		}
		target, _ := url.Parse(route.Target)
		health, _ := url.Parse(route.HealthURL)
		if target.Scheme != health.Scheme || target.Host != health.Host {
			return nil, fmt.Errorf("route %q must probe the same backend it forwards to", name)
		}
		route.origin = backendOrigin(target)
		config.Routes[name] = route
	}
	return config.Routes, nil
}

func validBackendURL(raw string) bool {
	u, err := url.Parse(raw)
	return err == nil && (u.Scheme == "http" || u.Scheme == "https") &&
		u.Hostname() != "" && u.User == nil && u.RawQuery == "" && !u.ForceQuery && u.Fragment == ""
}

func (t *routeTable) replace(routes map[string]routeConfig) {
	t.mu.Lock()
	defer t.mu.Unlock()

	next := make(map[string]routeStatus, len(routes))
	for name, config := range routes {
		current, ok := t.routes[name]
		if ok && current.routeConfig == config {
			next[name] = current
			continue
		}
		next[name] = routeStatus{Path: name, routeConfig: config, Health: "unknown"}
	}
	t.routes = next
}

func (t *routeTable) lookup(name string) (routeConfig, bool) {
	t.mu.RLock()
	defer t.mu.RUnlock()
	route, exists := t.routes[name]
	return route.routeConfig, exists
}

func (t *routeTable) list() []routeStatus {
	t.mu.RLock()
	defer t.mu.RUnlock()
	routes := make([]routeStatus, 0, len(t.routes))
	for _, route := range t.routes {
		routes = append(routes, route)
	}
	sort.Slice(routes, func(i, j int) bool { return routes[i].Path < routes[j].Path })
	return routes
}

func (t *routeTable) setHealth(probed routeStatus, health string, checkedAt time.Time) {
	t.mu.Lock()
	defer t.mu.Unlock()
	current, exists := t.routes[probed.Path]
	if exists && current.routeConfig == probed.routeConfig {
		current.Health = health
		current.CheckedAt = &checkedAt
		t.routes[probed.Path] = current
	}
}

func watchRoutes(ctx context.Context, file string, interval time.Duration, previous []byte, table *routeTable) {
	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	lastReadError := ""
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			candidate, err := os.ReadFile(file)
			if err != nil {
				if err.Error() != lastReadError {
					log.Printf("Cannot read routes file, keeping active routes: %v", err)
					lastReadError = err.Error()
				}
				continue
			}
			lastReadError = ""
			if bytes.Equal(candidate, previous) {
				continue
			}
			previous = candidate
			routes, err := parseRoutes(candidate)
			if err != nil {
				log.Printf("Invalid route configuration, keeping active routes: %v", err)
				continue
			}
			table.replace(routes)
			log.Printf("Loaded %d route(s) from %s", len(routes), file)
		}
	}
}
