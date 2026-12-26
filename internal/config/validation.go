package config

import (
	"fmt"
	"net/url"
	"strings"
	"time"
	"unicode"

	"github.com/soulteary/cli-kit/validator"
)

// ValidLogLevels defines the allowed log level values
var ValidLogLevels = []string{"silent", "normal", "verbose"}

// ValidLogFormats defines the supported output encodings.
var ValidLogFormats = []string{"console", "json"}

// ValidateLogFormat rejects unsupported logger encodings.
func ValidateLogFormat(format string) error {
	if err := validator.ValidateEnum(format, ValidLogFormats, false); err != nil {
		return fmt.Errorf("invalid log format: %w", err)
	}
	return nil
}

// ValidateWebMode rejects HTTP features when the Web listener is disabled.
// Startup and diagnostic validation share this check so options cannot be silently ignored.
func ValidateWebMode(cfg *Config) error {
	if cfg == nil {
		return fmt.Errorf("config cannot be nil")
	}
	if cfg.DisableWeb && (cfg.MCPEnabled || cfg.MetricsEnabled || cfg.MailDevRESTCompat || cfg.MailCatcherRESTCompat) {
		return fmt.Errorf("disable-web cannot be combined with HTTP MCP, metrics or REST compatibility endpoints")
	}
	_, err := cfg.HTTPMCPExtraTools()
	return err
}

// ValidateConfig validates all configuration values and returns an error if any are invalid.
func ValidateConfig(cfg *Config) error {
	if cfg == nil {
		return fmt.Errorf("config cannot be nil")
	}

	if err := ValidateMode(cfg); err != nil {
		return err
	}

	// Validate ports
	if err := ValidateListenerPort(cfg.SMTPPort, "SMTP port"); err != nil {
		return err
	}
	if !cfg.DisableWeb {
		if err := ValidateListenerPort(cfg.WebPort, "Web port"); err != nil {
			return err
		}
	}
	if err := ValidateWebMode(cfg); err != nil {
		return err
	}
	// Zero is the documented way to run without an implicit-TLS listener, so
	// only a non-zero port is range checked. Validating it whether or not TLS
	// is enabled keeps a typo from surviving until the day TLS is turned on.
	if cfg.SMTPSPort != 0 {
		if err := ValidatePort(cfg.SMTPSPort, "SMTPS port"); err != nil {
			return err
		}
	}
	if cfg.OutgoingHost != "" {
		if err := ValidatePort(cfg.OutgoingPort, "Outgoing port"); err != nil {
			return err
		}
		outgoingTLSMode := strings.ToLower(strings.TrimSpace(cfg.OutgoingTLSMode))
		if outgoingTLSMode == "" {
			if cfg.OutgoingSecure {
				outgoingTLSMode = "smtps"
			} else {
				outgoingTLSMode = "plain"
			}
		}
		if outgoingTLSMode != "plain" && outgoingTLSMode != "starttls" && outgoingTLSMode != "smtps" {
			return fmt.Errorf("outgoing TLS mode must be plain, starttls, or smtps")
		}
		if (cfg.OutgoingUser == "") != (cfg.OutgoingPass == "") {
			return fmt.Errorf("outgoing username and password must be configured together")
		}
		if cfg.OutgoingUser != "" && outgoingTLSMode == "plain" {
			return fmt.Errorf("outgoing SMTP authentication requires starttls or smtps")
		}
		outgoingTimeouts := []struct {
			name  string
			value string
		}{
			{"connect", cfg.OutgoingConnectTimeout},
			{"TLS handshake", cfg.OutgoingTLSHandshakeTimeout},
			{"AUTH", cfg.OutgoingAuthTimeout},
			{"MAIL/RCPT", cfg.OutgoingEnvelopeTimeout},
			{"DATA", cfg.OutgoingDataTimeout},
			{"QUIT", cfg.OutgoingQuitTimeout},
		}
		for _, timeout := range outgoingTimeouts {
			if duration, err := time.ParseDuration(timeout.value); err != nil || duration <= 0 {
				return fmt.Errorf("outgoing %s timeout must be a positive duration", timeout.name)
			}
		}
	}
	if cfg.SMTPMaxMessageMB <= 0 {
		return fmt.Errorf("SMTP max message size must be greater than zero")
	}
	const maxMessageMB = int64(^uint64(0)>>1) >> 20
	if int64(cfg.SMTPMaxMessageMB) > maxMessageMB {
		return fmt.Errorf("SMTP max message size is too large")
	}
	if cfg.SMTPMaxConcurrency < 0 {
		return fmt.Errorf("SMTP max concurrency must be a non-negative integer")
	}
	if readTimeout, err := time.ParseDuration(cfg.SMTPReadTimeout); err != nil || readTimeout <= 0 {
		return fmt.Errorf("SMTP read timeout must be a positive duration")
	}
	if writeTimeout, err := time.ParseDuration(cfg.SMTPWriteTimeout); err != nil || writeTimeout <= 0 {
		return fmt.Errorf("SMTP write timeout must be a positive duration")
	}
	if cfg.SMTPMaxRecipients <= 0 {
		return fmt.Errorf("SMTP max recipients must be greater than zero")
	}
	if (cfg.SMTPUser == "") != (cfg.SMTPPassword == "") {
		return fmt.Errorf("SMTP username and password must be configured together")
	}
	if cfg.SMTPAuthRequireTLS && !cfg.TLSEnabled {
		return fmt.Errorf("SMTP AUTH cannot require TLS unless SMTP TLS is enabled")
	}
	if cfg.WebExternalScheme != "" && cfg.WebExternalScheme != "http" && cfg.WebExternalScheme != "https" {
		return fmt.Errorf("web external scheme must be http or https")
	}
	externalURL, err := NormalizeWebExternalURL(cfg.WebExternalURL)
	if err != nil {
		return err
	}
	if externalURL != "" && cfg.WebExternalScheme != "" {
		parsed, _ := url.Parse(externalURL)
		if parsed.Scheme != cfg.WebExternalScheme {
			return fmt.Errorf("web external URL and external scheme must agree")
		}
	}
	if _, err := NormalizeBasePathname(cfg.BasePathname); err != nil {
		return err
	}
	if sessionTimeout, err := time.ParseDuration(cfg.MCPSessionTimeout); err != nil || sessionTimeout <= 0 {
		return fmt.Errorf("MCP session timeout must be a positive duration")
	}
	if shutdownTimeout, err := time.ParseDuration(cfg.MCPShutdownTimeout); err != nil || shutdownTimeout <= 0 {
		return fmt.Errorf("MCP shutdown timeout must be a positive duration")
	}
	if _, err := ParseMCPAllowedOrigins(cfg.MCPAllowedOrigins); err != nil {
		return err
	}
	if _, err := ParseWebAllowedOrigins(cfg.WebAllowedOrigins); err != nil {
		return err
	}
	if cfg.MailRetentionDays < 0 || cfg.MailMaxMessages < 0 || cfg.MailMaxDiskMB < 0 {
		return fmt.Errorf("mail retention limits cannot be negative")
	}
	cleanupInterval, err := time.ParseDuration(cfg.MailCleanupInterval)
	if err != nil || cleanupInterval <= 0 {
		return fmt.Errorf("mail cleanup interval must be a positive duration")
	}
	if cfg.MailIndexPath != "" {
		if _, err := ValidatePath(cfg.MailIndexPath); err != nil {
			return fmt.Errorf("mail index path: %w", err)
		}
	}

	// Validate log level
	if err := ValidateLogLevel(cfg.LogLevel); err != nil {
		return err
	}
	if err := ValidateLogFormat(cfg.LogFormat); err != nil {
		return err
	}

	// Validate TLS configuration
	if cfg.TLSEnabled {
		if cfg.TLSCertFile == "" {
			return fmt.Errorf("TLS certificate file is required when TLS is enabled")
		}
		if cfg.TLSKeyFile == "" {
			return fmt.Errorf("TLS key file is required when TLS is enabled")
		}
	}

	// Validate HTTPS configuration
	if cfg.HTTPSEnabled && !cfg.DisableWeb {
		if cfg.HTTPSCertFile == "" {
			return fmt.Errorf("HTTPS certificate file is required when HTTPS is enabled")
		}
		if cfg.HTTPSKeyFile == "" {
			return fmt.Errorf("HTTPS key file is required when HTTPS is enabled")
		}
	}

	if cfg.S3Enabled {
		if strings.TrimSpace(cfg.S3Bucket) == "" {
			return fmt.Errorf("S3 bucket is required when S3 attachment storage is enabled")
		}
		if strings.TrimSpace(cfg.S3Region) == "" {
			return fmt.Errorf("S3 region is required when S3 attachment storage is enabled")
		}
		if (cfg.S3AccessKeyID == "") != (cfg.S3SecretAccessKey == "") {
			return fmt.Errorf("S3 access key and secret key must be configured together")
		}
		if cfg.S3SessionToken != "" && cfg.S3AccessKeyID == "" {
			return fmt.Errorf("S3 session token requires static access key credentials")
		}
		if cfg.S3Endpoint != "" {
			endpoint, err := url.Parse(cfg.S3Endpoint)
			if err != nil || endpoint.Host == "" || (endpoint.Scheme != "http" && endpoint.Scheme != "https") || endpoint.User != nil || endpoint.RawQuery != "" || endpoint.Fragment != "" {
				return fmt.Errorf("S3 endpoint must be an HTTP or HTTPS URL without credentials, query, or fragment")
			}
		}
		if healthInterval, err := time.ParseDuration(cfg.S3HealthInterval); err != nil || healthInterval <= 0 {
			return fmt.Errorf("S3 health check interval must be a positive duration")
		}
		if healthTimeout, err := time.ParseDuration(cfg.S3HealthTimeout); err != nil || healthTimeout <= 0 {
			return fmt.Errorf("S3 health check timeout must be a positive duration")
		}
	}

	// Validate auto relay rules file path if specified
	if cfg.AutoRelayRules != "" {
		if _, err := ValidatePath(cfg.AutoRelayRules); err != nil {
			return fmt.Errorf("auto relay rules file: %w", err)
		}
	}
	if cfg.WebhookConfig != "" {
		if _, err := ValidatePath(cfg.WebhookConfig); err != nil {
			return fmt.Errorf("webhook config file: %w", err)
		}
	}
	if cfg.WebhookMaxConcurrency < 0 {
		return fmt.Errorf("webhook max concurrency must be zero or greater")
	}
	if strings.TrimSpace(cfg.WebhookRedisPrefix) == "" {
		return fmt.Errorf("webhook Redis prefix cannot be empty")
	}
	shutdownTimeout, err := time.ParseDuration(cfg.WebhookShutdownTimeout)
	if err != nil || shutdownTimeout <= 0 {
		return fmt.Errorf("webhook shutdown timeout must be a positive duration")
	}

	return nil
}

// NormalizeWebExternalURL validates the browser-visible origin used in
// generated links. The reverse-proxy path remains configured independently by
// BasePathname so callers cannot accidentally apply it twice.
func NormalizeWebExternalURL(value string) (string, error) {
	value = strings.TrimSpace(value)
	if value == "" {
		return "", nil
	}
	parsed, err := url.Parse(value)
	if err != nil || !parsed.IsAbs() || parsed.Host == "" {
		return "", fmt.Errorf("web external URL must be an absolute http or https origin")
	}
	parsed.Scheme = strings.ToLower(parsed.Scheme)
	if parsed.Scheme != "http" && parsed.Scheme != "https" {
		return "", fmt.Errorf("web external URL must use http or https")
	}
	if parsed.User != nil || parsed.RawQuery != "" || parsed.ForceQuery || parsed.Fragment != "" || parsed.Opaque != "" {
		return "", fmt.Errorf("web external URL must not contain credentials, query, or fragment")
	}
	if parsed.Path != "" && parsed.Path != "/" {
		return "", fmt.Errorf("web external URL must not contain a path; use base pathname instead")
	}
	parsed.Path = ""
	parsed.RawPath = ""
	return parsed.String(), nil
}

// MCPAllowAnyOrigin disables MCP browser origin validation. It is an explicit
// opt-out for deployments that control browser access at another layer.
const MCPAllowAnyOrigin = "*"

// WebAllowAnyOrigin disables Web UI and REST API browser origin validation. It
// restores the wildcard CORS policy unauthenticated deployments used to serve
// and is an explicit opt-out for deployments that control browser access at
// another layer.
const WebAllowAnyOrigin = "*"

// parseAllowedOrigins converts a comma-separated browser origin allow list into
// normalized scheme://host[:port] values. OwlMail's own browser-visible origins
// are always accepted and need not be listed. The wildcard turns validation off
// entirely and cannot be combined with an origin, so a typo can never silently
// widen a narrow list.
//
// Both endpoints that take such a list share this parser: two of them would
// drift, and a value an operator copied from one option would then be refused
// by the other. subject names the option in the error an operator reads.
func parseAllowedOrigins(value, subject, wildcard string) ([]string, error) {
	fields := strings.FieldsFunc(value, func(r rune) bool {
		return r == ',' || unicode.IsSpace(r)
	})
	origins := make([]string, 0, len(fields))
	for _, field := range fields {
		if field == wildcard {
			if len(fields) != 1 {
				return nil, fmt.Errorf("%s allowed origins cannot combine %q with an explicit origin", subject, wildcard)
			}
			return []string{wildcard}, nil
		}
		origin, err := NormalizeWebExternalURL(field)
		if err != nil || origin == "" {
			return nil, fmt.Errorf("%s allowed origin %q must be an absolute http or https origin without a path", subject, field)
		}
		origins = append(origins, origin)
	}
	return origins, nil
}

// ParseMCPAllowedOrigins converts the comma-separated extra origins accepted on
// the MCP endpoint into normalized scheme://host[:port] values.
func ParseMCPAllowedOrigins(value string) ([]string, error) {
	return parseAllowedOrigins(value, "MCP", MCPAllowAnyOrigin)
}

// ParseWebAllowedOrigins converts the comma-separated extra origins accepted on
// the Web UI and REST API into normalized scheme://host[:port] values.
func ParseWebAllowedOrigins(value string) ([]string, error) {
	return parseAllowedOrigins(value, "Web", WebAllowAnyOrigin)
}

// NormalizeBasePathname converts a browser-visible URL prefix to the canonical
// form used by both the HTTP router and embedded browser assets. Root is stored
// as an empty string; non-root values have one leading slash and no trailing
// slash.
func NormalizeBasePathname(value string) (string, error) {
	value = strings.TrimSpace(value)
	if value == "" || value == "/" {
		return "", nil
	}
	if strings.ContainsAny(value, "?#\\") || strings.Contains(value, "://") {
		return "", fmt.Errorf("base pathname must be a URL path without query, fragment, backslash, or scheme")
	}
	if strings.ContainsAny(value, ":*+<>()") {
		return "", fmt.Errorf("base pathname cannot contain router metacharacters")
	}
	if !strings.HasPrefix(value, "/") {
		value = "/" + value
	}

	parsed, err := url.ParseRequestURI(value)
	if err != nil || parsed.RawQuery != "" || parsed.Fragment != "" {
		return "", fmt.Errorf("base pathname must be a valid URL path without query or fragment")
	}
	escapedSegments := strings.Split(strings.Trim(parsed.EscapedPath(), "/"), "/")
	normalizedSegments := make([]string, 0, len(escapedSegments))
	for _, segment := range escapedSegments {
		decoded, decodeErr := url.PathUnescape(segment)
		if decodeErr != nil || decoded == "" || decoded == "." || decoded == ".." ||
			strings.ContainsAny(decoded, "/\\%?#:*+<>()") || strings.IndexFunc(decoded, unicode.IsControl) >= 0 {
			return "", fmt.Errorf("base pathname contains an unsafe path segment")
		}
		normalizedSegments = append(normalizedSegments, url.PathEscape(decoded))
	}

	if strings.Contains(parsed.Path, "//") {
		return "", fmt.Errorf("base pathname cannot contain empty path segments")
	}
	return "/" + strings.Join(normalizedSegments, "/"), nil
}

// ValidatePort validates that a port number is within the valid range (1-65535).
func ValidatePort(port int, name string) error {
	if err := validator.ValidatePort(port); err != nil {
		return fmt.Errorf("%s: %w", name, err)
	}
	return nil
}

// ValidateLogLevel validates that the log level is one of the allowed values.
func ValidateLogLevel(level string) error {
	if err := validator.ValidateEnum(level, ValidLogLevels, false); err != nil {
		return fmt.Errorf("log level: %w", err)
	}
	return nil
}

// ValidatePath validates a file path to prevent path traversal attacks.
// Returns the absolute path if valid, or an error if the path is invalid.
func ValidatePath(path string) (string, error) {
	if path == "" {
		return "", fmt.Errorf("path cannot be empty")
	}

	absPath, err := validator.ValidatePath(path, nil)
	if err != nil {
		return "", err
	}

	return absPath, nil
}

// ValidatePathWithOptions validates a file path with custom options.
func ValidatePathWithOptions(path string, allowRelative bool, allowedDirs []string) (string, error) {
	if path == "" {
		return "", fmt.Errorf("path cannot be empty")
	}

	opts := &validator.PathOptions{
		AllowRelative:  allowRelative,
		AllowedDirs:    allowedDirs,
		CheckTraversal: true,
	}

	return validator.ValidatePath(path, opts)
}

// ValidateFileExists validates that a file exists at the given path.
func ValidateFileExists(path string) error {
	return validator.ValidateFileExists(path)
}

// ValidateFileReadable validates that a file exists and is readable.
func ValidateFileReadable(path string) error {
	return validator.ValidateFileReadable(path)
}

// ValidateDirExists validates that a directory exists at the given path.
func ValidateDirExists(path string) error {
	return validator.ValidateDirExists(path)
}

// ValidateDirWritable validates that a directory exists and is writable.
func ValidateDirWritable(path string) error {
	return validator.ValidateDirWritable(path)
}

// ValidateMailDir validates the mail directory configuration.
// If mailDir is empty, startup selects a process-specific temporary directory
// for EML and attachments, with parsed mailbox state held in memory.
// A specified path is checked for safe syntax; runtime storage probes verify
// write access rather than this function.
func ValidateMailDir(mailDir string) error {
	if mailDir == "" {
		// The server resolves an empty value to its default temporary directory.
		return nil
	}

	// Validate path doesn't contain traversal characters
	if _, err := ValidatePath(mailDir); err != nil {
		return fmt.Errorf("mail directory: %w", err)
	}

	return nil
}

// ValidateTLSFiles validates that TLS certificate and key files exist and are readable.
func ValidateTLSFiles(certFile, keyFile string) error {
	if err := ValidateFileReadable(certFile); err != nil {
		return fmt.Errorf("TLS certificate file: %w", err)
	}
	if err := ValidateFileReadable(keyFile); err != nil {
		return fmt.Errorf("TLS key file: %w", err)
	}
	return nil
}

// ValidateHTTPSFiles validates that HTTPS certificate and key files exist and are readable.
func ValidateHTTPSFiles(certFile, keyFile string) error {
	if err := ValidateFileReadable(certFile); err != nil {
		return fmt.Errorf("HTTPS certificate file: %w", err)
	}
	if err := ValidateFileReadable(keyFile); err != nil {
		return fmt.Errorf("HTTPS key file: %w", err)
	}
	return nil
}

// ParseLogLevel parses a log level string and returns a normalized value.
// Returns the default value if the input is invalid.
func ParseLogLevel(levelStr string) string {
	if err := ValidateLogLevel(levelStr); err != nil {
		return "normal"
	}
	return levelStr
}

// ValidateListenerPort permits zero for OS-selected SMTP and HTTP listener ports.
// Outgoing ports and SMTPS retain their separate contracts.
func ValidateListenerPort(port int, name string) error {
	if port == 0 {
		return nil
	}
	return ValidatePort(port, name)
}
