package main

import (
	"encoding/json"
	"errors"
	"io"
	"log"
	"math/big"
	"net"
	"net/http"
	"os"
	"strings"
	"time"
)

var errTransactionFormat = errors.New("Expected transactions in amount-card-country format")

func amountReason(amount, threshold *big.Int) *string {
	if amount.Cmp(threshold) > 0 {
		reason := "amount over threshold"
		return &reason
	}
	return nil
}

func reasonsFor(items string, threshold *big.Int) ([]*string, error) {
	reasons := make([]*string, 0)
	if items == "" {
		return reasons, nil
	}

	for _, transaction := range strings.Split(items, ",") {
		parts := strings.Split(transaction, "-")
		if len(parts) != 3 {
			return nil, errTransactionFormat
		}

		amount, ok := new(big.Int).SetString(strings.TrimSpace(parts[0]), 10)
		if !ok {
			return nil, errTransactionFormat
		}

		// Each result occupies the same position as its transaction.
		reasons = append(reasons, amountReason(amount, threshold))
	}
	return reasons, nil
}

func routes(threshold *big.Int) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, map[string]string{"status": "ok"})
	})
	mux.HandleFunc("POST /check", func(w http.ResponseWriter, r *http.Request) {
		data, err := io.ReadAll(r.Body)
		if err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": "Could not read request body"})
			return
		}

		var body map[string]json.RawMessage
		var items *string
		if json.Unmarshal(data, &body) != nil || json.Unmarshal(body["items"], &items) != nil || items == nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": "items must be a comma-separated string"})
			return
		}

		reasons, err := reasonsFor(*items, threshold)
		if err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		writeJSON(w, http.StatusOK, map[string][]*string{"reasons": reasons})
	})
	return mux
}

func writeJSON(w http.ResponseWriter, status int, body any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	if err := json.NewEncoder(w).Encode(body); err != nil {
		log.Printf("Write response body: %v", err)
	}
}

func main() {
	threshold, ok := new(big.Int).SetString(strings.TrimSpace(os.Getenv("THRESHOLD")), 10)
	if !ok {
		log.Fatal("Set THRESHOLD to a whole number before starting the service")
	}

	port := os.Getenv("PORT")
	if port == "" {
		port = "8071"
	}

	server := &http.Server{
		Addr:              net.JoinHostPort("", port),
		Handler:           routes(threshold),
		ReadHeaderTimeout: 5 * time.Second,
	}
	log.Printf("Amount service listening on port %s", port)
	log.Fatal(server.ListenAndServe())
}
