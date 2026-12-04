package main

import (
	"bufio"
	"fmt"
	"net"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/config"
)

func TestSMTPHealthcheckRequiresAcceptedGreetingAndQuit(t *testing.T) {
	for _, tc := range []struct {
		name  string
		steps []smtpHealthStep
		want  string
	}{
		{"rejected hello", []smtpHealthStep{{"EHLO ", "500 unsupported\r\n"}, {"HELO ", "500 unsupported\r\n"}}, "SMTP healthcheck EHLO"},
		{"rejected quit", []smtpHealthStep{{"EHLO ", "250 fixture\r\n"}, {"QUIT", "500 unknown\r\n"}}, "SMTP healthcheck QUIT"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			listener := runSMTPHealthFixture(t, tc.steps)
			cfg := config.DefaultConfig()
			cfg.SMTPHost, cfg.SMTPPort = "127.0.0.1", listener.Addr().(*net.TCPAddr).Port
			if err := probeSMTPHealth(cfg); err == nil || !strings.Contains(err.Error(), tc.want) || !strings.Contains(err.Error(), "500") {
				t.Fatalf("SMTP health probe returned %v, want %q", err, tc.want)
			}
		})
	}
}

type smtpHealthStep struct{ command, reply string }

func runSMTPHealthFixture(t *testing.T, steps []smtpHealthStep) net.Listener {
	t.Helper()
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	result := make(chan error, 1)
	go func() { result <- answerSMTPHealthFixture(listener, steps) }()
	t.Cleanup(func() {
		_ = listener.Close()
		if err := <-result; err != nil {
			t.Error(err)
		}
	})
	return listener
}

func answerSMTPHealthFixture(listener net.Listener, steps []smtpHealthStep) error {
	conn, err := listener.Accept()
	if err != nil {
		return err
	}
	defer func() { _ = conn.Close() }()
	if err := conn.SetDeadline(time.Now().Add(4 * time.Second)); err != nil {
		return err
	}
	if _, err := fmt.Fprint(conn, "220 fixture ready\r\n"); err != nil {
		return err
	}
	reader := bufio.NewReader(conn)
	for _, step := range steps {
		line, err := reader.ReadString('\n')
		if err != nil || !strings.HasPrefix(line, step.command) {
			return fmt.Errorf("SMTP fixture received %q, %v; want %q", line, err, step.command)
		}
		if _, err := fmt.Fprint(conn, step.reply); err != nil {
			return err
		}
	}
	return nil
}
