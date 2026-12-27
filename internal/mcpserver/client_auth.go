package mcpserver

import (
	"context"
	"crypto/sha256"
	"fmt"
	"net/http"
	"regexp"
	"strings"

	"github.com/modelcontextprotocol/go-sdk/mcp"
	"github.com/soulteary/owlmail/internal/config"
)

// Each client owns separate SDK handlers. In particular, a legacy session can
// only be looked up inside the handler selected by the current request's token.
// The mailbox, waiter hub, event subscription and shutdown budget remain shared.
type endpoint struct {
	legacy *mcp.StreamableHTTPHandler
	modern *mcp.StreamableHTTPHandler
}

type sessionKey struct {
	handler *mcp.StreamableHTTPHandler
	id      string
}

type clientEndpoints map[[sha256.Size]byte]endpoint

var bearerToken = regexp.MustCompile(`^[0-9a-f]{64}$`)

// UsesMCPClientAuth tells the Web router to register this self-authenticating
// MCP handler independently of the Web Basic Auth middleware.
func (service *Service) UsesMCPClientAuth() bool { return len(service.clients) > 0 }

func (service *Service) endpointFor(request *http.Request) (endpoint, bool) {
	if !service.UsesMCPClientAuth() {
		return service.defaultEndpoint, true
	}
	values := request.Header.Values("Authorization")
	if len(values) != 1 {
		return endpoint{}, false
	}
	scheme, token, ok := strings.Cut(values[0], " ")
	if !ok || !strings.EqualFold(scheme, "Bearer") || !bearerToken.MatchString(token) {
		return endpoint{}, false
	}
	ep, ok := service.clients[sha256.Sum256([]byte(token))]
	return ep, ok
}

// forClient intersects the operator's enabled extensions with the explicit
// client list. Neither the shared Web credentials nor clientInfo select tools.
func (extras ExtraTools) forClient(client config.MCPClient) ExtraTools {
	result := ExtraTools{tools: make(map[string]extraTool)}
	for _, name := range extras.names {
		if client.Tools[name] {
			result.names = append(result.names, name)
			result.tools[name] = extras.tools[name]
		}
	}
	return result
}

type clientLabelKey struct{}

func clientLabel(ctx context.Context) string {
	if label, ok := ctx.Value(clientLabelKey{}).(string); ok {
		return label
	}
	return "shared"
}

// Recheck direct calls even if discovery was skipped or a tool was cached.
func bindClient(server *mcp.Server, client config.MCPClient) {
	server.AddReceivingMiddleware(func(next mcp.MethodHandler) mcp.MethodHandler {
		return func(ctx context.Context, method string, req mcp.Request) (mcp.Result, error) {
			if call, ok := req.(*mcp.CallToolRequest); ok && (call.Params == nil || !client.Tools[call.Params.Name]) {
				return nil, fmt.Errorf("MCP tool is not enabled for this client")
			}
			return next(context.WithValue(ctx, clientLabelKey{}, client.ID), method, req)
		}
	})
}

type toolAccess map[string]bool

func (tools toolAccess) allows(name string) bool { return tools == nil || tools[name] }

// A nil policy is the existing seven-tool interface without a client file.
func addBaseTool[In, Out any](server *mcp.Server, access toolAccess, tool *mcp.Tool, handler mcp.ToolHandlerFor[In, Out]) {
	if access.allows(tool.Name) {
		mcp.AddTool(server, tool, handler)
	}
}
