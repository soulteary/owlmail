package mcpserver

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/json"
	"errors"
	"fmt"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
	"github.com/soulteary/owlmail/internal/common"
	"github.com/soulteary/owlmail/internal/mailserver"
	"github.com/soulteary/owlmail/internal/relay"
)

type markEmailReadOutput struct {
	ID   string `json:"id"`
	Read bool   `json:"read"`
}

type deleteEmailInput struct {
	ID     string `json:"id" jsonschema:"one exact OwlMail email ID"`
	DryRun *bool  `json:"dry_run,omitempty" jsonschema:"preview without changes by default. Only explicit false deletes the confirmed ID."`
}

type deleteEmailOutput struct {
	ID        string `json:"id"`
	DryRun    bool   `json:"dry_run"`
	CanDelete bool   `json:"can_delete"`
	Deleted   bool   `json:"deleted"`
	Reason    string `json:"reason,omitempty"`
}

// Require the exact scalar arguments on the wire, even if a decoder or schema
// normalization would silently collapse duplicate keys or coerce null.
func validMutationArguments(raw json.RawMessage, id string, dryRun *bool) bool {
	if len(id) > 255 || !mailserver.ValidEmailID(id) || !json.Valid(raw) {
		return false
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	if start, err := dec.Token(); err != nil || start != json.Delim('{') {
		return false
	}
	var seenID, seenDryRun bool
	for dec.More() {
		key, err := dec.Token()
		if err != nil {
			return false
		}
		value, err := dec.Token()
		if err != nil {
			return false
		}
		switch key {
		case "id":
			if seenID || value != id {
				return false
			}
			seenID = true
		case "dry_run":
			if seenDryRun || dryRun == nil || value != *dryRun {
				return false
			}
			seenDryRun = true
		default:
			return false
		}
	}
	end, err := dec.Token()
	return err == nil && end == json.Delim('}') && seenID && seenDryRun == (dryRun != nil)
}

func registerMarkEmailRead(server *mcp.Server, tool *mcp.Tool, mailbox *mailserver.MailServer) {
	mcp.AddTool(server, tool, func(ctx context.Context, req *mcp.CallToolRequest, input emailIDInput) (*mcp.CallToolResult, markEmailReadOutput, error) {
		if !validMutationArguments(req.Params.Arguments, input.ID, nil) {
			return nil, markEmailReadOutput{}, fmt.Errorf("one exact email ID is required")
		}
		if err := ctx.Err(); err != nil {
			return nil, markEmailReadOutput{}, err
		}
		if err := mailbox.ReadEmail(input.ID); err != nil {
			if errors.Is(err, mailserver.ErrEmailNotFound) {
				return nil, markEmailReadOutput{}, mailserver.ErrEmailNotFound
			}
			return nil, markEmailReadOutput{}, fmt.Errorf("storage failure while marking email read")
		}
		if label, ok := ctx.Value(clientLabelKey{}).(string); ok {
			common.Log("MCP request_id=%s tool=mark_email_read id=%s client=%s", rand.Text(), input.ID, label)
		}
		return nil, markEmailReadOutput{ID: input.ID, Read: true}, nil
	})
}

func registerDeleteEmail(server *mcp.Server, tool *mcp.Tool, mailbox *mailserver.MailServer) {
	mcp.AddTool(server, tool, func(ctx context.Context, req *mcp.CallToolRequest, input deleteEmailInput) (*mcp.CallToolResult, deleteEmailOutput, error) {
		start := time.Now()
		dryRun := input.DryRun == nil || *input.DryRun
		id, outcome := "-", "invalid_arguments"
		defer func() {
			// Use a server-generated ID. Client JSON-RPC IDs, arguments and raw
			// storage errors can contain credentials or message content.
			common.Log("MCP request_id=%s tool=delete_email id=%s dry_run=%t result=%s duration_ms=%d client=%s",
				rand.Text(), id, dryRun, outcome, time.Since(start).Milliseconds(), clientLabel(ctx))
		}()
		if !validMutationArguments(req.Params.Arguments, input.ID, input.DryRun) {
			return nil, deleteEmailOutput{}, fmt.Errorf("expected one exact email ID and an optional boolean dry_run")
		}
		id = input.ID
		if err := ctx.Err(); err != nil {
			outcome = "canceled"
			return nil, deleteEmailOutput{}, err
		}
		err := mailbox.DeleteEmailProtected(mailbox.RelayService(), id, dryRun)
		result := deleteEmailOutput{ID: id, DryRun: dryRun, CanDelete: err == nil}
		if err != nil {
			var message string
			outcome, message = deletionFailure(err)
			if !dryRun {
				return nil, deleteEmailOutput{}, fmt.Errorf("%s: %s", outcome, message)
			}
			result.Reason = outcome
		} else if dryRun {
			outcome = "can_delete"
		} else {
			outcome = "deleted"
			result.Deleted = true
		}
		return nil, result, nil
	})
}

func deletionFailure(err error) (string, string) {
	switch {
	case errors.Is(err, mailserver.ErrEmailNotFound):
		return "not_found", "email not found"
	case errors.Is(err, mailserver.ErrEmailSourceInUse), errors.Is(err, relay.ErrSourceInUse):
		return "source_in_use", "email source is in use or protected"
	default:
		return "storage_error", "storage failure while deleting email"
	}
}
