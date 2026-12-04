package mailbox

import (
	"bytes"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestControlWriterRejectsInvalidStorageWithoutInitializingIt(t *testing.T) {
	directory := t.TempDir()
	junk := filepath.Join(directory, "input.sqlite")
	original := []byte("existing application data")
	if err := os.WriteFile(junk, original, 0600); err != nil {
		t.Fatal(err)
	}
	for _, test := range []struct {
		name, path, want string
		create           bool
		missing          bool
	}{
		{"relative path", "control.sqlite", "must be absolute", true, false},
		{"unavailable parent", filepath.Join(directory, "missing", "control.sqlite"), "", true, true},
		{"existing directory", directory, "must be regular", true, false},
		{"missing database", filepath.Join(directory, "absent.sqlite"), "", false, true},
		{"existing unrelated data", junk, "file is not a database", true, false},
	} {
		t.Run(test.name, func(t *testing.T) {
			store, err := Open(test.path, test.create)
			if store != nil {
				_ = store.Close()
				t.Fatal("opened an invalid control database")
			}
			if test.missing {
				if !errors.Is(err, os.ErrNotExist) {
					t.Fatalf("startup = %v, want missing filesystem path", err)
				}
			} else if err == nil || !strings.Contains(err.Error(), test.want) {
				t.Fatalf("startup = %v, want %q", err, test.want)
			}
		})
	}
	if got, err := os.ReadFile(junk); err != nil || !bytes.Equal(got, original) {
		t.Fatalf("control startup changed existing file: %q, %v", got, err)
	}
}
