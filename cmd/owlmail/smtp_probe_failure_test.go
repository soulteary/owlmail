package main

import (
	"bufio"
	"fmt"
	"io"
	"net"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/mailserver"
)

func TestSMTPHealthProbeReportsProtocolStages(t *testing.T) {
	for _, tc := range []struct {
		stage, transcript string
	}{
		{"greeting", "554 unavailable"},
		{"EHLO", "220 fixture\n500 no EHLO\n500 no HELO"},
		{"QUIT", "220 fixture\n250 hello\n500 not quitting"},
	} {
		t.Run(tc.stage, func(t *testing.T) {
			port, finished := startSMTPProbeDialogue(t, strings.Split(tc.transcript, "\n"))
			cfg := &config.Config{SMTPHost: "127.0.0.1", SMTPPort: port}
			err := probeSMTPHealth(cfg)
			if err == nil || !strings.Contains(err.Error(), "SMTP healthcheck "+tc.stage) {
				t.Fatalf("probe returned %v, want %s failure", err, tc.stage)
			}
			if err := <-finished; err != nil {
				t.Fatal(err)
			}
		})
	}
}

func startSMTPProbeDialogue(t *testing.T, replies []string) (int, <-chan error) {
	t.Helper()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = ln.Close() })
	done := make(chan error, 1)
	go func() {
		conn, err := ln.Accept()
		if err != nil {
			done <- err
			return
		}
		defer func() { _ = conn.Close() }()
		done <- writeSMTPProbeReplies(conn, replies)
	}()
	return ln.Addr().(*net.TCPAddr).Port, done
}

func writeSMTPProbeReplies(conn net.Conn, replies []string) error {
	if err := conn.SetDeadline(time.Now().Add(3 * time.Second)); err != nil {
		return err
	}
	reader := bufio.NewReader(conn)
	for i, reply := range replies {
		if i != 0 {
			got, err := reader.ReadString('\n')
			if err != nil {
				return err
			}
			if !strings.HasPrefix(got, "EHLO ") && !strings.HasPrefix(got, "HELO ") && got != "QUIT\r\n" {
				return fmt.Errorf("probe attempted SMTP command %q", got)
			}
		}
		if _, err := io.WriteString(conn, reply+"\r\n"); err != nil {
			return err
		}
	}
	return nil
}

func TestSMTPReadinessRejectsOversizeAndInvalidProbeState(t *testing.T) {
	cfg := &config.Config{SMTPHost: "127.0.0.1", SMTPPort: 1025, MailDir: t.TempDir()}
	path := mailserver.RuntimeReadinessPath(cfg.MailDir, cfg.SMTPHost, cfg.SMTPPort)
	for _, contents := range []string{"{", strings.Repeat(" ", 64*1024+1)} {
		if err := os.WriteFile(path, []byte(contents), 0600); err != nil {
			t.Fatal(err)
		}
		if err := probeSMTPReadiness(cfg); err == nil || !strings.Contains(err.Error(), "runtime readiness is invalid") {
			t.Fatalf("invalid readiness state returned %v", err)
		}
	}
}
