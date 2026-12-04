package config

import (
	"strings"
	"testing"
)

func TestValidateStartupConfigurationRejectsInconsistentOptionalSettings(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		set        func(*Config)
	}{
		{"unsupported mode", "mode", func(c *Config) { c.Mode = "fixture-invalid" }},
		{"message limit overflow", "message size", func(c *Config) { c.SMTPMaxMessageMB = int(^uint(0) >> 1) }},
		{"origin scheme mismatch", "external URL and external scheme", func(c *Config) {
			c.WebExternalURL, c.WebExternalScheme = "https://mail.example.test", "http"
		}},
		{"invalid path prefix", "base pathname", func(c *Config) { c.BasePathname = "https://mail.example.test" }},
		{"invalid mail index location", "mail index path", func(c *Config) { c.MailIndexPath = "../index.sqlite" }},
		{"static object store token without a key", "session token requires", func(c *Config) {
			c.S3Enabled, c.S3Bucket, c.S3Region, c.S3SessionToken = true, "fixture-bucket", "fixture-region", "fixture-token"
		}},
		{"Webhook Redis prefix contains only whitespace", "Redis prefix cannot be empty", func(c *Config) { c.WebhookRedisPrefix = " " }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			cfg := DefaultConfig()
			tc.set(cfg)
			if err := ValidateConfig(cfg); err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("validation returned %v, want %q", err, tc.want)
			}
		})
	}
}
