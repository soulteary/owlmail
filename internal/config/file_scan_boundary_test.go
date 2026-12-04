package config

import (
	"strings"
	"testing"
)

func TestConfigPathScanRespectsFlagValueAndBooleanBoundaries(t *testing.T) {
	t.Setenv("OWLMAIL_CONFIG_FILE", " environment.yaml ")
	for _, tc := range []struct {
		name string
		args []string
		want string
	}{
		{"separate path and boolean flag", []string{"-disable-web", "-config", " selected.yaml "}, "selected.yaml"},
		{"unrecognized option", []string{"-unrecognized", "-config=unused.yaml"}, "environment.yaml"},
		{"explicit empty selection", []string{"-config="}, ""},
		{"missing nonboolean value", []string{"-mail-directory"}, "requires a value"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			path, err := configFileFromArgs(tc.args)
			if tc.name == "missing nonboolean value" {
				if err == nil || !strings.Contains(err.Error(), tc.want) {
					t.Fatalf("path scan returned %q, %v", path, err)
				}
				return
			}
			if err != nil || path != tc.want {
				t.Fatalf("path scan returned %q, %v; want %q", path, err, tc.want)
			}
		})
	}
}
