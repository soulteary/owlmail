package webhook

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/redis/go-redis/v9"
)

type queueTestHook struct {
	command  func(redis.Cmder) error
	pipeline func([]redis.Cmder) error
}

func (h queueTestHook) DialHook(redis.DialHook) redis.DialHook { return nil }

func (h queueTestHook) ProcessHook(redis.ProcessHook) redis.ProcessHook {
	return func(_ context.Context, command redis.Cmder) error {
		if h.command == nil {
			return fmt.Errorf("unexpected Redis command %q", command.Name())
		}
		return h.command(command)
	}
}

func (h queueTestHook) ProcessPipelineHook(redis.ProcessPipelineHook) redis.ProcessPipelineHook {
	return func(_ context.Context, commands []redis.Cmder) error {
		if h.pipeline == nil {
			return errors.New("unexpected Redis pipeline")
		}
		return h.pipeline(commands)
	}
}

func testRedisDeliveryQueue(t *testing.T, hook queueTestHook) *redisDeliveryQueue {
	t.Helper()
	q := &redisDeliveryQueue{
		client: redis.NewClient(&redis.Options{Addr: "unused.invalid"}),
		stream: "test:events", deadLetter: "test:failed", consumer: "worker",
	}
	q.client.AddHook(hook)
	t.Cleanup(func() { _ = q.Close() })
	return q
}

func TestRedisQueueSerializesJobsAndCountsPending(t *testing.T) {
	job := deliveryJob{ID: "delivery", EnqueuedAt: time.Unix(120, 0).UTC(), Targets: []string{"audit"}, RetryOf: "initial"}
	queue := testRedisDeliveryQueue(t, queueTestHook{command: func(cmd redis.Cmder) error {
		switch cmd.Name() {
		case "xadd":
			args := cmd.Args()
			if len(args) != 5 || args[1] != "test:events" || args[3] != "job" {
				t.Fatalf("unexpected enqueue arguments %v", args)
			}
			payload, ok := args[4].([]byte)
			var sent deliveryJob
			if !ok || json.Unmarshal(payload, &sent) != nil || !reflect.DeepEqual(sent, job) {
				t.Fatalf("unexpected encoded job %s", payload)
			}
			cmd.(*redis.StringCmd).SetVal("1-0")
		case "xlen":
			if got := cmd.Args()[1]; got != "test:events" {
				t.Fatalf("counted wrong stream: %v", got)
			}
			cmd.(*redis.IntCmd).SetVal(3)
		default:
			t.Fatalf("unexpected Redis command %q", cmd.Name())
		}
		return nil
	}})
	if err := queue.Enqueue(t.Context(), job); err != nil {
		t.Fatal(err)
	}
	if got, err := queue.Pending(t.Context()); err != nil || got != 3 {
		t.Fatalf("pending = %d, %v", got, err)
	}
}

func TestRedisQueueClaimsRecoverableAndNewEntries(t *testing.T) {
	for _, scenario := range []struct {
		name      string
		reclaimed bool
	}{
		{"idle pending entry", true}, {"new entry", false},
	} {
		t.Run(scenario.name, func(t *testing.T) {
			message := redis.XMessage{ID: "8-1", Values: map[string]interface{}{"job": `{"id":"delivery","targets":["audit"]}`}}
			var commands []string
			queue := testRedisDeliveryQueue(t, queueTestHook{command: func(cmd redis.Cmder) error {
				commands = append(commands, cmd.Name())
				switch cmd.Name() {
				case "xautoclaim":
					if scenario.reclaimed {
						cmd.(*redis.XAutoClaimCmd).SetVal([]redis.XMessage{message}, "0-0")
					}
				case "xreadgroup":
					cmd.(*redis.XStreamSliceCmd).SetVal([]redis.XStream{{Stream: "test:events", Messages: []redis.XMessage{message}}})
				default:
					t.Fatalf("unexpected Redis command %q", cmd.Name())
				}
				return nil
			}})
			got, err := queue.Claim(t.Context())
			if err != nil || got == nil || got.id != "8-1" || got.job.ID != "delivery" || !reflect.DeepEqual(got.job.Targets, []string{"audit"}) {
				t.Fatalf("unexpected claim %#v, %v", got, err)
			}
			want := []string{"xautoclaim"}
			if !scenario.reclaimed {
				want = append(want, "xreadgroup")
			}
			if !reflect.DeepEqual(commands, want) {
				t.Fatalf("claim ordering %v, want %v", commands, want)
			}
		})
	}
}

func TestRedisQueueEmptyClaimAndFailures(t *testing.T) {
	unavailable := errors.New("test Redis unavailable")
	for _, scenario := range []struct {
		name, fail string
		err        error
	}{
		{"empty response", "", nil}, {"block expired", "xreadgroup", redis.Nil},
		{"reclaim failed", "xautoclaim", unavailable}, {"read failed", "xreadgroup", unavailable},
	} {
		t.Run(scenario.name, func(t *testing.T) {
			queue := testRedisDeliveryQueue(t, queueTestHook{command: func(cmd redis.Cmder) error {
				if cmd.Name() == scenario.fail {
					return scenario.err
				}
				return nil
			}})
			got, err := queue.Claim(t.Context())
			want := scenario.err
			if want == redis.Nil {
				want = nil
			}
			if got != nil || !errors.Is(err, want) {
				t.Fatalf("claim = %#v, %v, want no receipt and %v", got, err, want)
			}
		})
	}

	queue := testRedisDeliveryQueue(t, queueTestHook{command: func(redis.Cmder) error { return unavailable }})
	if err := queue.Enqueue(t.Context(), deliveryJob{}); !errors.Is(err, unavailable) {
		t.Fatalf("unexpected enqueue error: %v", err)
	}
	if n, err := queue.Pending(t.Context()); n != 0 || !errors.Is(err, unavailable) {
		t.Fatalf("pending after failure = %d, %v", n, err)
	}
}

func TestRedisQueueTransactionsRetainReceiptIdentity(t *testing.T) {
	for _, deadLetter := range []bool{false, true} {
		t.Run(fmt.Sprint("dead letter=", deadLetter), func(t *testing.T) {
			receipt := &queueReceipt{id: "8-1", job: deliveryJob{ID: "delivery"}}
			queue := testRedisDeliveryQueue(t, queueTestHook{pipeline: func(commands []redis.Cmder) error {
				var names []string
				for _, command := range commands {
					name := command.Name()
					if name != "multi" && name != "exec" {
						names = append(names, name)
					}
					if name == "xack" && !reflect.DeepEqual(command.Args()[1:], []interface{}{"test:events", redisConsumerGroup, receipt.id}) {
						t.Fatalf("ack arguments %v", command.Args())
					}
					if name == "xdel" && !reflect.DeepEqual(command.Args()[1:], []interface{}{"test:events", receipt.id}) {
						t.Fatalf("delete arguments %v", command.Args())
					}
					if name == "xadd" {
						assertDeadLetterRecord(t, command.Args())
					}
				}
				want := []string{"xack", "xdel"}
				if deadLetter {
					want = []string{"xadd", "xack", "xdel"}
				}
				if !reflect.DeepEqual(names, want) {
					t.Fatalf("Redis commands %v, want %v", names, want)
				}
				return nil
			}})
			var err error
			if deadLetter {
				err = queue.DeadLetter(t.Context(), receipt, []Result{{Target: "ok"}, {Target: "audit", StatusCode: http.StatusServiceUnavailable, Attempts: 2, Err: errors.New("temporary")}})
			} else {
				err = queue.Ack(t.Context(), receipt)
			}
			if err != nil {
				t.Fatal(err)
			}
		})
	}
}

func assertDeadLetterRecord(t *testing.T, args []interface{}) {
	t.Helper()
	var record deadLetterRecord
	if args[1] != "test:failed" || args[3] != "record" || json.Unmarshal(args[4].([]byte), &record) != nil {
		t.Fatalf("unexpected dead letter payload %v", args)
	}
	want := []failure{{Target: "audit", StatusCode: http.StatusServiceUnavailable, Attempts: 2, Error: "temporary"}}
	if record.Job.ID != "delivery" || record.FailedAt.IsZero() || !reflect.DeepEqual(record.Failures, want) {
		t.Fatalf("unexpected dead letter %v", record)
	}
}

func TestRedisQueueReportsLostLease(t *testing.T) {
	receipt := &queueReceipt{id: "8-1"}
	for _, answer := range []int64{1, 0, -1} {
		queue := testRedisDeliveryQueue(t, queueTestHook{command: func(command redis.Cmder) error {
			if command.Name() != "eval" || !reflect.DeepEqual(command.Args()[2:], []interface{}{1, "test:events", redisConsumerGroup, "worker", receipt.id}) {
				t.Fatalf("unexpected renewal command %v", command.Args())
			}
			command.(*redis.Cmd).SetVal(answer)
			return nil
		}})
		err := queue.Renew(t.Context(), receipt)
		if answer == 1 && err != nil || answer != 1 && (err == nil || !strings.Contains(err.Error(), "no longer owned")) {
			t.Fatalf("lease response %d produced %v", answer, err)
		}
	}
	queue := testRedisDeliveryQueue(t, queueTestHook{})
	for _, err := range []error{queue.Renew(t.Context(), nil), queue.Ack(t.Context(), nil), queue.DeadLetter(t.Context(), nil, nil)} {
		if err != nil {
			t.Fatalf("nil receipt: %v", err)
		}
	}
}

func TestDecodeRedisQueueRejectsInvalidPayload(t *testing.T) {
	for _, fields := range []map[string]interface{}{nil, {"job": 42}, {"job": []byte("{")}} {
		got, err := decodeRedisMessage(redis.XMessage{ID: "8-1", Values: fields})
		if got != nil || err == nil || !strings.Contains(err.Error(), "8-1") {
			t.Fatalf("invalid payload %#v yielded %#v, %v", fields, got, err)
		}
	}
	if q, err := newRedisDeliveryQueue(t.Context(), "::invalid", "", "worker"); q != nil || err == nil || !strings.Contains(err.Error(), "parse webhook Redis URL") {
		t.Fatalf("invalid Redis URL = %#v, %v", q, err)
	}
}
