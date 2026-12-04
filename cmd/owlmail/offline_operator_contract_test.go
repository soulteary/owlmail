package main

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/x509"
	"encoding/pem"
	"errors"
	"io"
	"math/big"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/mailserver"
	"github.com/soulteary/owlmail/internal/relay"
)

func TestDoctorReportsAUsableOrExpiredLocalCertificate(t *testing.T) {
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	encodedKey, err := x509.MarshalPKCS8PrivateKey(key)
	if err != nil {
		t.Fatal(err)
	}
	cfg := config.DefaultConfig()
	cfg.MailDir, cfg.DisableWeb, cfg.TLSEnabled, cfg.SMTPSPort = t.TempDir(), true, true, 0
	certDir := t.TempDir()
	cfg.TLSKeyFile, cfg.TLSCertFile = filepath.Join(certDir, "key.pem"), filepath.Join(certDir, "cert.pem")
	if err := os.WriteFile(cfg.TLSKeyFile, pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: encodedKey}), 0600); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name, want    string
		endAdjustment time.Duration
	}{
		{"valid", "pass", time.Hour},
		{"expired", "fail", -time.Hour},
	} {
		t.Run(tc.name, func(t *testing.T) {
			now := time.Now()
			template := &x509.Certificate{SerialNumber: big.NewInt(1), NotBefore: now.Add(-2 * time.Hour), NotAfter: now.Add(tc.endAdjustment), KeyUsage: x509.KeyUsageDigitalSignature}
			certificate, err := x509.CreateCertificate(rand.Reader, template, template, &key.PublicKey, key)
			if err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(cfg.TLSCertFile, pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: certificate}), 0600); err != nil {
				t.Fatal(err)
			}
			report := inspectDoctorConfig(cfg)
			for _, check := range report.Checks {
				if check.Name == "smtp_tls" {
					if check.Status != tc.want {
						t.Fatalf("TLS check = %+v, want %q", check, tc.want)
					}
					return
				}
			}
			t.Fatal("doctor omitted the enabled SMTP TLS check")
		})
	}
}

func TestDoctorReportsQueuedRelayWithoutStartingDelivery(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.MailDir, cfg.OutgoingHost = t.TempDir(), "smtp.example.test"
	server, err := createMailServer(cfg)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	source := filepath.Join(cfg.MailDir, "queued-mail.eml")
	if err := os.WriteFile(source, []byte("From: sender@example.test\r\nTo: recipient@example.test\r\nSubject: queued example\r\n\r\nfixture body\r\n"), 0600); err != nil {
		t.Fatal(err)
	}
	envelope := &mailserver.Envelope{From: "sender@example.test", To: []string{"recipient@example.test"}, SMTPTransaction: true}
	if err := server.SaveEmailToStore("queued-mail", false, envelope, &mailserver.Email{Subject: "queued example"}); err != nil {
		t.Fatal(err)
	}
	job, err := server.RelayService().Submit(relay.Request{EmailID: "queued-mail", RelayTo: "recipient@example.test"})
	if err != nil {
		t.Fatal(err)
	}
	jobPath := filepath.Join(cfg.MailDir, ".owlmail-meta", "relay-jobs", job.ID+".json")
	before, err := os.ReadFile(jobPath)
	if err != nil {
		t.Fatal(err)
	}
	report := inspectDoctorConfig(cfg)
	if report.Recovery.Pending != 1 || report.Recovery.MissingSources != 0 {
		t.Fatalf("queued relay summary = %+v", report.Recovery)
	}
	warned := false
	for _, check := range report.Checks {
		if check.Name == "pending_relay" && check.Status == "warning" {
			warned = true
		}
	}
	if !warned {
		t.Fatal("queued relay was not reported as pending startup work")
	}
	if after, err := os.ReadFile(jobPath); err != nil || string(after) != string(before) {
		t.Fatalf("offline inspection changed the relay job: %v", err)
	}
}

func TestDoctorPropagatesOutputError(t *testing.T) {
	cause := errors.New("diagnostic destination unavailable")
	if err := runDoctor([]string{"-mail-directory", t.TempDir()}, doctorErrorWriter{cause}, io.Discard); !errors.Is(err, cause) {
		t.Fatalf("failed report write returned %v", err)
	}
}

type doctorErrorWriter struct{ err error }

func (w doctorErrorWriter) Write([]byte) (int, error) { return 0, w.err }

func TestHealthcheckReportsConnectionClosedBeforeHTTPResponse(t *testing.T) {
	fixture := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		connection, _, err := http.NewResponseController(w).Hijack()
		if err != nil {
			t.Error(err)
			return
		}
		_ = connection.Close()
	}))
	t.Cleanup(fixture.Close)
	host, portText, err := net.SplitHostPort(fixture.Listener.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	port, err := strconv.Atoi(portText)
	if err != nil {
		t.Fatal(err)
	}
	cfg := config.DefaultConfig()
	cfg.WebHost, cfg.WebPort = host, port
	if err := probeHealth(cfg); err == nil || !strings.Contains(err.Error(), "healthcheck request failed") {
		t.Fatalf("healthcheck with closed HTTP connection returned %v", err)
	}
}

func TestAttachmentMigrationValidatesCommandBeforeWriting(t *testing.T) {
	t.Setenv("OWLMAIL_CONFIG_FILE", "")
	t.Setenv("OWLMAIL_MAIL_DIR", "")
	t.Setenv("AWS_PROFILE", "")
	t.Setenv("AWS_DEFAULT_PROFILE", "")
	t.Setenv("AWS_CONFIG_FILE", filepath.Join(t.TempDir(), "missing"))
	t.Setenv("AWS_SHARED_CREDENTIALS_FILE", filepath.Join(t.TempDir(), "missing"))
	base := []string{"-s3-enabled", "-s3-region=us-east-1", "-s3-bucket=attachments", "-s3-access-key=fixture", "-s3-secret-key=fixture-secret"}
	for _, tc := range []struct {
		name string
		args []string
		want string
	}{
		{"positional parameters", []string{"unexpected-input"}, "unexpected migration arguments"},
		{"missing mailbox", []string{"-mail-directory="}, "requires -mail-directory"},
		{"missing S3 bucket", []string{"-mail-directory=" + t.TempDir(), "-s3-bucket="}, "S3 bucket cannot be empty"},
		{"quiet dry run", []string{"-mail-directory=" + t.TempDir(), "-dry-run"}, ""},
	} {
		t.Run(tc.name, func(t *testing.T) {
			args := append(append([]string(nil), base...), tc.args...)
			err := runAttachmentMigration(t.Context(), args, nil, io.Discard)
			if tc.want == "" && err != nil || tc.want != "" && (err == nil || !strings.Contains(err.Error(), tc.want)) {
				t.Fatalf("migration returned %v, want %q", err, tc.want)
			}
		})
	}
}
