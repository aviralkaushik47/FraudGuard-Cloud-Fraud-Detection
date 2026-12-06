package main

import (
	"math/big"
	"testing"
)

func TestAmountAtThresholdIsAllowed(t *testing.T) {
	if got := amountReason(big.NewInt(5600), big.NewInt(5600)); got != nil {
		t.Errorf("amount at threshold should be allowed, got %q", *got)
	}
}

func TestAmountAboveThresholdIsFlagged(t *testing.T) {
	got := amountReason(big.NewInt(5601), big.NewInt(5600))
	if got == nil || *got != "amount over threshold" {
		t.Fatal("amount above threshold should be flagged")
	}
}

func TestLargeWholeAmountDoesNotOverflow(t *testing.T) {
	reasons, err := reasonsFor("100000000000000000000-1234-UK", big.NewInt(5600))
	if err != nil || len(reasons) != 1 || reasons[0] == nil || *reasons[0] != "amount over threshold" {
		t.Fatalf("large amount should be flagged, got %v with error %v", reasons, err)
	}
}
