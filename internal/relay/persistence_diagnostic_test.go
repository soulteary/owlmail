package relay

import (
	"errors"
	"testing"
)

func TestRelayPersistenceErrorReportsAndClearsUnresolvedWrite(t *testing.T) {
	service, _ := newRelayReadinessTestService(t)
	store := service.store
	job, err := store.create("retained-source", "")
	if err != nil {
		t.Fatal(err)
	}
	cause := errors.New("durable job sync unavailable")
	store.syncDirectory = func(string) error { return cause }
	store.complete(job.ID, nil)
	if err := service.PersistenceError(); !errors.Is(err, cause) {
		t.Fatalf("persistence error = %v, want %v", err, cause)
	}
	store.syncDirectory = syncRelayJobDirectory
	prepareRelayReadinessProbe(service)
	service.readiness.probe()
	if err := service.PersistenceError(); err != nil {
		t.Fatalf("recovered job kept an error: %v", err)
	}
}

func TestRelayPersistenceErrorReturnsUnavailableForMissingService(t *testing.T) {
	var missing *Service
	if err := missing.PersistenceError(); !errors.Is(err, ErrPersistence) {
		t.Fatalf("missing relay diagnostics = %v", err)
	}
}
