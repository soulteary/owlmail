package mcpserver

import (
	"net/url"
	"strings"
	"testing"
)

func TestWebBaseURLUpdatePreservesWorkingLinksOnInvalidInput(t *testing.T) {
	service := &Service{}
	if err := service.SetWebBaseURL(" https://mail.example.test/inbox/ "); err != nil {
		t.Fatal(err)
	}
	const id = "message with + and &"
	const expected = "https://mail.example.test/inbox/?email=" + "message+with+%2B+and+%26"
	if got := service.webURL(id); got != expected {
		t.Fatalf("email link = %q, want %q", got, expected)
	}
	for _, invalid := range []string{
		"/local/path", "ftp://mail.example.test/inbox", "https://user@mail.example.test/inbox",
		"https://mail.example.test/inbox?token=fixture", "https://mail.example.test/inbox#section",
		"https://mail.example.test/inbox//nested",
	} {
		if err := service.SetWebBaseURL(invalid); err == nil {
			t.Errorf("accepted invalid base URL %q", invalid)
		}
		if got := service.webURL(id); got != expected {
			t.Fatalf("invalid update changed existing email link to %q", got)
		}
	}
	if err := service.SetWebBaseURL("http://127.0.0.1:9898"); err != nil {
		t.Fatal(err)
	}
	link, err := url.Parse(service.webURL(id))
	if err != nil || !strings.HasSuffix(link.Host, ":9898") || link.Query().Get("email") != id {
		t.Fatalf("updated bound address link = %v, %v", link, err)
	}
	if err := service.SetWebBaseURL(""); err != nil || service.webURL(id) != "" {
		t.Fatalf("could not disable links: %v", err)
	}
}
