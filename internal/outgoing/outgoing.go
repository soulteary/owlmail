package outgoing

import (
	"context"
	"crypto/tls"
	"errors"
	"fmt"
	"io"
	"net/smtp"
	"os"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/soulteary/owlmail/internal/common"
	"github.com/soulteary/owlmail/internal/types"
)

var (
	// ErrNotConfigured is returned when relay is disabled because no host is set.
	ErrNotConfigured = errors.New("outgoing mail not configured")
	// ErrQueueFull is returned when a relay task cannot be queued before the timeout.
	ErrQueueFull = errors.New("relay queue is full")
	// ErrClosed is returned when work is submitted after the relay has begun closing.
	ErrClosed = errors.New("outgoing mail is closed")
	// ErrConfigChanged is returned when confirmed recipients no longer match
	// the configuration snapshot used to enqueue delivery.
	ErrConfigChanged = errors.New("outgoing relay configuration changed")
)

const defaultEnqueueTimeout = 5 * time.Second

// OutgoingConfig represents the configuration for outgoing mail
type OutgoingConfig struct {
	Host                string
	Port                int
	User                string
	Password            string
	Secure              bool    // Deprecated compatibility alias: true means implicit TLS/SMTPS.
	TLSMode             TLSMode // plain, starttls, or smtps
	InsecureSkipVerify  bool
	ConnectTimeout      string
	TLSHandshakeTimeout string
	AuthTimeout         string
	EnvelopeTimeout     string
	DataTimeout         string
	QuitTimeout         string
	tlsConfig           *tls.Config
	AutoRelay           bool
	AutoRelayAddr       string
	AllowRules          []string // Allow list patterns
	DenyRules           []string // Deny list patterns
}

// OutgoingMail handles outgoing email relay
type OutgoingMail struct {
	config         *OutgoingConfig
	queue          chan *RelayTask
	workerCount    int
	liveWorkers    atomic.Int32
	enqueueTimeout time.Duration
	wg             sync.WaitGroup
	enqueueWG      sync.WaitGroup
	mu             sync.RWMutex
	enabled        bool
	workerStarted  bool
	closed         bool
	closing        chan struct{}
	stop           chan struct{}
	closeOnce      sync.Once
}

// RelayTask represents a task to relay an email
type RelayTask struct {
	Email     *types.Email
	EmailPath string
	RelayTo   string // Optional relay address
	// ConfirmedRecipients binds a UI confirmation to the exact effective
	// recipient list. A nil slice preserves the ordinary rule-based behavior.
	ConfirmedRecipients []string
	IsAutoRelay         bool
	Callback            func(error)
	Context             context.Context
	config              *OutgoingConfig
}

const relayCopyBufferSize = 32 * 1024

// NewOutgoingMail creates a new outgoing mail handler
func NewOutgoingMail(config *OutgoingConfig) *OutgoingMail {
	config = cloneConfig(config).withDefaults()

	om := &OutgoingMail{
		config:         config,
		queue:          make(chan *RelayTask, 100),
		workerCount:    1,
		enqueueTimeout: defaultEnqueueTimeout,
		enabled:        config.Host != "",
		closing:        make(chan struct{}),
		stop:           make(chan struct{}),
	}

	if om.enabled {
		om.startWorkersLocked()
	}

	return om
}

// worker processes relay tasks from the queue
func (om *OutgoingMail) worker() {
	defer om.wg.Done()
	defer om.liveWorkers.Add(-1)

	for {
		select {
		case task := <-om.queue:
			om.processTask(task)
		case <-om.stop:
			// Close waits for active enqueue operations before signaling stop,
			// so the queue is stable and can be drained without closing it.
			for {
				select {
				case task := <-om.queue:
					om.processTask(task)
				default:
					return
				}
			}
		}
	}
}

func (om *OutgoingMail) processTask(task *RelayTask) {
	err := om.relayEmail(task)
	if task.Callback != nil {
		task.Callback(err)
	}
}

func (om *OutgoingMail) startWorkersLocked() {
	if om.workerStarted || om.closed {
		return
	}
	om.workerStarted = true
	for i := 0; i < om.workerCount; i++ {
		om.wg.Add(1)
		om.liveWorkers.Add(1)
		go om.worker()
	}
}

// relayEmail relays an email to the configured SMTP server
func (om *OutgoingMail) relayEmail(task *RelayTask) error {
	ctx := task.Context
	if ctx == nil {
		ctx = context.Background()
	}
	if err := ctx.Err(); err != nil {
		return err
	}
	config := task.config
	if config == nil {
		config = om.configSnapshot()
	}
	if config.Host == "" {
		return ErrNotConfigured
	}
	if err := config.Validate(); err != nil {
		return fmt.Errorf("invalid outgoing mail configuration: %w", err)
	}

	// Determine recipients
	recipients := getRecipients(task, config)
	if len(recipients) == 0 {
		return fmt.Errorf("email had no recipients")
	}

	// Read email file
	emailFile, err := os.Open(task.EmailPath)
	if err != nil {
		return fmt.Errorf("failed to open email file: %w", err)
	}

	// Get sender address
	sender := ""
	if task.Email.Envelope != nil {
		sender = task.Email.Envelope.From
	}
	// A captured empty reverse-path is meaningful SMTP state. Only legacy EML
	// reconstruction may infer a sender from the visible From header.
	if task.Email.Envelope == nil || !task.Email.Envelope.SMTPTransaction {
		if sender == "" && len(task.Email.From) > 0 {
			sender = task.Email.From[0].Address
		}
		if sender == "" {
			sender = "noreply@localhost"
		}
	}

	// Prepare SMTP auth
	var auth smtp.Auth
	if config.User != "" && config.Password != "" {
		auth = smtp.PlainAuth("", config.User, config.Password, config.Host)
	}

	addr := fmt.Sprintf("%s:%d", config.Host, config.Port)
	err = sendMailStreamWithConfig(ctx, addr, auth, sender, recipients, emailFile, config)

	if err != nil {
		return fmt.Errorf("failed to send email: %w", err)
	}

	common.Log("Mail relayed successfully: %s (to: %v)", task.Email.Subject, recipients)
	return nil
}

// getRecipients determines the recipients for relay
func (om *OutgoingMail) getRecipients(task *RelayTask) []string {
	config := task.config
	if config == nil {
		config = om.configSnapshot()
	}
	return getRecipients(task, config)
}

func getRecipients(task *RelayTask, config *OutgoingConfig) []string {
	var recipients []string
	if config == nil {
		return recipients
	}
	if task.ConfirmedRecipients != nil {
		return append(recipients, task.ConfirmedRecipients...)
	}

	// If manual relay with specific address
	if task.RelayTo != "" {
		return []string{task.RelayTo}
	}

	// If auto relay mode with specific address
	if task.IsAutoRelay && config.AutoRelayAddr != "" {
		return []string{config.AutoRelayAddr}
	}

	// Get recipients from envelope
	if task.Email.Envelope != nil {
		recipients = append(recipients, task.Email.Envelope.To...)
	}

	// Apply allow/deny rules
	if len(config.AllowRules) > 0 || len(config.DenyRules) > 0 {
		recipients = filterRecipients(recipients, config)
	}

	return recipients
}

// AutoRelayRecipients resolves the effective targets without starting an SMTP
// worker. The caller supplies the envelope recipients for one message.
func (config *OutgoingConfig) AutoRelayRecipients(recipients []string) []string {
	email := &types.Email{Envelope: &types.Envelope{To: recipients}}
	return getRecipients(&RelayTask{Email: email, IsAutoRelay: true}, config)
}

// filterRecipients evaluates deny patterns before allow patterns.
func (om *OutgoingMail) filterRecipients(recipients []string) []string {
	return filterRecipients(recipients, om.configSnapshot())
}

func filterRecipients(recipients []string, config *OutgoingConfig) []string {
	filtered := make([]string, 0)
	if config == nil {
		return filtered
	}

	for _, recipient := range recipients {
		// Process all rules in order to find the last matching rule
		// Start with default: allow if no allow rules, deny if allow rules exist
		result := len(config.AllowRules) == 0

		// Process deny rules
		for _, rule := range config.DenyRules {
			if matchesRule(recipient, rule) {
				result = false // Deny if matched
			}
		}

		// Process allow rules (can override deny)
		for _, rule := range config.AllowRules {
			if matchesRule(recipient, rule) {
				result = true // Allow if matched
			}
		}

		if result {
			filtered = append(filtered, recipient)
		}
	}

	return filtered
}

// matchesRule checks if an address matches a rule pattern
func (om *OutgoingMail) matchesRule(address, rule string) bool {
	return matchesRule(address, rule)
}

func matchesRule(address, rule string) bool {
	// Simple pattern matching: supports * wildcard
	pattern := strings.ToLower(rule)
	addr := strings.ToLower(address)

	// Exact match
	if pattern == addr {
		return true
	}

	// Wildcard matching
	if strings.Contains(pattern, "*") {
		parts := strings.Split(pattern, "*")
		if len(parts) == 2 {
			prefix := parts[0]
			suffix := parts[1]
			return strings.HasPrefix(addr, prefix) && strings.HasSuffix(addr, suffix)
		} else if len(parts) == 1 {
			if strings.HasPrefix(pattern, "*") {
				return strings.HasSuffix(addr, parts[0])
			} else if strings.HasSuffix(pattern, "*") {
				return strings.HasPrefix(addr, parts[0])
			}
		}
	}

	return false
}

// RelayMail queues an email for relay
func (om *OutgoingMail) RelayMail(email *types.Email, emailPath string, relayTo string, isAutoRelay bool, callback func(error)) error {
	return om.enqueueRelay(context.Background(), false, email, emailPath, relayTo, nil, isAutoRelay, callback)
}

// RelayMailConfirmed queues delivery only if the current effective recipients
// still match the addresses the operator confirmed.
func (om *OutgoingMail) RelayMailConfirmed(email *types.Email, emailPath string, recipients []string, callback func(error)) error {
	return om.enqueueRelay(context.Background(), false, email, emailPath, "", recipients, false, callback)
}

// EffectiveRecipients returns the rule-filtered recipient snapshot currently
// used for a manual relay to original envelope recipients.
func (om *OutgoingMail) EffectiveRecipients(email *types.Email) ([]string, error) {
	om.mu.RLock()
	if om.closed {
		om.mu.RUnlock()
		return nil, ErrClosed
	}
	if !om.enabled {
		om.mu.RUnlock()
		return nil, ErrNotConfigured
	}
	config := cloneConfig(om.config)
	om.mu.RUnlock()
	return getRecipients(&RelayTask{Email: email}, config), nil
}

// RelayMailContext queues an email relay that is canceled if the caller's
// context expires while the task is queued or in progress.
func (om *OutgoingMail) RelayMailContext(ctx context.Context, email *types.Email, emailPath string, relayTo string, isAutoRelay bool, callback func(error)) error {
	if ctx == nil {
		ctx = context.Background()
	}
	return om.enqueueRelay(ctx, true, email, emailPath, relayTo, nil, isAutoRelay, callback)
}

func (om *OutgoingMail) enqueueRelay(ctx context.Context, contextAware bool, email *types.Email, emailPath, relayTo string, confirmedRecipients []string, isAutoRelay bool, callback func(error)) error {
	om.mu.Lock()
	if om.closed {
		om.mu.Unlock()
		return relayRejected(callback, ErrClosed)
	}
	if !om.enabled {
		om.mu.Unlock()
		return relayRejected(callback, ErrNotConfigured)
	}
	config := cloneConfig(om.config)
	if confirmedRecipients != nil {
		effective := getRecipients(&RelayTask{Email: email}, config)
		if !sameRecipients(effective, confirmedRecipients) {
			om.mu.Unlock()
			return relayRejected(callback, ErrConfigChanged)
		}
	}
	om.enqueueWG.Add(1)
	om.mu.Unlock()
	finishEnqueue := func(err error) error {
		// Release the lifecycle slot before invoking callbacks. A callback is
		// allowed to close the relay, and Close waits for these slots to drain.
		om.enqueueWG.Done()
		if err != nil {
			return relayRejected(callback, err)
		}
		return nil
	}

	task := &RelayTask{
		Email:               email,
		EmailPath:           emailPath,
		RelayTo:             relayTo,
		ConfirmedRecipients: append([]string(nil), confirmedRecipients...),
		IsAutoRelay:         isAutoRelay,
		Callback:            callback,
		config:              config,
	}
	if contextAware {
		task.Context = ctx
		if err := ctx.Err(); err != nil {
			return finishEnqueue(err)
		}
	}

	timer := time.NewTimer(om.enqueueTimeout)
	defer timer.Stop()
	var canceled <-chan struct{}
	if contextAware {
		canceled = ctx.Done()
	}
	select {
	case om.queue <- task:
		return finishEnqueue(nil)
	case <-timer.C:
		return finishEnqueue(ErrQueueFull)
	case <-om.closing:
		return finishEnqueue(ErrClosed)
	case <-canceled:
		return finishEnqueue(ctx.Err())
	}
}

func sameRecipients(left, right []string) bool {
	if len(left) != len(right) {
		return false
	}
	for index := range left {
		if left[index] != right[index] {
			return false
		}
	}
	return true
}

func relayRejected(callback func(error), err error) error {
	if callback != nil {
		callback(err)
	}
	return err
}

// IsAutoRelayEnabled checks if auto relay is enabled
func (om *OutgoingMail) IsAutoRelayEnabled() bool {
	om.mu.RLock()
	defer om.mu.RUnlock()
	return om.enabled && om.config.AutoRelay
}

// UpdateConfig atomically replaces the outgoing mail configuration. An empty
// host disables new submissions; already queued tasks retain the snapshot they
// were accepted with. Re-enabling starts the worker once, and an empty password
// explicitly disables authentication for subsequently accepted tasks.
func (om *OutgoingMail) UpdateConfig(config interface{}) error {
	cfg, ok := config.(*OutgoingConfig)
	if !ok {
		return fmt.Errorf("invalid outgoing mail configuration type %T", config)
	}
	next := cloneConfig(cfg).withDefaults()
	if next.Host != "" {
		if next.Port <= 0 || next.Port > 65535 {
			return fmt.Errorf("outgoing mail port must be between 1 and 65535")
		}
		if err := next.Validate(); err != nil {
			return err
		}
	}

	om.mu.Lock()
	defer om.mu.Unlock()
	if om.closed {
		return ErrClosed
	}
	om.config = next
	om.enabled = next.Host != ""
	if om.enabled {
		om.startWorkersLocked()
	}
	return nil
}

// GetConfig returns the current configuration
func (om *OutgoingMail) GetConfig() interface{} {
	return om.configSnapshot()
}

func (om *OutgoingMail) configSnapshot() *OutgoingConfig {
	om.mu.RLock()
	defer om.mu.RUnlock()
	return cloneConfig(om.config)
}

func cloneConfig(config *OutgoingConfig) *OutgoingConfig {
	if config == nil {
		return &OutgoingConfig{}
	}
	clone := *config
	clone.AllowRules = append([]string(nil), config.AllowRules...)
	clone.DenyRules = append([]string(nil), config.DenyRules...)
	if config.tlsConfig != nil {
		clone.tlsConfig = config.tlsConfig.Clone()
	}
	return &clone
}

// Close rejects new work, lets accepted enqueue operations finish, drains the
// stable queue, and stops the worker. It is safe to call more than once.
func (om *OutgoingMail) Close() {
	om.closeOnce.Do(func() {
		om.mu.Lock()
		om.closed = true
		om.enabled = false
		close(om.closing)
		om.mu.Unlock()

		// No new enqueue operation can increment enqueueWG after closed is set.
		// Waiting here guarantees that workers see a stable queue before draining.
		om.enqueueWG.Wait()
		close(om.stop)
		om.wg.Wait()
	})
}
func copyRelayMessage(ctx context.Context, destination io.Writer, source io.Reader) (int64, error) {
	return io.CopyBuffer(destination, &relayContextReader{ctx: ctx, source: source}, make([]byte, relayCopyBufferSize))
}

type relayContextReader struct {
	ctx    context.Context
	source io.Reader
}

type relayReadCloser struct {
	io.ReadCloser
	closeOnce sync.Once
	closeErr  error
}

func (reader *relayReadCloser) Close() error {
	reader.closeOnce.Do(func() {
		reader.closeErr = reader.ReadCloser.Close()
	})
	return reader.closeErr
}

func (reader *relayContextReader) Read(buffer []byte) (int, error) {
	if err := reader.ctx.Err(); err != nil {
		return 0, err
	}
	read, err := reader.source.Read(buffer)
	if contextErr := reader.ctx.Err(); contextErr != nil {
		return 0, contextErr
	}
	return read, err
}

func relayContextError(ctx context.Context, err error) error {
	if contextErr := ctx.Err(); contextErr != nil {
		return contextErr
	}
	return err
}

// RuntimeReadiness describes queue capacity and worker lifecycle, without doing network I/O.
type RuntimeReadiness struct {
	Enabled  bool  `json:"enabled"`
	Closed   bool  `json:"closed"`
	Workers  int32 `json:"workers"`
	Queued   int   `json:"queued"`
	Capacity int   `json:"capacity"`
}

func (status RuntimeReadiness) Ready() bool {
	return !status.Closed && (!status.Enabled || (status.Workers > 0 && status.Queued < status.Capacity))
}

func (om *OutgoingMail) RuntimeReadiness() RuntimeReadiness {
	om.mu.RLock()
	defer om.mu.RUnlock()
	return RuntimeReadiness{Enabled: om.enabled, Closed: om.closed, Workers: om.liveWorkers.Load(), Queued: len(om.queue), Capacity: cap(om.queue)}
}
