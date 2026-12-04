package main

import (
	"net"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/config"
)

func writeDoctorFixture(t *testing.T, root, name, input string) string {
	t.Helper()
	path := filepath.Join(root, name)
	if err := os.WriteFile(path, []byte(input), 0600); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestDoctorChecksLocalDeliveryDependenciesWithoutDialingRedis(t *testing.T) {
	listener, err := net.ListenTCP("tcp", &net.TCPAddr{IP: net.IPv4(127, 0, 0, 1)})
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = listener.Close() }()
	cfg := config.DefaultConfig()
	cfg.MailDir = t.TempDir()
	root := t.TempDir()
	cfg.WebhookConfig = writeDoctorFixture(t, root, "webhook.json", `{"version":1,"targets":[{"name":"test","url":"https://receiver.example.test/hook"}]}`)
	cfg.AutoRelayRules = writeDoctorFixture(t, root, "relay.json", `[{"allow":"*@example.test"}]`)
	cfg.WebhookRedisURL = "redis://" + listener.Addr().String() + "/0"
	cfg.SMTPHost = "localhost"
	cfg.WebHost = "127.0.0.1"
	cfg.WebPort = cfg.SMTPPort
	cfg.OutgoingInsecureSkipVerify = true
	report := inspectDoctorConfig(cfg)
	assertDoctorChecks(t, report, map[string]string{
		"webhook_config": "pass", "webhook_redis_url": "pass", "relay_rules": "pass", "listener_addresses": "warning", "outgoing_tls": "warning",
	})
	if err := listener.SetDeadline(time.Now().Add(100 * time.Millisecond)); err != nil {
		t.Fatal(err)
	}
	if connection, err := listener.Accept(); err == nil {
		_ = connection.Close()
		t.Fatal("doctor dialed the Redis listener")
	} else if ne, ok := err.(net.Error); !ok || !ne.Timeout() {
		t.Fatal(err)
	}

	cfg.WebhookConfig = writeDoctorFixture(t, root, "webhook.json", `{"version":1,"targets":[{}]}`)
	cfg.AutoRelayRules = writeDoctorFixture(t, root, "relay.json", `{"broken":`)
	cfg.WebhookRedisURL = "http://127.0.0.1:12345"
	cfg.AutoRelay = true
	bad := inspectDoctorConfig(cfg)
	if bad.Ready {
		t.Fatal("invalid local dependencies reported ready")
	}
	assertDoctorChecks(t, bad, map[string]string{
		"webhook_config": "fail", "webhook_redis_url": "fail", "relay_rules": "fail", "auto_relay": "fail",
	})
}

func assertDoctorChecks(t *testing.T, report doctorReport, want map[string]string) {
	t.Helper()
	checks := make(map[string]string, len(report.Checks))
	for _, check := range report.Checks {
		checks[check.Name] = check.Status
	}
	for name, status := range want {
		if checks[name] != status {
			t.Errorf("check %s = %q, want %q", name, checks[name], status)
		}
	}
}
