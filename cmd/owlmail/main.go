package main

import (
	"context"
	"crypto/rand"
	"encoding/base64"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net"
	"net/url"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/soulteary/owlmail/internal/api"
	"github.com/soulteary/owlmail/internal/attachmentstore"
	"github.com/soulteary/owlmail/internal/common"
	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/identity"
	"github.com/soulteary/owlmail/internal/mailbox"
	"github.com/soulteary/owlmail/internal/mailserver"
	"github.com/soulteary/owlmail/internal/mcpserver"
	"github.com/soulteary/owlmail/internal/outgoing"
	"github.com/soulteary/owlmail/internal/sendmail"
	webhooknotify "github.com/soulteary/owlmail/internal/webhook"
)

const generatedWebPasswordBytes = 24
const mcpRefreshErrorLogInterval = time.Minute

const (
	defaultAttachmentMigrationRetries    = 3
	defaultAttachmentMigrationTimeout    = 5 * time.Minute
	defaultAttachmentMigrationRetryDelay = time.Second
)

type webAuthCompletion struct {
	generatedPassword bool
	defaultedUsername bool
}

func completeWebAuthConfig(cfg *config.Config, randomSource io.Reader) (webAuthCompletion, error) {
	if cfg == nil {
		return webAuthCompletion{}, fmt.Errorf("config is nil")
	}

	switch {
	case cfg.WebUser != "" && cfg.WebPassword == "":
		if randomSource == nil {
			return webAuthCompletion{}, fmt.Errorf("generate HTTP Basic Auth password: random source is nil")
		}
		passwordBytes := make([]byte, generatedWebPasswordBytes)
		if _, err := io.ReadFull(randomSource, passwordBytes); err != nil {
			return webAuthCompletion{}, fmt.Errorf("generate HTTP Basic Auth password: %w", err)
		}
		cfg.WebPassword = base64.RawURLEncoding.EncodeToString(passwordBytes)
		return webAuthCompletion{generatedPassword: true}, nil
	case cfg.WebUser == "" && cfg.WebPassword != "":
		cfg.WebUser = "admin"
		return webAuthCompletion{defaultedUsername: true}, nil
	default:
		return webAuthCompletion{}, nil
	}
}

func reportWebAuthCompletion(cfg *config.Config, completion webAuthCompletion, output io.Writer) error {
	if completion.generatedPassword {
		if output == nil {
			return fmt.Errorf("print generated HTTP Basic Auth password: output is nil")
		}
		message := fmt.Sprintf("OwlMail generated a temporary HTTP Basic Auth password for user %q: %s (set -web-password or OWLMAIL_WEB_PASSWORD for a stable password)", cfg.WebUser, cfg.WebPassword)
		if err := writeStartupNotice(output, cfg.LogFormat, message); err != nil {
			return fmt.Errorf("print generated HTTP Basic Auth password: %w", err)
		}
	}
	if completion.defaultedUsername && output != nil {
		_ = writeStartupNotice(output, cfg.LogFormat, "OwlMail defaulted the HTTP Basic Auth username to \"admin\" because only a password was configured")
	}
	return nil
}

func writeStartupNotice(output io.Writer, format, message string) error {
	if strings.EqualFold(strings.TrimSpace(format), "json") {
		encoded, err := json.Marshal(map[string]string{"level": "info", "service": "owlmail", "message": message})
		if err != nil {
			return err
		}
		_, err = fmt.Fprintln(output, string(encoded))
		return err
	}
	_, err := fmt.Fprintln(output, message)
	return err
}

// parseLogLevel parses log level string and returns LogLevel
func parseLogLevel(levelStr string) common.LogLevel {
	switch levelStr {
	case "silent":
		return common.LogLevelSilent
	case "verbose":
		return common.LogLevelVerbose
	default:
		return common.LogLevelNormal
	}
}

// setupOutgoingTransportConfig validates transport settings without reading relay rules.
func setupOutgoingTransportConfig(cfg *config.Config) (*outgoing.OutgoingConfig, error) {
	if cfg.OutgoingHost == "" {
		return nil, nil
	}

	outgoingConfig := &outgoing.OutgoingConfig{
		Host:                cfg.OutgoingHost,
		Port:                cfg.OutgoingPort,
		User:                cfg.OutgoingUser,
		Password:            cfg.OutgoingPass,
		Secure:              cfg.OutgoingSecure,
		TLSMode:             outgoing.TLSMode(cfg.OutgoingTLSMode),
		InsecureSkipVerify:  cfg.OutgoingInsecureSkipVerify,
		ConnectTimeout:      cfg.OutgoingConnectTimeout,
		TLSHandshakeTimeout: cfg.OutgoingTLSHandshakeTimeout,
		AuthTimeout:         cfg.OutgoingAuthTimeout,
		EnvelopeTimeout:     cfg.OutgoingEnvelopeTimeout,
		DataTimeout:         cfg.OutgoingDataTimeout,
		QuitTimeout:         cfg.OutgoingQuitTimeout,
		AutoRelay:           cfg.AutoRelay,
		AutoRelayAddr:       cfg.AutoRelayAddr,
	}
	if err := outgoingConfig.Validate(); err != nil {
		return nil, err
	}

	return outgoingConfig, nil
}

// setupOutgoingConfig also loads rule files for the server's startup snapshot.
func setupOutgoingConfig(cfg *config.Config) (*outgoing.OutgoingConfig, error) {
	outgoingConfig, err := setupOutgoingTransportConfig(cfg)
	if err != nil || outgoingConfig == nil {
		return outgoingConfig, err
	}

	// Load auto relay rules from JSON file if provided
	if cfg.AutoRelayRules != "" {
		allowRules, denyRules, err := loadAutoRelayRules(cfg.AutoRelayRules)
		if err != nil {
			return nil, fmt.Errorf("failed to load auto relay rules: %w", err)
		}
		outgoingConfig.AllowRules = allowRules
		outgoingConfig.DenyRules = denyRules
		if len(allowRules) > 0 || len(denyRules) > 0 {
			common.Log("Loaded auto relay rules: %d allow rules, %d deny rules", len(allowRules), len(denyRules))
		}
	}

	return outgoingConfig, nil
}

// setupAuthConfig creates required SMTP authentication configuration. When
// both credentials are omitted OwlMail uses NO AUTH mode.
func setupAuthConfig(cfg *config.Config) (*mailserver.SMTPAuthConfig, error) {
	if cfg == nil {
		return nil, fmt.Errorf("config is nil")
	}
	if (cfg.SMTPUser == "") != (cfg.SMTPPassword == "") {
		return nil, fmt.Errorf("SMTP username and password must be configured together")
	}
	if cfg.SMTPUser == "" {
		return nil, nil
	}
	return &mailserver.SMTPAuthConfig{
		Username: cfg.SMTPUser,
		Password: cfg.SMTPPassword,
		Enabled:  true,
	}, nil
}

// setupTLSConfig creates TLS configuration from config
func setupTLSConfig(cfg *config.Config) *mailserver.TLSConfig {
	if !cfg.TLSEnabled {
		return nil
	}
	return &mailserver.TLSConfig{
		CertFile: cfg.TLSCertFile,
		KeyFile:  cfg.TLSKeyFile,
		Enabled:  true,
	}
}

func setupAttachmentStore(cfg *config.Config) (attachmentstore.Store, error) {
	if cfg == nil {
		return nil, fmt.Errorf("config is nil")
	}
	if !cfg.S3Enabled {
		return nil, nil
	}
	store, err := attachmentstore.NewS3(context.Background(), attachmentstore.S3Config{
		Endpoint:        cfg.S3Endpoint,
		Region:          cfg.S3Region,
		Bucket:          cfg.S3Bucket,
		Prefix:          cfg.S3Prefix,
		AccessKeyID:     cfg.S3AccessKeyID,
		SecretAccessKey: cfg.S3SecretAccessKey,
		SessionToken:    cfg.S3SessionToken,
		UsePathStyle:    cfg.S3UsePathStyle,
	})
	if err != nil {
		return nil, fmt.Errorf("configure S3 attachment storage: %w", err)
	}
	return store, nil
}

func setupAttachmentHealth(store attachmentstore.Store, cfg *config.Config) (*attachmentstore.HealthMonitor, error) {
	if cfg == nil {
		return nil, fmt.Errorf("config is nil")
	}
	if store == nil {
		return nil, nil
	}
	interval, err := time.ParseDuration(cfg.S3HealthInterval)
	if err != nil || interval <= 0 {
		return nil, fmt.Errorf("invalid S3 health check interval")
	}
	timeout, err := time.ParseDuration(cfg.S3HealthTimeout)
	if err != nil || timeout <= 0 {
		return nil, fmt.Errorf("invalid S3 health check timeout")
	}
	monitor, err := attachmentstore.NewHealthMonitor(store, interval, timeout)
	if err != nil {
		return nil, err
	}
	if cfg.S3StartupCheck {
		status := monitor.ProbeNow(context.Background())
		if !status.Ready() {
			_ = monitor.Close()
			return nil, fmt.Errorf("S3 startup check failed: %s", status.ErrorCategory)
		}
	}
	monitor.Start(context.Background())
	return monitor, nil
}

type attachmentMigrationFlagRefs struct {
	dryRun         *bool
	deleteLocal    *bool
	retries        *int
	attemptTimeout *time.Duration
	retryDelay     *time.Duration
}

func defineAttachmentMigrationFlags(fs *flag.FlagSet) attachmentMigrationFlagRefs {
	return attachmentMigrationFlagRefs{
		dryRun:         fs.Bool("dry-run", false, "Validate and report migration work without remote or local writes"),
		deleteLocal:    fs.Bool("delete-local", false, "Delete each local attachment only after verified upload and metadata commit"),
		retries:        fs.Int("retries", defaultAttachmentMigrationRetries, "Retry count from 0 to 100 after the initial attempt for each attachment"),
		attemptTimeout: fs.Duration("migration-attempt-timeout", defaultAttachmentMigrationTimeout, "Timeout for each upload and verification attempt"),
		retryDelay:     fs.Duration("migration-retry-delay", defaultAttachmentMigrationRetryDelay, "Delay between migration attempts"),
	}
}

func attachmentMigrationConfigDefaults(args []string) (*config.Config, error) {
	scan := flag.NewFlagSet("migrate-attachments-config", flag.ContinueOnError)
	scan.SetOutput(io.Discard)
	refs := config.DefineFlags(scan)
	defineAttachmentMigrationFlags(scan)
	if config.HelpRequested(args, scan) {
		// Let the real FlagSet below render usage to the caller-selected
		// stderr stream. Configuration defaults do not affect help text.
		return config.DefaultConfig(), nil
	}
	if err := scan.Parse(args); err != nil {
		return nil, err
	}
	path := strings.TrimSpace(config.ResolveConfig(scan, refs).ConfigFile)
	if path == "" {
		return config.DefaultConfig(), nil
	}
	return config.LoadConfigFile(path)
}

func runAttachmentMigration(ctx context.Context, args []string, stdout, stderr io.Writer) error {
	defaults, err := attachmentMigrationConfigDefaults(args)
	if err != nil {
		return err
	}
	fs := flag.NewFlagSet("migrate-attachments", flag.ContinueOnError)
	fs.SetOutput(stderr)
	refs := config.DefineFlagsWithDefaults(fs, defaults)
	migrationFlags := defineAttachmentMigrationFlags(fs)
	if err := fs.Parse(args); err != nil {
		return err
	}
	if fs.NArg() != 0 {
		return fmt.Errorf("unexpected migration arguments: %v", fs.Args())
	}
	cfg := config.ResolveConfig(fs, refs)
	if !cfg.S3Enabled {
		return fmt.Errorf("attachment migration requires -s3-enabled or OWLMAIL_S3_ENABLED=true")
	}
	if cfg.MailDir == "" {
		return fmt.Errorf("attachment migration requires -mail-directory or OWLMAIL_MAIL_DIR")
	}
	store, err := setupAttachmentStore(cfg)
	if err != nil {
		return err
	}
	progressWriter := stdout
	if progressWriter == nil {
		progressWriter = io.Discard
	}
	summary, migrationErr := mailserver.MigrateLocalAttachments(ctx, cfg.MailDir, store, mailserver.AttachmentMigrationOptions{
		DryRun:         *migrationFlags.dryRun,
		DeleteLocal:    *migrationFlags.deleteLocal,
		Retries:        *migrationFlags.retries,
		AttemptTimeout: *migrationFlags.attemptTimeout,
		RetryDelay:     *migrationFlags.retryDelay,
		Progress: func(progress mailserver.AttachmentMigrationProgress) {
			if progress.Status == "retrying" {
				_, _ = fmt.Fprintf(progressWriter, "%s %s/%s attempt=%d error=%v\n", progress.Status, progress.EmailID, progress.Filename, progress.Attempt, progress.Err)
				return
			}
			_, _ = fmt.Fprintf(progressWriter, "%s %s/%s\n", progress.Status, progress.EmailID, progress.Filename)
		},
	})
	encodedSummary, encodeErr := json.Marshal(summary)
	if encodeErr == nil {
		_, _ = fmt.Fprintf(progressWriter, "summary %s\n", encodedSummary)
	}
	return errors.Join(migrationErr, encodeErr)
}

func setupStoragePolicy(cfg *config.Config) (mailserver.StoragePolicy, error) {
	if cfg == nil {
		return mailserver.StoragePolicy{}, fmt.Errorf("config is nil")
	}
	interval := cfg.MailCleanupInterval
	if interval == "" {
		interval = config.DefaultMailCleanupInterval
	}
	cleanupInterval, err := time.ParseDuration(interval)
	if err != nil || cleanupInterval <= 0 {
		return mailserver.StoragePolicy{}, fmt.Errorf("invalid mail cleanup interval %q", interval)
	}
	return mailserver.StoragePolicy{
		MaxAge:          time.Duration(cfg.MailRetentionDays) * 24 * time.Hour,
		MaxMessages:     cfg.MailMaxMessages,
		MaxDiskBytes:    int64(cfg.MailMaxDiskMB) * 1024 * 1024,
		CleanupInterval: cleanupInterval,
	}, nil
}

// registerEventHandlers installs standalone content logging. Owned storage logs
// internal message IDs instead, without publishing subjects or sender addresses.
func registerEventHandlers(server *mailserver.MailServer) {
	if server == nil || server.RequiresOwnership() {
		return
	}

	server.On("new", func(email *mailserver.Email) {
		if email == nil {
			common.Log("New email received: (nil email)")
			return
		}
		fromAddr := "unknown"
		if len(email.From) > 0 && email.From[0] != nil {
			fromAddr = email.From[0].Address
		}
		subject := email.Subject
		if subject == "" {
			subject = "(no subject)"
		}
		common.Log("New email received: %s (from: %s)", subject, fromAddr)
		common.Verbose("Email details - ID: %s, Size: %s, Attachments: %d", email.ID, email.SizeHuman, len(email.Attachments))
	})
	server.On("delete", func(email *mailserver.Email) {
		if email == nil {
			common.Log("Email deleted: (nil email)")
			return
		}
		subject := email.Subject
		if subject == "" {
			subject = "(no subject)"
		}
		common.Log("Email deleted: %s", subject)
		common.Verbose("Deleted email ID: %s", email.ID)
	})
}

func setupWebhookDispatcher(cfg *config.Config) (*webhooknotify.Dispatcher, error) {
	if cfg == nil {
		return nil, fmt.Errorf("config is nil")
	}
	if cfg.WebhookConfig == "" {
		return nil, nil
	}

	dispatcher, err := webhooknotify.Load(cfg.WebhookConfig, nil)
	if err != nil {
		return nil, fmt.Errorf("failed to load webhook forwarding config: %w", err)
	}
	return dispatcher, nil
}

func registerWebhookHandler(server *mailserver.MailServer, dispatcher *webhooknotify.Dispatcher, maxConcurrency int) error {
	if server == nil || dispatcher == nil {
		return nil
	}
	service, err := webhooknotify.NewService(dispatcher, webhooknotify.ServiceOptions{
		MaxConcurrency: maxConcurrency,
		SpoolDir:       server.GetMailDir(),
		OnResults:      logWebhookResults,
	})
	if err != nil {
		return fmt.Errorf("create webhook service: %w", err)
	}
	if err := registerWebhookService(server, service); err != nil {
		_ = service.Close()
		return err
	}
	if err := server.AddCloser(service); err != nil {
		_ = service.Close()
		return fmt.Errorf("register webhook closer: %w", err)
	}
	if maxConcurrency == 0 {
		common.Log("Webhook forwarding enabled with %d target(s), unlimited concurrency", dispatcher.TargetCount())
	} else {
		common.Log("Webhook forwarding enabled with %d target(s), concurrency limit %d", dispatcher.TargetCount(), maxConcurrency)
	}
	return nil
}

func setupWebhookService(cfg *config.Config, dispatcher *webhooknotify.Dispatcher, spoolDir string) (*webhooknotify.Service, error) {
	if cfg == nil {
		return nil, fmt.Errorf("config is nil")
	}
	if dispatcher == nil {
		return nil, nil
	}
	shutdownTimeout, err := time.ParseDuration(cfg.WebhookShutdownTimeout)
	if err != nil || shutdownTimeout <= 0 {
		return nil, fmt.Errorf("invalid webhook shutdown timeout %q", cfg.WebhookShutdownTimeout)
	}
	service, err := webhooknotify.NewService(dispatcher, webhooknotify.ServiceOptions{
		RedisURL: cfg.WebhookRedisURL, RedisPrefix: cfg.WebhookRedisPrefix,
		MaxConcurrency: cfg.WebhookMaxConcurrency, ShutdownTimeout: shutdownTimeout,
		SpoolDir:  spoolDir,
		OnResults: logWebhookResults,
	})
	if err != nil {
		return nil, fmt.Errorf("create webhook delivery service: %w", err)
	}
	return service, nil
}

type webhookHandoffService interface {
	Enqueue(*mailserver.Email) error
	Commit(string) error
	Abort(string) error
	RecoverAcceptedPending() error
}

func registerWebhookService(server *mailserver.MailServer, service webhookHandoffService) error {
	if server == nil || service == nil {
		return nil
	}
	if err := server.OnSynchronous("new", func(email *mailserver.Email) error {
		return service.Enqueue(email)
	}); err != nil {
		return fmt.Errorf("register webhook queue handoff: %w", err)
	}
	server.On("new", func(email *mailserver.Email) {
		if err := service.Commit(email.ID); err != nil {
			common.Error("Failed to commit webhook queue handoff: %v", err)
		}
	})
	server.On("new-rollback", func(email *mailserver.Email) {
		if email == nil {
			return
		}
		if err := service.Abort(email.ID); err != nil {
			common.Error("Failed to discard rejected webhook queue handoff: %v", err)
		}
	})
	if err := service.RecoverAcceptedPending(); err != nil {
		return fmt.Errorf("recover accepted webhook queue handoffs: %w", err)
	}
	for _, email := range server.GetAllEmail() {
		if err := service.Commit(email.ID); err != nil {
			return fmt.Errorf("recover webhook queue handoff for %s: %w", email.ID, err)
		}
	}
	return nil
}

func logWebhookResults(deliveryID string, results []webhooknotify.Result) {
	for _, result := range results {
		if result.Err != nil {
			common.Error("Webhook delivery %q to %q failed after %d attempt(s): %v", deliveryID, result.Target, result.Attempts, result.Err)
			continue
		}
		common.Verbose("Webhook delivery %q to %q succeeded with HTTP %d", deliveryID, result.Target, result.StatusCode)
	}
}

// startAPIServer creates and starts the API server
func startAPIServer(server *mailserver.MailServer, cfg *config.Config) (*api.API, error) {
	if server == nil {
		return nil, fmt.Errorf("mail server is nil")
	}
	if cfg == nil {
		return nil, fmt.Errorf("config is nil")
	}

	extraTools, err := mcpserver.ResolveExtraTools(cfg)
	if err != nil {
		return nil, err
	}
	if err := server.InitializeRelayService(); err != nil {
		return nil, fmt.Errorf("initialize durable relay: %w", err)
	}
	if err := configureStoragePolicyForMode(server, cfg); err != nil {
		return nil, err
	}
	if cfg.DisableWeb {
		// The delivery pipeline owns durable relay jobs and source leases.
		// Keep it active in SMTP-only mode without binding an HTTP listener.
		boundConfig := *cfg
		boundConfig.SMTPPort = server.GetPort()
		if err := publishListenInfo(&boundConfig, server, nil); err != nil {
			return nil, err
		}
		if os.Getpid() == 1 {
			if err := publishContainerProbeConfig(&boundConfig, server.GetMailDir(), containerProbeConfigPath, "/proc/1/stat"); err != nil {
				return nil, err
			}
		}
		if err := server.StartRelayRecovery(); err != nil {
			return nil, err
		}
		common.Log("SMTP-only mode: Web, REST, WebSocket and HTTP MCP listener disabled")
		return nil, nil
	}
	var apiServer *api.API
	if cfg.Mode == "multiuser" {
		proxy, err := identity.NewProxy(cfg.IdentityNamespace, strings.Split(cfg.IdentityTrustedProxies, ","), cfg.IdentitySubjectHeader, cfg.IdentityEmailHeader, cfg.IdentityVerifiedHeader)
		if err != nil {
			return nil, err
		}
		apiServer, err = api.NewMultiuserAPIWithHTTPS(server, cfg.WebPort, cfg.WebHost, cfg.HTTPSEnabled, cfg.HTTPSCertFile, cfg.HTTPSKeyFile, api.MultiuserOptions{Proxy: proxy, Store: server.MailboxControl(), ClaimPolicy: mailbox.ClaimPolicy(cfg.ClaimPolicy)})
		if err != nil {
			return nil, err
		}
	} else {
		apiServer = api.NewAPIWithHTTPSDeferredRecovery(server, cfg.WebPort, cfg.WebHost, cfg.WebUser, cfg.WebPassword, cfg.HTTPSEnabled, cfg.HTTPSCertFile, cfg.HTTPSKeyFile)
	}
	apiServer.SetWebhookService(server.WebhookService())
	if err := server.AddCloser(apiServer); err != nil {
		_ = apiServer.Close()
		return nil, err
	}
	apiServer.SetMailDevRESTCompat(cfg.MailDevRESTCompat)
	apiServer.SetMailCatcherRESTCompat(cfg.MailCatcherRESTCompat)
	apiServer.SetMetricsEnabled(cfg.MetricsEnabled)
	if err := apiServer.SetBasePathname(cfg.BasePathname); err != nil {
		return nil, err
	}
	externalScheme, err := normalizedWebExternalScheme(cfg)
	if err != nil {
		return nil, err
	}
	if err := apiServer.SetExternalScheme(externalScheme); err != nil {
		return nil, err
	}
	webBrowserOrigins, err := webAllowedOrigins(cfg)
	if err != nil {
		return nil, err
	}
	if err := apiServer.SetWebAllowedOrigins(webBrowserOrigins); err != nil {
		return nil, err
	}
	webBrowserOrigins = apiServer.WebAllowedOrigins()
	var mcpBrowserOrigins []string
	var httpMCPService *mcpserver.Service
	if cfg.MCPEnabled {
		sessionTimeout, err := time.ParseDuration(cfg.MCPSessionTimeout)
		if err != nil || sessionTimeout <= 0 {
			return nil, fmt.Errorf("invalid MCP session timeout %q", cfg.MCPSessionTimeout)
		}
		shutdownTimeout, err := time.ParseDuration(cfg.MCPShutdownTimeout)
		if err != nil || shutdownTimeout <= 0 {
			return nil, fmt.Errorf("invalid MCP shutdown timeout %q", cfg.MCPShutdownTimeout)
		}
		webBaseURL, err := mcpWebBaseURL(cfg)
		if err != nil {
			return nil, err
		}
		mcpService, err := mcpserver.New(server, mcpserver.Options{
			ExtraTools:     extraTools,
			SessionTimeout: sessionTimeout, ShutdownTimeout: shutdownTimeout, WebBaseURL: webBaseURL,
		})
		if err != nil {
			return nil, fmt.Errorf("create MCP service: %w", err)
		}
		allowedOrigins, err := mcpAllowedOrigins(cfg)
		if err != nil {
			_ = mcpService.Close()
			return nil, err
		}
		if err := apiServer.SetMCPAllowedOrigins(allowedOrigins); err != nil {
			_ = mcpService.Close()
			return nil, err
		}
		// Read the list back from the API: it stores the canonical form the
		// guard compares against, which is what an operator needs to see when
		// a request is refused. The configured spelling may be percent-encoded
		// or use a different but equivalent notation.
		httpMCPService = mcpService
		mcpBrowserOrigins = apiServer.MCPAllowedOrigins()
		if err := apiServer.SetMCPHandler(mcpService); err != nil {
			_ = mcpService.Close()
			return nil, err
		}
		if err := server.AddCloser(mcpService); err != nil {
			_ = mcpService.Close()
			return nil, fmt.Errorf("register MCP service closer: %w", err)
		}
	}

	protocol := "http"
	if cfg.HTTPSEnabled {
		protocol = "https"
	}
	if cfg.MCPEnabled {
		common.Log("%s enabled at %s://%s:%d%s/mcp (modern stateless; legacy idle timeout: %s)", extraTools.Description(), protocol, cfg.WebHost, cfg.WebPort, cfg.BasePathname, cfg.MCPSessionTimeout)
		// A rejected browser origin answers 403 with no list attached, so record
		// the configured extras once instead of leaving operators to guess.
		if len(mcpBrowserOrigins) > 0 {
			common.Log("%s also accepts browser origins: %s (OwlMail's own origins are always accepted)", extraTools.Description(), strings.Join(mcpBrowserOrigins, ", "))
		}
	}
	if cfg.MailDevRESTCompat {
		common.Log("MailDev REST compatibility facade enabled at %s://%s:%d%s/api", protocol, cfg.WebHost, cfg.WebPort, cfg.BasePathname)
	}
	if cfg.MailCatcherRESTCompat {
		common.Log("MailCatcher REST compatibility facade enabled at %s://%s:%d%s/messages", protocol, cfg.WebHost, cfg.WebPort, cfg.BasePathname)
	}
	common.Log("Starting OwlMail Web API on %s://%s:%d", protocol, cfg.WebHost, cfg.WebPort)
	// A rejected browser origin answers 403 with no list attached, and the
	// wildcard opt-out leaves no visible trace at all, so both are recorded
	// once rather than left for an operator to infer from a failing page.
	if len(webBrowserOrigins) == 1 && webBrowserOrigins[0] == config.WebAllowAnyOrigin {
		common.Log("Web browser origin validation is disabled by -web-allowed-origins '*'; any page a browser visits can read the mailbox")
	} else if len(webBrowserOrigins) > 0 {
		common.Log("Web API also accepts browser origins: %s (OwlMail's own origins are always accepted)", strings.Join(webBrowserOrigins, ", "))
	}
	if cfg.WebUser != "" && cfg.WebPassword != "" {
		common.Log("HTTP Basic Auth enabled for user: %s", cfg.WebUser)
	}
	if cfg.HTTPSEnabled {
		if cfg.HTTPSCertFile != "" {
			common.Log("HTTPS enabled with certificate: %s", cfg.HTTPSCertFile)
		} else {
			common.Log("HTTPS enabled (no certificate file specified)")
		}
	}

	if err := apiServer.StartWithCertificateReady(func(certificates [][]byte) error {
		boundConfig := *cfg
		boundConfig.SMTPPort = server.GetPort()
		boundConfig.WebPort = apiServer.GetPort()
		if httpMCPService != nil {
			webBaseURL, err := mcpWebBaseURL(&boundConfig)
			if err != nil {
				return err
			}
			if err := httpMCPService.SetWebBaseURL(webBaseURL); err != nil {
				return err
			}
		}
		if err := publishListenInfo(&boundConfig, server, apiServer); err != nil {
			return err
		}
		common.Log("OwlMail Web API listening on %s://%s", protocol, net.JoinHostPort(cfg.WebHost, strconv.Itoa(boundConfig.WebPort)))
		if os.Getpid() == 1 {
			if err := publishContainerProbeConfig(&boundConfig, server.GetMailDir(), containerProbeConfigPath, "/proc/1/stat", certificates...); err != nil {
				return fmt.Errorf("publish container probe configuration: %w", err)
			}
		}
		apiServer.StartRelayRecovery()
		return nil
	}); err != nil {
		return nil, fmt.Errorf("failed to start API server: %w", err)
	}

	return apiServer, nil
}

// webAllowedOrigins collects the browser origins accepted on the Web UI and
// REST API beyond the ones the listener already answers on. A configured
// browser-visible external URL is one of them: telling OwlMail where browsers
// reach it also tells it which origin is legitimate behind a reverse proxy.
func webAllowedOrigins(cfg *config.Config) ([]string, error) {
	origins, err := config.ParseWebAllowedOrigins(cfg.WebAllowedOrigins)
	if err != nil {
		return nil, err
	}
	if len(origins) == 1 && origins[0] == config.WebAllowAnyOrigin {
		return origins, nil
	}
	externalURL, err := config.NormalizeWebExternalURL(cfg.WebExternalURL)
	if err != nil {
		return nil, err
	}
	if externalURL != "" {
		origins = append(origins, externalURL)
	}
	return origins, nil
}

// mcpAllowedOrigins collects the browser origins accepted on /mcp beyond the
// ones the listener already answers on. A configured browser-visible external
// URL is one of them: telling OwlMail where browsers reach it also tells it
// which origin is legitimate behind a reverse proxy.
func mcpAllowedOrigins(cfg *config.Config) ([]string, error) {
	origins, err := config.ParseMCPAllowedOrigins(cfg.MCPAllowedOrigins)
	if err != nil {
		return nil, err
	}
	if len(origins) == 1 && origins[0] == config.MCPAllowAnyOrigin {
		return origins, nil
	}
	externalURL, err := config.NormalizeWebExternalURL(cfg.WebExternalURL)
	if err != nil {
		return nil, err
	}
	if externalURL != "" {
		origins = append(origins, externalURL)
	}
	return origins, nil
}

func normalizedWebExternalScheme(cfg *config.Config) (string, error) {
	externalURL, err := config.NormalizeWebExternalURL(cfg.WebExternalURL)
	if err != nil {
		return "", err
	}
	if externalURL == "" {
		return cfg.WebExternalScheme, nil
	}
	parsedExternalURL, err := url.Parse(externalURL)
	if err != nil {
		return "", fmt.Errorf("invalid Web external URL: %w", err)
	}
	return parsedExternalURL.Scheme, nil
}

func mcpWebBaseURL(cfg *config.Config) (string, error) {
	if cfg == nil {
		return "", fmt.Errorf("config is nil")
	}
	basePathname, err := config.NormalizeBasePathname(cfg.BasePathname)
	if err != nil {
		return "", err
	}
	externalURL, err := config.NormalizeWebExternalURL(cfg.WebExternalURL)
	if err != nil {
		return "", err
	}
	if externalURL != "" {
		return externalURL + basePathname, nil
	}

	if cfg.WebPort == 0 {
		// HTTP startup fills this after bind. A stdio observer may resolve a
		// live owner's discovery file; otherwise omit browser links entirely.
		if cfg.ListenInfoFile == "" {
			return "", nil
		}
		resolved, err := resolveProbeListenerPorts(cfg)
		if err != nil {
			return "", nil
		}
		copy := *resolved
		return mcpWebBaseURL(&copy)
	}
	scheme := cfg.WebExternalScheme
	if scheme == "" {
		scheme = "http"
		if cfg.HTTPSEnabled {
			scheme = "https"
		}
	}
	host := cfg.WebHost
	if host == "" || host == "0.0.0.0" || host == "::" || host == "[::]" {
		host = "localhost"
	} else if strings.HasPrefix(host, "[") && strings.HasSuffix(host, "]") {
		host = strings.TrimSuffix(strings.TrimPrefix(host, "["), "]")
	}
	origin := (&url.URL{Scheme: scheme, Host: net.JoinHostPort(host, strconv.Itoa(cfg.WebPort))}).String()
	return origin + basePathname, nil
}

// setupGracefulShutdown sets up signal handling for graceful shutdown
func setupGracefulShutdown(server *mailserver.MailServer) {
	if server == nil {
		return
	}

	sigChan := make(chan os.Signal, 1)
	signal.Notify(sigChan, os.Interrupt, syscall.SIGTERM)

	go func() {
		sig := <-sigChan
		common.Log("Shutting down mail server... (signal: %v)", sig)
		common.Verbose("Received shutdown signal, closing connections...")
		if err := server.Close(); err != nil {
			common.Error("Error closing server: %v", err)
		}
		os.Exit(0)
	}()
}

// initializeApplication initializes the application (logger, etc.)
func initializeApplication(cfg *config.Config) error {
	if cfg == nil {
		return fmt.Errorf("config is nil")
	}
	if err := config.ValidateModeRuntime(cfg); err != nil {
		return err
	}
	if err := config.ValidateWebMode(cfg); err != nil {
		return err
	}
	// Validate before Web authentication can fill missing credentials and
	// before creating the mailbox or starting any listeners.
	if _, err := mcpserver.ResolveExtraTools(cfg); err != nil {
		return err
	}
	if cfg.LogFormat == "" {
		cfg.LogFormat = "console"
	}
	if err := config.ValidateLogFormat(cfg.LogFormat); err != nil {
		return err
	}
	level := parseLogLevel(cfg.LogLevel)
	common.InitLoggerWithFormat(level, cfg.LogFormat)
	basePathname, err := config.NormalizeBasePathname(cfg.BasePathname)
	if err != nil {
		return err
	}
	cfg.BasePathname = basePathname
	if cfg.DisableWeb {
		return nil
	}
	completion, err := completeWebAuthConfig(cfg, rand.Reader)
	if err != nil {
		return err
	}
	return reportWebAuthCompletion(cfg, completion, os.Stderr)
}

func setupMailboxIndex(cfg *config.Config) (mailserver.MailboxIndex, error) {
	if cfg == nil {
		return nil, fmt.Errorf("config is nil")
	}
	if cfg.MailIndexPath == "" {
		return nil, nil
	}
	if err := mailserver.ValidateMailboxIndexPath(cfg.MailDir, cfg.MailIndexPath); err != nil {
		return nil, err
	}
	index, err := mailserver.NewSQLiteMailboxIndex(cfg.MailIndexPath)
	if err != nil {
		return nil, fmt.Errorf("open SQLite mailbox index: %w", err)
	}
	return index, nil
}

// createMailServer creates and configures the mail server
func createMailServer(cfg *config.Config) (*mailserver.MailServer, error) {
	if cfg == nil {
		return nil, fmt.Errorf("config is nil")
	}
	if cfg.SMTPMaxConcurrency < 0 {
		return nil, fmt.Errorf("SMTP max concurrency must be a non-negative integer")
	}

	if cfg.Mode == "multiuser" {
		if err := validateControlLocation(cfg); err != nil {
			return nil, err
		}
	}
	routed, err := setupMultiuserIngress(cfg)
	if err != nil {
		return nil, err
	}
	routedOwned := routed != nil
	defer func() {
		if routedOwned {
			_ = routed.Control.Close()
		}
	}()
	// Validate and compile webhook configuration before starting server resources.
	webhookDispatcher, err := setupWebhookDispatcher(cfg)
	if err != nil {
		return nil, err
	}

	// Setup outgoing mail config if provided
	outgoingConfig, err := setupOutgoingConfig(cfg)
	if err != nil {
		return nil, fmt.Errorf("failed to setup outgoing config: %w", err)
	}

	// Setup SMTP authentication config
	authConfig, err := setupAuthConfig(cfg)
	if err != nil {
		return nil, err
	}

	// Setup TLS config
	tlsConfig := setupTLSConfig(cfg)
	if cfg.SMTPAuthRequireTLS && tlsConfig == nil {
		return nil, fmt.Errorf("SMTP AUTH cannot require TLS without an enabled TLS configuration")
	}
	attachmentStore, err := setupAttachmentStore(cfg)
	if err != nil {
		return nil, err
	}
	attachmentHealth, err := setupAttachmentHealth(attachmentStore, cfg)
	if err != nil {
		return nil, err
	}
	healthOwned := attachmentHealth != nil
	defer func() {
		if healthOwned {
			_ = attachmentHealth.Close()
		}
	}()
	var healthProvider attachmentstore.ReadinessProvider
	if attachmentHealth != nil {
		healthProvider = attachmentHealth
	}
	maxMessageMB := cfg.SMTPMaxMessageMB
	if maxMessageMB == 0 {
		maxMessageMB = config.DefaultSMTPMaxMessageMB
	}
	if maxMessageMB < 0 {
		return nil, fmt.Errorf("SMTP max message size must be greater than zero")
	}
	const maxMessageMBWithoutOverflow = int64(^uint64(0)>>1) >> 20
	if int64(maxMessageMB) > maxMessageMBWithoutOverflow {
		return nil, fmt.Errorf("SMTP max message size is too large")
	}
	readTimeoutValue := cfg.SMTPReadTimeout
	if readTimeoutValue == "" {
		readTimeoutValue = config.DefaultSMTPReadTimeout
	}
	readTimeout, err := time.ParseDuration(readTimeoutValue)
	if err != nil || readTimeout <= 0 {
		return nil, fmt.Errorf("SMTP read timeout must be a positive duration")
	}
	writeTimeoutValue := cfg.SMTPWriteTimeout
	if writeTimeoutValue == "" {
		writeTimeoutValue = config.DefaultSMTPWriteTimeout
	}
	writeTimeout, err := time.ParseDuration(writeTimeoutValue)
	if err != nil || writeTimeout <= 0 {
		return nil, fmt.Errorf("SMTP write timeout must be a positive duration")
	}
	maxRecipients := cfg.SMTPMaxRecipients
	if maxRecipients == 0 {
		maxRecipients = config.DefaultSMTPMaxRecipients
	}
	if maxRecipients < 0 {
		return nil, fmt.Errorf("SMTP max recipients must be greater than zero")
	}
	mailboxIndex, err := setupMailboxIndex(cfg)
	if err != nil {
		return nil, err
	}

	// Create mail server
	server, err := mailserver.NewMailServerWithOptions(cfg.SMTPPort, cfg.SMTPHost, cfg.MailDir, mailserver.ServerOptions{
		RequireOwnership:         cfg.Mode == "multiuser",
		RoutedIngress:            routed,
		AllowEphemeralPort:       true,
		DeferRelayRecovery:       true,
		OutgoingConfig:           outgoingConfig,
		AuthConfig:               authConfig,
		AuthRequireTLS:           cfg.SMTPAuthRequireTLS,
		TLSConfig:                tlsConfig,
		UseUUIDForID:             cfg.UseUUIDForEmailID,
		MaxMessageBytes:          int64(maxMessageMB) << 20,
		MaxDataConcurrency:       cfg.SMTPMaxConcurrency,
		RuntimeReadiness:         cfg.DisableWeb,
		RequireRelayJobReadiness: cfg.Mode != "multiuser",
		ReadTimeout:              readTimeout,
		WriteTimeout:             writeTimeout,
		MaxRecipients:            maxRecipients,
		SMTPSPort:                cfg.SMTPSPort,
		RetainAllHeaders:         cfg.MailDevRESTCompat,
		AttachmentStore:          attachmentStore,
		AttachmentHealth:         healthProvider,
		MailboxIndex:             mailboxIndex,
	})
	if err != nil {
		return nil, fmt.Errorf("failed to create mail server: %w", err)
	}
	if routed != nil {
		if err := server.AddCloser(routed.Control); err != nil {
			_ = server.Close()
			return nil, err
		}
		routedOwned = false
		if err := startPendingCleanup(server, cfg); err != nil {
			_ = server.Close()
			return nil, err
		}
	}
	if attachmentHealth != nil {
		if err := server.AddCloser(attachmentHealth); err != nil {
			_ = server.Close()
			return nil, fmt.Errorf("register attachment health monitor: %w", err)
		}
	}
	healthOwned = false
	if attachmentStore != nil {
		common.Log("S3 attachment storage enabled for bucket %s with prefix %s (startup check: %t)", cfg.S3Bucket, cfg.S3Prefix, cfg.S3StartupCheck)
	}

	if err := server.InitializeRelayService(); err != nil {
		_ = server.Close()
		return nil, fmt.Errorf("initialize durable relay: %w", err)
	}
	// Register event handlers
	registerEventHandlers(server)
	webhookService, err := setupWebhookService(cfg, webhookDispatcher, server.GetMailDir())
	if err != nil {
		_ = server.Close()
		return nil, err
	}
	if webhookService != nil {
		server.SetWebhookService(webhookService)
		if err := registerWebhookService(server, webhookService); err != nil {
			_ = webhookService.Close()
			_ = server.Close()
			return nil, err
		}
		if err := server.AddCloser(webhookService); err != nil {
			_ = webhookService.Close()
			_ = server.Close()
			return nil, err
		}
		mode := "in-memory"
		if cfg.WebhookRedisURL != "" {
			mode = "Redis durable"
		}
		common.Log("Webhook forwarding enabled with %d target(s), %s queue, concurrency %d", webhookDispatcher.TargetCount(), mode, cfg.WebhookMaxConcurrency)
	}

	return server, nil
}

// startServers starts all servers (API and SMTP)
func startServers(server *mailserver.MailServer, cfg *config.Config) error {
	if server == nil {
		return fmt.Errorf("mail server is nil")
	}
	if cfg == nil {
		return fmt.Errorf("config is nil")
	}

	cleanupListenInfo, err := prepareListenInfo(cfg.ListenInfoFile)
	if err != nil {
		return err
	}
	defer cleanupListenInfo()
	if err := server.AddCloser(closeFunc(cleanupListenInfo)); err != nil {
		return err
	}
	// Handle graceful shutdown
	setupGracefulShutdown(server)

	// Start SMTP server
	common.Log("Starting OwlMail SMTP Server on %s:%d", cfg.SMTPHost, cfg.SMTPPort)
	common.Verbose("SMTP server configuration - Host: %s, Port: %d, MailDir: %s", cfg.SMTPHost, cfg.SMTPPort, cfg.MailDir)
	if cfg.TLSEnabled {
		common.Log("TLS enabled for SMTP server")
		common.Verbose("TLS certificate: %s, Key: %s", cfg.TLSCertFile, cfg.TLSKeyFile)
		if cfg.SMTPSPort == 0 {
			common.Log("Implicit TLS (SMTPS) listener disabled; STARTTLS remains available on the SMTP port")
		}
	} else if cfg.SMTPSPortConfigured && cfg.SMTPSPort != 0 {
		// A configured SMTPS port with TLS off is a configuration that cannot
		// do what its author asked for. Saying so at startup is the same
		// contract as failing loudly on a bind: the process must not look like
		// it honored a setting it ignored. The test is provenance rather than
		// value, so that an explicit "-smtps-port 465" -- the case most likely
		// to be a mistake, because it reads as if it enabled something -- is
		// reported, while the default nobody chose stays quiet.
		common.Log("SMTPS port %d is ignored because SMTP TLS is not enabled; enable it with -tls", cfg.SMTPSPort)
	}
	smtpReady := make(chan struct{})
	smtpResult := make(chan error, 1)
	go func() {
		smtpResult <- server.ListenWithReady(func() { close(smtpReady) })
	}()
	select {
	case <-smtpReady:
	case err := <-smtpResult:
		return describeServerStartError(err)
	}

	// Start the API only after inbound SMTP has bound successfully. Relay
	// recovery is then triggered by startAPIServer after the API also binds.
	apiResult := make(chan error, 1)
	go func() {
		_, err := startAPIServer(server, cfg)
		apiResult <- err
	}()
	var apiWait <-chan error = apiResult
	for {
		select {
		case err := <-apiWait:
			if err != nil {
				_ = server.Close()
				if smtpErr := <-smtpResult; smtpErr != nil {
					common.Log("SMTP server stopped with an error: %v", smtpErr)
				}
				return err
			}
			// SMTP-only setup returns immediately; SMTP owns the remaining lifetime.
			apiWait = nil
		case err := <-smtpResult:
			_ = server.Close()
			// Join the API owner even if SMTP stops during API initialization.
			// No startup callbacks may outlive the combined server lifetime.
			if apiWait != nil {
				if apiErr := <-apiWait; apiErr != nil {
					common.Log("API server stopped with an error: %v", apiErr)
				}
			}
			if err != nil {
				return describeServerStartError(err)
			}
			return nil
		}
	}
}

// describeServerStartError turns a start failure into something an operator can
// act on. internal/mailserver reports which listener failed and why, and
// deliberately names no flag: the spellings that move or disable the
// implicit-TLS listener belong to this layer, which is where every other
// flag-named error in OwlMail is written.
func describeServerStartError(err error) error {
	if errors.Is(err, mailserver.ErrSMTPSBind) {
		return fmt.Errorf("failed to start server: %w; the address must be free, and a port below 1024 also requires elevated privileges, so move the listener with -smtps-port or start none with -smtps-port 0 and use STARTTLS on the SMTP port", err)
	}
	return fmt.Errorf("failed to start server: %w", err)
}

type reportedMCPStdioError struct{ err error }

func (err *reportedMCPStdioError) Error() string { return err.err.Error() }
func (err *reportedMCPStdioError) Unwrap() error { return err.err }

func runMCPStdio(ctx context.Context, args []string, stderr io.Writer) (resultErr error) {
	loggerReady := false
	defer func() {
		if resultErr == nil || !loggerReady || errors.Is(resultErr, flag.ErrHelp) || errors.Is(resultErr, context.Canceled) {
			return
		}
		common.Error("MCP stdio bridge failed: %v", resultErr)
		resultErr = &reportedMCPStdioError{err: resultErr}
	}()
	fs := flag.NewFlagSet("mcp-stdio", flag.ContinueOnError)
	fs.SetOutput(stderr)
	refs := config.DefineFlags(fs)
	if err := fs.Parse(args); err != nil {
		return err
	}
	// An inherited HTTP allowlist must never affect the directory observer.
	if *refs.MCPClientsFile != "" {
		return fmt.Errorf("mcp-clients-file is available only for HTTP, not mcp-stdio")
	}
	if *refs.MCPExtraTools != "" {
		return fmt.Errorf("mcp-extra-tools is available only for HTTP, not mcp-stdio")
	}
	cfg := config.ResolveConfig(fs, refs)
	cfg.MCPExtraTools = ""
	cfg.MCPClientsFile = ""
	if err := validateMCPStdioConfig(cfg); err != nil {
		return err
	}
	common.InitLoggerOutputWithFormat(parseLogLevel(cfg.LogLevel), cfg.LogFormat, stderr)
	loggerReady = true
	if strings.TrimSpace(cfg.MailDir) == "" {
		return fmt.Errorf("mcp-stdio requires -mail-directory or OWLMAIL_MAIL_DIR")
	}
	server, err := mailserver.NewMailServerWithOptions(0, "localhost", cfg.MailDir, mailserver.ServerOptions{ReadOnly: true})
	if err != nil {
		return err
	}
	defer func() { _ = server.Close() }()
	var lastRefreshErrorReport time.Time
	if err := server.RefreshReadOnlyMailbox(); err != nil {
		var partial *mailserver.ReadOnlyRefreshPartialError
		if !errors.As(err, &partial) {
			return fmt.Errorf("load read-only mailbox: %w", err)
		}
		common.Error("MCP stdio mailbox loaded with skipped entries: %v", err)
		lastRefreshErrorReport = time.Now()
	}
	sessionTimeout, err := time.ParseDuration(cfg.MCPSessionTimeout)
	if err != nil || sessionTimeout <= 0 {
		return fmt.Errorf("invalid MCP session timeout %q", cfg.MCPSessionTimeout)
	}
	shutdownTimeout, err := time.ParseDuration(cfg.MCPShutdownTimeout)
	if err != nil || shutdownTimeout <= 0 {
		return fmt.Errorf("invalid MCP shutdown timeout %q", cfg.MCPShutdownTimeout)
	}
	webBaseURL, err := mcpWebBaseURL(cfg)
	if err != nil {
		return err
	}
	service, err := mcpserver.New(server, mcpserver.Options{
		SessionTimeout: sessionTimeout, ShutdownTimeout: shutdownTimeout, WebBaseURL: webBaseURL,
	})
	if err != nil {
		return err
	}
	defer func() { _ = service.Close() }()
	watchContext, stopWatcher := context.WithCancel(ctx)
	var watcher sync.WaitGroup
	watcher.Add(1)
	go func() {
		defer watcher.Done()
		ticker := time.NewTicker(500 * time.Millisecond)
		defer ticker.Stop()
		for {
			select {
			case <-watchContext.Done():
				return
			case <-ticker.C:
				if err := server.RefreshReadOnlyMailbox(); err != nil {
					now := time.Now()
					if lastRefreshErrorReport.IsZero() || now.Sub(lastRefreshErrorReport) >= mcpRefreshErrorLogInterval {
						common.Error("MCP stdio mailbox refresh failed: %v", err)
						lastRefreshErrorReport = now
					}
				} else {
					lastRefreshErrorReport = time.Time{}
				}
			}
		}
	}()
	defer func() {
		stopWatcher()
		watcher.Wait()
	}()
	return service.RunStdio(ctx)
}

func validateMCPStdioConfig(cfg *config.Config) error {
	if cfg != nil && cfg.Mode != "" && cfg.Mode != "standalone" {
		return fmt.Errorf("mcp-stdio is unavailable outside standalone mode")
	}
	if cfg == nil {
		return fmt.Errorf("config cannot be nil")
	}
	if err := config.ValidateLogLevel(cfg.LogLevel); err != nil {
		return err
	}
	if err := config.ValidateLogFormat(cfg.LogFormat); err != nil {
		return err
	}
	if _, err := config.NormalizeBasePathname(cfg.BasePathname); err != nil {
		return err
	}
	externalURL, err := config.NormalizeWebExternalURL(cfg.WebExternalURL)
	if err != nil {
		return err
	}
	if externalURL == "" {
		if cfg.WebExternalScheme != "" && cfg.WebExternalScheme != "http" && cfg.WebExternalScheme != "https" {
			return fmt.Errorf("web external scheme must be http or https")
		}
		if err := config.ValidateListenerPort(cfg.WebPort, "Web port"); err != nil {
			return err
		}
	}
	if sessionTimeout, err := time.ParseDuration(cfg.MCPSessionTimeout); err != nil || sessionTimeout <= 0 {
		return fmt.Errorf("MCP session timeout must be a positive duration")
	}
	if shutdownTimeout, err := time.ParseDuration(cfg.MCPShutdownTimeout); err != nil || shutdownTimeout <= 0 {
		return fmt.Errorf("MCP shutdown timeout must be a positive duration")
	}
	return nil
}

func reportMCPStdioResult(err error, stderr io.Writer) int {
	if err == nil || errors.Is(err, flag.ErrHelp) || errors.Is(err, context.Canceled) {
		return 0
	}
	var reported *reportedMCPStdioError
	if !errors.As(err, &reported) {
		_, _ = fmt.Fprintf(stderr, "MCP stdio bridge failed: %v\n", err)
	}
	return 1
}

func runSubcommand(args []string, stdin io.Reader, stdout, stderr io.Writer) (int, bool) {
	if len(args) == 0 {
		return 0, false
	}
	name, flags := args[0], args[1:]
	switch name {
	case "healthcheck":
		if err := runHealthcheck(flags); err != nil {
			_, _ = fmt.Fprintln(stderr, err)
			return 1, true
		}
		return 0, true
	case "doctor":
		if err := runDoctor(flags, stdout, stderr); err != nil && !errors.Is(err, flag.ErrHelp) {
			return 1, true
		}
		return 0, true
	case "check-relay-rules":
		return runRelayRuleCheck(flags, stdout, stderr), true
	case "sendmail":
		return sendmail.Run(flags, stdin, stdout, stderr), true
	case "recipient-route":
		return runOfflineCommand(flags, stdout, stderr, "Recipient route operation failed", runRecipientRoute), true
	case "migrate-mailbox":
		return runOfflineCommand(flags, stdout, stderr, "Mailbox migration failed", runMailboxMigration), true
	case "migrate-attachments":
		return runOfflineCommand(flags, stdout, stderr, "Attachment migration failed", runAttachmentMigration), true
	case "mcp-stdio":
		ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
		err := runMCPStdio(ctx, flags, stderr)
		stop()
		return reportMCPStdioResult(err, stderr), true
	default:
		return 0, false
	}
}

func runOfflineCommand(args []string, stdout, stderr io.Writer, errorLabel string, command func(context.Context, []string, io.Writer, io.Writer) error) int {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	err := command(ctx, args, stdout, stderr)
	stop()
	if err == nil || errors.Is(err, flag.ErrHelp) {
		return 0
	}
	_, _ = fmt.Fprintf(stderr, "%s: %v\n", errorLabel, err)
	return 1
}

func main() {
	if code, handled := runSubcommand(os.Args[1:], os.Stdin, os.Stdout, os.Stderr); handled {
		if code != 0 {
			os.Exit(code)
		}
		return
	}
	// Parse configuration using the config package
	cfg, err := config.ParseFlags()
	if err != nil {
		_, _ = fmt.Fprintf(os.Stderr, "Failed to parse configuration: %v\n", err)
		os.Exit(1)
	}

	// Initialize application
	if err := initializeApplication(cfg); err != nil {
		if fatalErr := common.Fatal("Failed to initialize application: %v", err); fatalErr != nil {
			// In test environments, this will return an error instead of exiting
			return
		}
	}

	// Create mail server
	server, err := createMailServer(cfg)
	if err != nil {
		if fatalErr := common.Fatal("Failed to create mail server: %v", err); fatalErr != nil {
			// In test environments, this will return an error instead of exiting
			return
		}
	}

	// Start servers
	if err := startServers(server, cfg); err != nil {
		if fatalErr := common.Fatal("Failed to start servers: %v", err); fatalErr != nil {
			// In test environments, this will return an error instead of exiting
			return
		}
	}
}

// AutoRelayRule represents a single rule in the JSON file
type AutoRelayRule struct {
	Allow string `json:"allow,omitempty"`
	Deny  string `json:"deny,omitempty"`
}

// loadAutoRelayRules loads auto relay rules from a JSON file
// The JSON file format matches MailDev's format:
// [
//
//	{ "allow": "*" },
//	{ "deny": "*@test.com" },
//	{ "allow": "ok@test.com" }
//
// ]
func loadAutoRelayRules(filePath string) ([]string, []string, error) {
	data, err := os.ReadFile(filePath)
	if err != nil {
		return nil, nil, fmt.Errorf("failed to read rules file: %w", err)
	}

	rules, err := parseAutoRelayRules(data)
	if err != nil {
		return nil, nil, err
	}
	allow, deny := groupAutoRelayRules(rules)
	return allow, deny, nil
}

func parseAutoRelayRules(data []byte) ([]AutoRelayRule, error) {
	var rules []AutoRelayRule
	if err := json.Unmarshal(data, &rules); err != nil {
		return nil, fmt.Errorf("failed to parse rules JSON: %w", err)
	}
	return rules, nil
}

// OwlMail evaluates the deny group before the allow group, regardless of file order.
func groupAutoRelayRules(rules []AutoRelayRule) ([]string, []string) {
	var allowRules []string
	var denyRules []string
	for _, rule := range rules {
		if rule.Allow != "" {
			allowRules = append(allowRules, rule.Allow)
		}
		if rule.Deny != "" {
			denyRules = append(denyRules, rule.Deny)
		}
	}

	return allowRules, denyRules
}
