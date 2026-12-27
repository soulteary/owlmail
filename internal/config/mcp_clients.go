package config

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json/v2"
	"errors"
	"fmt"
	"io"
	"os"
	"regexp"
	"slices"
	"strings"
)

const (
	maxMCPClients    = 64
	maxMCPPolicySize = 64 << 10
)

var mcpClientID = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$`)

var mcpToken = regexp.MustCompile(`^omcp_[0-9a-f]{64}$`)

// IsMCPClientToken recognizes the reserved credential format used by HTTP
// agents. Web passwords and client tokens must have disjoint formats.
func IsMCPClientToken(value string) bool { return mcpToken.MatchString(value) }

// MCPClient grants operations on the shared standalone mailbox. Its ID is an
// operator-assigned audit label, never taken from MCP clientInfo or headers.
type MCPClient struct {
	ID        string
	TokenHash [sha256.Size]byte
	Tools     map[string]bool
}

type mcpPolicyDocument struct {
	Clients []struct {
		ID        string   `json:"id"`
		TokenHash string   `json:"token_sha256"`
		Tools     []string `json:"tools"`
	} `json:"clients"`
}

// HTTPMCPPolicy applies the same checks in doctor and before the listener starts.
// An empty clients file must never fall back to the shared Web identity.
func (cfg *Config) HTTPMCPPolicy() ([]string, []MCPClient, error) {
	extras, err := cfg.HTTPMCPExtraTools()
	if err != nil || cfg.MCPClientsFile == "" {
		return extras, nil, err
	}
	if IsMCPClientToken(strings.TrimSpace(cfg.WebPassword)) {
		return nil, nil, errors.New("mcp-clients-file: the MCP token format is reserved and cannot be used for the Web password")
	}
	clients, err := cfg.readMCPClients(extras)
	if err != nil {
		return nil, nil, fmt.Errorf("mcp-clients-file: %w", err)
	}
	return extras, clients, nil
}

func (cfg *Config) readMCPClients(extras []string) ([]MCPClient, error) {
	info, err := os.Stat(cfg.MCPClientsFile)
	if err != nil || !info.Mode().IsRegular() || info.Size() > maxMCPPolicySize {
		return nil, errors.New("expected a readable regular file of at most 64 KiB")
	}
	file, err := os.Open(cfg.MCPClientsFile)
	if err != nil {
		return nil, errors.New("cannot open policy file")
	}
	defer func() { _ = file.Close() }()
	data, err := io.ReadAll(io.LimitReader(file, maxMCPPolicySize+1))
	if err != nil || len(data) > maxMCPPolicySize {
		return nil, errors.New("cannot read policy within 64 KiB limit")
	}
	var doc mcpPolicyDocument
	// json/v2 also rejects duplicate members and matches case exactly. Never
	// forward parser errors: an invalid field could be a plaintext credential.
	if json.Unmarshal(data, &doc, json.RejectUnknownMembers(true)) != nil {
		return nil, errors.New("expected strict JSON with clients containing id, token_sha256 and tools")
	}
	if len(doc.Clients) == 0 || len(doc.Clients) > maxMCPClients {
		return nil, errors.New("expected 1 to 64 clients")
	}
	ids := make(map[string]bool)
	hashes := make(map[[sha256.Size]byte]bool)
	out := make([]MCPClient, 0, len(doc.Clients))
	for i, item := range doc.Clients {
		var client MCPClient
		if !mcpClientID.MatchString(item.ID) || ids[item.ID] {
			return nil, fmt.Errorf("client %d has an invalid or duplicate id", i+1)
		}
		client.ID = item.ID
		ids[item.ID] = true
		if len(item.TokenHash) != hex.EncodedLen(sha256.Size) || strings.ToLower(item.TokenHash) != item.TokenHash {
			return nil, fmt.Errorf("client %d requires a lowercase SHA-256 digest", i+1)
		}
		if _, err := hex.Decode(client.TokenHash[:], []byte(item.TokenHash)); err != nil || hashes[client.TokenHash] {
			return nil, fmt.Errorf("client %d requires a valid, distinct token digest", i+1)
		}
		hashes[client.TokenHash] = true
		if len(item.Tools) == 0 {
			return nil, fmt.Errorf("client %d requires a nonempty tool list", i+1)
		}
		client.Tools = make(map[string]bool, len(item.Tools))
		for _, name := range item.Tools {
			switch name {
			case "list_emails", "search_emails", "get_email", "get_email_source", "list_attachments", "get_latest_email", "wait_for_email":
			default:
				if !slices.Contains(extras, name) {
					return nil, fmt.Errorf("client %d requested an unknown tool or an extension missing from mcp-extra-tools", i+1)
				}
			}
			if client.Tools[name] {
				return nil, fmt.Errorf("client %d has a duplicate tool", i+1)
			}
			client.Tools[name] = true
		}
		out = append(out, client)
	}
	return out, nil
}
