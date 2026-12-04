package mailbox

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"golang.org/x/crypto/bcrypt"
)

func TestSystemAccountsRejectAmbiguousOrIncompleteConfiguration(t *testing.T) {
	hash, err := bcrypt.GenerateFromPassword([]byte("test-password"), 10)
	if err != nil {
		t.Fatal(err)
	}
	account := func(id, username string) string {
		return fmt.Sprintf("  - id: %s\n    username: %s\n    password-hash: %s\n    namespace: main\n    enabled: true\n    allowed-domains: [example.test]\n", id, username, hash)
	}
	prefix := "version: 1\naccounts:\n"
	doc := prefix + account("first", "first")
	for _, tc := range []struct {
		name, content, want string
		domains             []string
	}{
		{"multiple documents", doc + "---\nversion: 1\n", "exactly one document", nil},
		{"unsupported version", strings.Replace(doc, "version: 1", "version: 2", 1), "invalid system SMTP accounts version or count", nil},
		{"oversized file", strings.Repeat(" ", maxAccountsBytes+1), "file is too large", nil},
		{"duplicate id", doc + account("first", "second"), "invalid or duplicate system SMTP account identity", nil},
		{"duplicate username", doc + account("second", "first"), "duplicate system SMTP username", nil},
		{"invalid password hash", strings.Replace(doc, string(hash), "invalid", 1), "requires bcrypt cost 10..14", nil},
		{"missing domains", strings.Replace(doc, "[example.test]", "[]", 1), "requires allowed domains", nil},
		{"invalid instance domain", doc, "invalid allowed recipient domain", []string{"not a domain"}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "accounts.yaml")
			if err := os.WriteFile(path, []byte(tc.content), 0600); err != nil {
				t.Fatal(err)
			}
			allowed := tc.domains
			if allowed == nil {
				allowed = []string{"example.test"}
			}
			accounts, err := LoadAccounts(path, "main", allowed)
			if accounts != nil || err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("configuration returned %v; want %q", err, tc.want)
			}
		})
	}
}

func TestSystemAccounts(t *testing.T) {
	hash, err := bcrypt.GenerateFromPassword([]byte("secret"), 10)
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(t.TempDir(), "accounts.yaml")
	doc := fmt.Sprintf("version: 1\naccounts:\n  - id: gorge\n    username: gorge\n    password-hash: %s\n    namespace: main\n    enabled: true\n    allowed-domains: [example.com]\n", hash)
	if err = os.WriteFile(path, []byte(doc), 0600); err != nil {
		t.Fatal(err)
	}
	accounts, err := LoadAccounts(path, "main", []string{"example.com"})
	if err != nil {
		t.Fatal(err)
	}
	account, err := accounts.Authenticate("gorge", "secret")
	if err != nil {
		t.Fatal(err)
	}
	if account.PasswordHash != "" || !account.Allows("alice@EXAMPLE.com") || account.Allows("alice@other.com") {
		t.Fatal("invalid account projection or domain policy")
	}
	for _, user := range []string{"gorge", "unknown"} {
		if _, err = accounts.Authenticate(user, "wrong"); err == nil {
			t.Fatal("accepted wrong credentials")
		}
	}
	if _, err = LoadAccounts(path, "main", []string{"other.com"}); err == nil {
		t.Fatal("account widened instance domain policy")
	}
	if err = os.WriteFile(path, []byte(doc+"unknown: value\n"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err = LoadAccounts(path, "main", []string{"example.com"}); err == nil {
		t.Fatal("accepted unknown option")
	}
}
