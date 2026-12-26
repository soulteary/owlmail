package agentexample

import (
	"context"
	"crypto/rand"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"log/slog"
	"net"
	"net/http"
	"net/smtp"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

const (
	testCode = "624015"
	invoice  = "item,quantity\r\nnotebook,2\r\n"
	loopback = "127.0.0.1"
)

type fixture struct {
	binary, dir, mailDir string
	smtpAddress, web     string
	client               *http.Client
	stop                 func()
}

type basicAuth struct {
	password string
	next     http.RoundTripper
}

func (auth basicAuth) RoundTrip(r *http.Request) (*http.Response, error) {
	request := r.Clone(r.Context())
	request.SetBasicAuth("agent", auth.password)
	return auth.next.RoundTrip(request)
}

func startInbox(t *testing.T, binary, mode string, options ...string) *fixture {
	t.Helper()
	return startOwner(t, binary, mode, filepath.Join(t.TempDir(), "mail"), options...)
}

// A restart retains only this test's mailbox. Use a fresh home directory,
// listener file, random ports and credentials for each owner process.
func startOwner(t *testing.T, binary, mode, mailDir string, options ...string) *fixture {
	t.Helper()
	executable, err := filepath.Abs(binary)
	if err != nil {
		t.Fatal("invalid executable path")
	}
	dir := t.TempDir()
	infoPath := filepath.Join(dir, "listen.json")
	f := &fixture{binary: executable, dir: dir, mailDir: mailDir}
	args := []string{"-ip", loopback, "-smtp", "0", "-web-ip", loopback, "-web", "0",
		"-mail-directory", f.mailDir, "-listen-info-file", infoPath}
	if mode == "http" {
		args = append(args, "-mcp-enabled")
	}
	args = append(args, options...)
	ctx, cancel := context.WithTimeout(t.Context(), 45*time.Second)
	t.Cleanup(cancel)
	cmd := exec.CommandContext(ctx, f.binary, args...)
	cmd.Dir = dir
	// Never inherit relay, storage, authentication or other application settings.
	password := rand.Text()
	cmd.Env = []string{"HOME=" + dir, "OWLMAIL_WEB_USER=agent", "OWLMAIL_WEB_PASSWORD=" + password}
	if err := cmd.Start(); err != nil {
		t.Fatal("could not start the supplied OwlMail binary")
	}
	f.stop = sync.OnceFunc(func() {
		_ = cmd.Process.Signal(os.Interrupt)
		timer := time.AfterFunc(5*time.Second, cancel)
		_ = cmd.Wait()
		timer.Stop()
		cancel()
	})
	t.Cleanup(f.stop)

	transport := &http.Transport{}
	t.Cleanup(transport.CloseIdleConnections)
	f.client = &http.Client{
		Transport: basicAuth{password, transport}, Timeout: 12 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	type address struct {
		Host string `json:"host"`
		Port int    `json:"port"`
	}
	var info struct {
		PID  int     `json:"pid"`
		SMTP address `json:"smtp"`
		Web  address `json:"web"`
	}
	deadline := time.Now().Add(10 * time.Second)
	for time.Now().Before(deadline) {
		if data, err := os.ReadFile(infoPath); err == nil {
			if json.Unmarshal(data, &info) != nil || info.PID != cmd.Process.Pid ||
				info.SMTP.Host != loopback || info.Web.Host != loopback || info.SMTP.Port <= 0 || info.Web.Port <= 0 {
				t.Fatal("unexpected listener information")
			}
			f.web = fmt.Sprintf("http://%s:%d", loopback, info.Web.Port)
			f.smtpAddress = fmt.Sprintf("%s:%d", loopback, info.SMTP.Port)
			if response, err := f.client.Get(f.web + "/readyz"); err == nil {
				_ = response.Body.Close()
				if response.StatusCode == http.StatusOK {
					return f
				}
			}
		}
		time.Sleep(50 * time.Millisecond)
	}
	t.Fatal("OwlMail did not become ready")
	return nil
}

func (f *fixture) connect(t *testing.T, mode string) *mcp.ClientSession {
	t.Helper()
	return f.connectVersion(t, mode, "")
}

func (f *fixture) connectVersion(t *testing.T, mode, version string) *mcp.ClientSession {
	t.Helper()
	var transport mcp.Transport
	if mode == "http" {
		transport = &mcp.StreamableClientTransport{
			Endpoint: f.web + "/mcp", HTTPClient: f.client, DisableStandaloneSSE: true, MaxRetries: -1,
		}
	} else {
		// The SMTP owner has no HTTP MCP endpoint in this case.
		cmd := exec.CommandContext(t.Context(), f.binary, "mcp-stdio",
			"-mail-directory", f.mailDir, "-web-external-url", f.web)
		cmd.Dir = f.dir
		cmd.Env = []string{"HOME=" + f.dir}
		transport = &mcp.CommandTransport{Command: cmd, TerminateDuration: 2 * time.Second}
	}
	client := mcp.NewClient(&mcp.Implementation{Name: "owlmail-agent-example", Version: "1"},
		&mcp.ClientOptions{Logger: slog.New(slog.DiscardHandler)})
	ctx, cancel := context.WithTimeout(t.Context(), 10*time.Second)
	defer cancel()
	session, err := client.Connect(ctx, transport, &mcp.ClientSessionOptions{ProtocolVersion: version})
	if err != nil {
		t.Fatal("MCP connection failed")
	}
	if version != "" && session.InitializeResult().ProtocolVersion != version {
		_ = session.Close()
		t.Fatal("unexpected MCP protocol negotiation")
	}
	return session
}

// Query the owner independently of the MCP transport to verify that every
// captured message is still present and unread after inspection.
func (f *fixture) requireUnread(t *testing.T, count int) {
	t.Helper()
	resp, err := f.client.Get(f.web + "/api/v1/emails")
	if err != nil {
		t.Fatal("could not verify final mailbox state")
	}
	defer func() { _ = resp.Body.Close() }()
	var result page
	if resp.StatusCode != http.StatusOK || json.NewDecoder(resp.Body).Decode(&result) != nil || len(result.Emails) != count {
		t.Fatal("unexpected final message count")
	}
	for _, item := range result.Emails {
		if item.Read == nil || *item.Read {
			t.Fatal("MCP inspection changed read state")
		}
	}
}

func (f *fixture) send(t *testing.T, runID, recipient, subject, body string) {
	t.Helper()
	conn, err := net.DialTimeout("tcp", f.smtpAddress, 5*time.Second)
	if err != nil {
		t.Fatal("SMTP connection failed")
	}
	defer func() { _ = conn.Close() }()
	if err := conn.SetDeadline(time.Now().Add(5 * time.Second)); err != nil {
		t.Fatal("could not set SMTP deadline")
	}
	client, err := smtp.NewClient(conn, loopback)
	if err != nil || client.Mail("sender@example.test") != nil || client.Rcpt(recipient) != nil {
		t.Fatal("SMTP envelope rejected")
	}
	writer, err := client.Data()
	if err != nil {
		t.Fatal("SMTP DATA rejected")
	}
	message := strings.Join([]string{"From: sender@example.test", "To: " + recipient, "Subject: " + subject,
		"X-OwlMail-Run-ID: " + runID, "MIME-Version: 1.0", body}, "\r\n")
	if _, err := writer.Write([]byte(message)); err != nil || writer.Close() != nil || client.Quit() != nil {
		t.Fatal("SMTP delivery failed")
	}
}

func plainMessage(text string) string {
	return "Content-Type: text/plain; charset=utf-8\r\n\r\n" + text + "\r\n"
}

func registrationMessage() string {
	return plainMessage("Verify: https://accounts.example.test/verify?token=" + rand.Text())
}

func invoiceMessage() string {
	return strings.Join([]string{
		`Content-Type: multipart/mixed; boundary="bill"`, "",
		"--bill", "Content-Type: text/plain", "", "See the attached invoice.",
		"--bill", "Content-Type: text/csv", `Content-Disposition: attachment; filename="invoice.csv"`,
		"Content-Transfer-Encoding: base64", "", base64.StdEncoding.EncodeToString([]byte(invoice)),
		"--bill--", "",
	}, "\r\n")
}
