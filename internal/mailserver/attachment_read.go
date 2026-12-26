package mailserver

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"strings"
	"sync"
)

// MaximumAttachmentReadBytes bounds in-memory reads. Streaming REST downloads
// use OpenEmailAttachment and do not inherit this limit.
const MaximumAttachmentReadBytes = 8 << 20

// ErrAttachmentTooLarge distinguishes a size refusal from a storage error.
var ErrAttachmentTooLarge = errors.New("attachment exceeds max_bytes")

// AttachmentContent holds one complete decoded attachment.
type AttachmentContent struct {
	Content     []byte
	ContentType string
	SHA256      string
}

// ReadEmailAttachment holds a source lease until the local or remote stream
// closes. The size advertised by storage is only a preflight check.
func (ms *MailServer) ReadEmailAttachment(ctx context.Context, id, filename string, limit int64) (*AttachmentContent, error) {
	if limit < 1 || limit > MaximumAttachmentReadBytes {
		return nil, fmt.Errorf("max_bytes must be between 1 and %d", MaximumAttachmentReadBytes)
	}
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	if err := validateAttachmentFilename(filename); err != nil {
		return nil, err
	}
	email, release, err := ms.AcquireEmailSource(id)
	if err != nil {
		return nil, err
	}
	defer release()
	item, err := attachmentByName(email, filename)
	if err != nil {
		return nil, err
	}
	if item.Size > limit {
		return nil, ErrAttachmentTooLarge
	}
	opened, err := ms.openEmailAttachment(ctx, id, item)
	if err != nil {
		return nil, err
	}
	// Cancellation can arrive while Read is blocked. Close exactly once and
	// wait for that close before releasing the lease, including on errors.
	closeBody := sync.OnceValue(opened.Body.Close)
	stop := context.AfterFunc(ctx, func() { _ = closeBody() })
	defer stop()
	if opened.Size > limit {
		_ = closeBody()
		return nil, ErrAttachmentTooLarge
	}
	data, readErr := io.ReadAll(io.LimitReader(contextReader{ctx: ctx, reader: opened.Body}, limit+1))
	closeErr := closeBody()
	if err := errors.Join(ctx.Err(), readErr, closeErr); err != nil {
		return nil, err
	}
	size := int64(len(data))
	if size > limit {
		return nil, ErrAttachmentTooLarge
	}
	if (opened.Size >= 0 && size != opened.Size) || (item.Size > 0 && size != item.Size) {
		return nil, fmt.Errorf("attachment size does not match metadata")
	}
	hash := sha256.Sum256(data)
	digest := hex.EncodeToString(hash[:])
	if item.ContentSHA256 != "" && !strings.EqualFold(item.ContentSHA256, digest) {
		return nil, fmt.Errorf("attachment digest does not match metadata")
	}
	return &AttachmentContent{Content: data, ContentType: opened.ContentType, SHA256: digest}, nil
}
