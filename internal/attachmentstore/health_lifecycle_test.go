package attachmentstore

import (
	"context"
	"errors"
	"fmt"
	"net"
	"sync/atomic"
	"syscall"
	"testing"
	"testing/synctest"
	"time"
)

type healthCheckFixture struct {
	Store
	check func(context.Context) error
}

func (s healthCheckFixture) CheckHealth(ctx context.Context) error { return s.check(ctx) }

type healthCode string

func (e healthCode) Error() string     { return "fixture storage response" }
func (e healthCode) ErrorCode() string { return string(e) }

func TestAttachmentHealthClassifiesProbeFailures(t *testing.T) {
	for _, tc := range []struct {
		err  error
		want HealthErrorCategory
	}{
		{nil, HealthErrorNone},
		{context.DeadlineExceeded, HealthErrorTimeout},
		{context.Canceled, HealthErrorUnavailable},
		{&net.OpError{Op: "dial", Net: "tcp", Err: syscall.ECONNREFUSED}, HealthErrorUnavailable},
		{&net.DNSError{IsTimeout: true}, HealthErrorTimeout},
		{healthCode("ExpiredToken"), HealthErrorCredentials},
		{healthCode("AllAccessDisabled"), HealthErrorPermission},
		{healthCode("NoSuchBucket"), HealthErrorNotFound},
		{healthCode("RequestTimeoutException"), HealthErrorTimeout},
		{healthCode("SlowDown"), HealthErrorUnavailable},
		{healthCode("NewVendorCode"), HealthErrorUnknown},
		{errors.New("fixture internal error"), HealthErrorUnknown},
	} {
		if got := classifyHealthError(tc.err); got != tc.want {
			t.Errorf("classifyHealthError(%T %v) = %q, want %q", tc.err, tc.err, got, tc.want)
		}
	}
}

func TestAttachmentHealthMonitorIsIdempotentAndKeepsClosedState(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		var probes atomic.Int32
		store := healthCheckFixture{check: func(context.Context) error {
			if probes.Add(1) == 1 {
				return fmt.Errorf("initial probe: %w", healthCode("RequestTimeout"))
			}
			return nil
		}}
		monitor, err := NewHealthMonitor(store, time.Second, time.Second)
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = monitor.Close() })
		if status := monitor.Snapshot(); status.State != HealthChecking || status.ErrorCategory != HealthErrorPending || probes.Load() != 0 {
			t.Fatalf("unstarted monitor reported %+v", status)
		}
		monitor.Start(t.Context())
		monitor.Start(t.Context())
		synctest.Wait()
		if status := monitor.Snapshot(); status.State != HealthUnready || status.ErrorCategory != HealthErrorTimeout || probes.Load() != 1 {
			t.Fatalf("initial cached probe = %+v, attempts=%d", status, probes.Load())
		}
		time.Sleep(time.Second)
		synctest.Wait()
		if status := monitor.Snapshot(); !status.Ready() || status.CheckedAt.IsZero() || probes.Load() != 2 {
			t.Fatalf("recovered monitor = %+v, attempts=%d", status, probes.Load())
		}
		if err := monitor.Close(); err != nil {
			t.Fatal(err)
		}
		monitor.Start(t.Context())
		monitor.ProbeNow(t.Context())
		if status := monitor.Snapshot(); status.State != HealthClosed || status.ErrorCategory != HealthErrorClosed {
			t.Fatalf("manual probe overwrote the closed cache: %+v", status)
		}
	})
}
