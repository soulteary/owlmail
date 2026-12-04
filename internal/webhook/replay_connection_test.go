package webhook

import (
	"errors"
	"net/http"
	"strings"
	"testing"

	"github.com/redis/go-redis/v9"
)

func TestRedisQueueConnectionChecksGroupAndNormalizesStreams(t *testing.T) {
	unreachable := errors.New("redis connection refused")
	groupDenied := errors.New("group permission denied")
	for _, tc := range []struct {
		name, prefix, wantStream string
		pingErr, groupErr        error
		wantErr                  error
	}{
		{"default prefix", " ", "owlmail:webhooks:events", nil, nil, nil},
		{"configured prefix", " fixture ", "fixture:events", nil, nil, nil},
		{"existing group", "fixture", "fixture:events", nil, errors.New("BUSYGROUP Consumer Group name already exists"), nil},
		{"unreachable redis", "fixture", "", unreachable, nil, unreachable},
		{"group denied", "fixture", "fixture:events", nil, groupDenied, groupDenied},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var pinged, created bool
			q, err := connectRedisDeliveryQueue(t.Context(), "redis://127.0.0.1:6389/3", tc.prefix, "worker", func(opts *redis.Options) *redis.Client {
				if opts.Addr != "127.0.0.1:6389" || opts.DB != 3 {
					t.Fatalf("parsed Redis address/database = %q/%d", opts.Addr, opts.DB)
				}
				client := redis.NewClient(opts)
				client.AddHook(queueTestHook{command: func(cmd redis.Cmder) error {
					switch cmd.Name() {
					case "ping":
						pinged = true
						return tc.pingErr
					case "xgroup":
						created = true
						want := []any{"xgroup", "create", tc.wantStream, "owlmail", "0", "mkstream"}
						checkRedisGroupArgs(t, cmd.Args(), want)
						return tc.groupErr
					default:
						t.Fatalf("unexpected Redis command %s", cmd.Name())
						return nil
					}
				}})
				return client
			})
			if !pinged || created != (tc.pingErr == nil) || !errors.Is(err, tc.wantErr) {
				t.Fatalf("ping = %t, group create = %t, error = %v, want %v", pinged, created, err, tc.wantErr)
			}
			if tc.wantErr != nil {
				if q != nil {
					t.Fatal("failed connection returned a usable queue")
				}
				return
			}
			defer func() { _ = q.Close() }()
			if q.stream != tc.wantStream || q.deadLetter != strings.TrimSuffix(tc.wantStream, ":events")+":dead-letter" || q.consumer != "worker" {
				t.Fatalf("unexpected queue namespace: %q %q %q", q.stream, q.deadLetter, q.consumer)
			}
		})
	}
}

func checkRedisGroupArgs(t *testing.T, args, want []any) {
	t.Helper()
	if len(args) != len(want) {
		t.Fatalf("consumer group arguments = %v, want %v", args, want)
	}
	for i, value := range args {
		if value != want[i] {
			t.Fatalf("consumer group arguments = %v, want %v", args, want)
		}
	}
}

func TestReplayRejectsUnavailableSourceOrTarget(t *testing.T) {
	for _, tc := range []struct {
		name, target, category, want string
		wrongID, closed              bool
	}{
		{"no email source", "audit", "http", "email source is unavailable", true, false},
		{"no failed target", "", "queue", "queue-only failures", false, false},
		{"removed target", "retired", "http", "no longer configured", false, false},
		{"service closed", "audit", "http", "shutting down", false, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			email := testEmail()
			service, record := replayFixture(t, tc.target, tc.category, !tc.closed)
			record.EmailID = email.ID
			service.history.records[record.ID] = record
			if tc.wrongID {
				email.ID = "other"
			}
			err := service.RetryDelivery(record.ID, email)
			if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("replay error = %v, want %q", err, tc.want)
			}
			if _, pending := service.replays.Load(record.ID); pending || len(service.memoryQueue) != 0 {
				t.Fatal("failed replay left a pending reservation")
			}
		})
	}
}

func replayFixture(t *testing.T, target, category string, accepting bool) (*Service, DeliveryRecord) {
	t.Helper()
	history, err := newDeliveryHistory("")
	if err != nil {
		t.Fatal(err)
	}
	dispatcher, err := NewDispatcher(Config{Targets: []Target{{Name: "audit", URL: "http://127.0.0.1:1"}}}, nil)
	if err != nil {
		t.Fatal(err)
	}
	service := &Service{dispatcher: dispatcher, history: history, accepting: accepting, ctx: t.Context(), memoryQueue: make(chan deliveryJob, 1)}
	record := DeliveryRecord{ID: "original", Status: "failed", Outcomes: []DeliveryOutcome{{Target: target, ErrorCategory: category, StatusCode: http.StatusServiceUnavailable}}}
	return service, record
}

func TestReplayReleasesReservationWhenMemoryQueueIsFull(t *testing.T) {
	email := testEmail()
	service, record := replayFixture(t, "audit", "http", true)
	record.EmailID = email.ID
	service.history.records[record.ID] = record
	service.memoryQueue <- deliveryJob{ID: "already-queued"}
	if err := service.RetryDelivery(record.ID, email); err == nil || !strings.Contains(err.Error(), "queue is full") {
		t.Fatalf("full queue replay error = %v", err)
	}
	if got := <-service.memoryQueue; got.ID != "already-queued" {
		t.Fatalf("full queue job was displaced: %#v", got)
	}
	if err := service.RetryDelivery(record.ID, email); err != nil {
		t.Fatal(err)
	}
	got := <-service.memoryQueue
	if got.ID != record.ID || got.RetryOf != record.ID || got.Email == email || got.Email.ID != email.ID || len(got.Targets) != 1 || got.Targets[0] != "audit" {
		t.Fatalf("retry receipt = %#v", got)
	}
	if err := service.RetryDelivery(record.ID, email); !errors.Is(err, ErrDeliveryReplayConflict) {
		t.Fatalf("duplicate replay error = %v", err)
	}
}

func TestReplayQueueEnqueueFailureAllowsSameKeyToRetry(t *testing.T) {
	email := testEmail()
	service, record := replayFixture(t, "audit", "http", true)
	record.EmailID = email.ID
	service.history.records[record.ID] = record
	unavailable := errors.New("queue unavailable")
	queue := &fakeDeliveryQueue{claims: make(chan *queueReceipt, 1), enqueueErr: unavailable}
	service.queue = queue
	if err := service.RetryDelivery(record.ID, email); !errors.Is(err, unavailable) {
		t.Fatalf("failed queue replay = %v", err)
	}
	if _, pending := service.replays.Load(record.ID); pending || len(queue.claims) != 0 {
		t.Fatal("enqueue failure retained a replay reservation")
	}
	queue.enqueueErr = nil
	if err := service.RetryDelivery(record.ID, email); err != nil {
		t.Fatal(err)
	}
	select {
	case got := <-queue.claims:
		if got.id != record.ID || got.job.RetryOf != record.ID || got.job.Email.ID != email.ID {
			t.Fatalf("queued replay = %#v", got)
		}
	default:
		t.Fatal("successful replay was not enqueued")
	}
}

func TestReplayRejectsUnserializableSnapshotWithoutReservingKey(t *testing.T) {
	email := testEmail()
	service, record := replayFixture(t, "audit", "http", true)
	record.EmailID = email.ID
	service.history.records[record.ID] = record
	email.Headers = map[string]any{"invalid": make(chan int)}
	err := service.RetryDelivery(record.ID, email)
	if err == nil || !strings.Contains(err.Error(), "encode webhook email snapshot") {
		t.Fatalf("unserializable snapshot error = %v", err)
	}
	if _, pending := service.replays.Load(record.ID); pending || len(service.memoryQueue) != 0 {
		t.Fatal("invalid snapshot retained a replay reservation")
	}
	delete(email.Headers, "invalid")
	if err := service.RetryDelivery(record.ID, email); err != nil {
		t.Fatal(err)
	}
}
