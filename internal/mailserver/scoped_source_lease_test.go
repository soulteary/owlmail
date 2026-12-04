package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"testing"
)

func TestScopedStreamsKeepIndependentLeasesUntilClosed(t *testing.T) {
	server := isolatedServer(t, t.TempDir())
	owner := saveScopedMessage(t, server, "owned")
	message, err := owner.Get("owned")
	if err != nil {
		t.Fatal(err)
	}
	raw, _, err := owner.OpenRaw("owned")
	if err != nil {
		t.Fatal(err)
	}
	attachment, err := owner.OpenAttachment("owned", message.Attachments[0].GeneratedFileName)
	if err != nil {
		_ = raw.Close()
		t.Fatal(err)
	}
	if err := raw.Close(); err != nil {
		_ = attachment.Body.Close()
		t.Fatal(err)
	}
	if _, err := owner.Delete([]string{"owned"}); !errors.Is(err, ErrEmailSourceInUse) {
		_ = attachment.Body.Close()
		t.Fatalf("mail removed while attachment was open: %v", err)
	}
	if err := attachment.Body.Close(); err != nil {
		t.Fatal(err)
	}
	if count, err := owner.Delete([]string{"owned"}); err != nil || count != 1 {
		t.Fatalf("closed streams retained lease: count=%d err=%v", count, err)
	}
}

func TestScopedStreamOpenFailuresDoNotRetainSourceLease(t *testing.T) {
	server := isolatedServer(t, t.TempDir())
	owner := saveScopedMessage(t, server, "owned")
	_ = saveScopedMessage(t, server, "neighbor")
	if _, _, err := owner.OpenRaw("absent"); !errors.Is(err, ErrEmailNotFound) {
		t.Fatalf("absent raw source opened: %v", err)
	}
	if _, err := owner.OpenAttachment("neighbor", "test.txt"); !errors.Is(err, ErrEmailNotFound) {
		t.Fatalf("foreign attachment opened: %v", err)
	}
	if err := os.Remove(filepath.Join(server.mailDir, "owned.eml")); err != nil {
		t.Fatal(err)
	}
	if _, _, err := owner.OpenRaw("owned"); !errors.Is(err, ErrEmailNotFound) {
		t.Fatalf("missing raw source opened: %v", err)
	}
	if leases := len(server.protectedEmailSources); leases != 0 {
		t.Fatalf("failed reads leaked %d source leases", leases)
	}
}
