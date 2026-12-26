package mcpserver

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"strings"

	"github.com/modelcontextprotocol/go-sdk/mcp"
	"github.com/soulteary/owlmail/internal/emailcheck"
	"github.com/soulteary/owlmail/internal/mailserver"
)

const defaultAttachmentMaxBytes = 1 << 20

type getAttachmentInput struct {
	ID                string `json:"id" jsonschema:"OwlMail email ID"`
	GeneratedFileName string `json:"generated_file_name" jsonschema:"exact generated_file_name from list_attachments"`
	MaxBytes          *int64 `json:"max_bytes,omitempty" jsonschema:"decoded byte limit from 1 to 8388608, default 1048576"`
}

type getAttachmentOutput struct {
	ID                string `json:"id"`
	GeneratedFileName string `json:"generated_file_name"`
	ContentType       string `json:"content_type"`
	ContentBase64     string `json:"content_base64"`
	Size              int    `json:"size"`
	ReturnedBytes     int    `json:"returned_bytes"`
	SHA256            string `json:"sha256"`
}

func registerGetAttachment(server *mcp.Server, tool *mcp.Tool, mailbox *mailserver.MailServer) {
	mcp.AddTool(server, tool, func(ctx context.Context, _ *mcp.CallToolRequest, input getAttachmentInput) (*mcp.CallToolResult, getAttachmentOutput, error) {
		if strings.TrimSpace(input.ID) == "" || strings.TrimSpace(input.GeneratedFileName) == "" {
			return nil, getAttachmentOutput{}, fmt.Errorf("email ID and generated_file_name are required")
		}
		limit := int64(defaultAttachmentMaxBytes)
		if input.MaxBytes != nil {
			limit = *input.MaxBytes
		}
		if limit < 1 || limit > mailserver.MaximumAttachmentReadBytes {
			return nil, getAttachmentOutput{}, fmt.Errorf("max_bytes must be between 1 and %d", mailserver.MaximumAttachmentReadBytes)
		}
		attachment, err := mailbox.ReadEmailAttachment(ctx, input.ID, input.GeneratedFileName, limit)
		if err != nil {
			// Storage errors can contain local paths or remote service details.
			for _, cause := range []error{mailserver.ErrAttachmentTooLarge, context.Canceled, context.DeadlineExceeded} {
				if errors.Is(err, cause) {
					return nil, getAttachmentOutput{}, cause
				}
			}
			return nil, getAttachmentOutput{}, fmt.Errorf("attachment was not found or could not be read")
		}
		return nil, getAttachmentOutput{
			ID: input.ID, GeneratedFileName: input.GeneratedFileName,
			ContentType: attachment.ContentType, ContentBase64: base64.StdEncoding.EncodeToString(attachment.Content),
			Size: len(attachment.Content), ReturnedBytes: len(attachment.Content), SHA256: attachment.SHA256,
		}, nil
	})
}

type checkEmailInput struct {
	ID         string             `json:"id" jsonschema:"OwlMail email ID"`
	Assertions emailcheck.Request `json:"assertions" jsonschema:"REST email check request object, up to 64 KiB. An empty object inspects links."`
}

func registerCheckEmail(server *mcp.Server, tool *mcp.Tool, mailbox *mailserver.MailServer) {
	mcp.AddTool(server, tool, func(ctx context.Context, req *mcp.CallToolRequest, input checkEmailInput) (*mcp.CallToolResult, emailcheck.Report, error) {
		// Bound the assertion object as sent, before any JSON normalization.
		var raw struct {
			Assertions json.RawMessage `json:"assertions"`
		}
		if err := json.Unmarshal(req.Params.Arguments, &raw); err != nil || len(raw.Assertions) == 0 {
			return nil, emailcheck.Report{}, fmt.Errorf("assertions must be a JSON object")
		}
		if len(raw.Assertions) > emailcheck.MaxRequestBytes {
			return nil, emailcheck.Report{}, fmt.Errorf("inspection request cannot exceed 64 KiB")
		}
		if err := ctx.Err(); err != nil {
			return nil, emailcheck.Report{}, err
		}
		email, err := getEmail(mailbox, input.ID)
		if err != nil {
			return nil, emailcheck.Report{}, err
		}
		report, err := emailcheck.Inspect(email, input.Assertions)
		if err != nil {
			return nil, emailcheck.Report{}, err
		}
		return nil, report, ctx.Err()
	})
}
