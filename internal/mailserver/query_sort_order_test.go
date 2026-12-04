package mailserver

import (
	"slices"
	"testing"
)

func TestMailboxQueryOrdersSamePopulationAcrossSortDirections(t *testing.T) {
	server, _ := newMailboxQueryTestServer(t)
	t.Cleanup(func() { _ = server.Close() })
	for _, tc := range []struct {
		field, direction string
		want             []string
	}{
		{"time", "desc", []string{"id-3", "id-2", "id-1"}},
		{"subject", "asc", []string{"id-1", "id-2", "id-3"}},
		{"from", "desc", []string{"id-3", "id-2", "id-1"}},
		{"size", "desc", []string{"id-1", "id-3", "id-2"}},
		{"store", "asc", []string{"id-1", "id-2", "id-3"}},
	} {
		got, total := server.QueryEmails(EmailQuery{SortBy: tc.field, SortOrder: tc.direction, Offset: -1, Limit: 3})
		if total != len(tc.want) || !slices.Equal(emailIDs(got), tc.want) {
			t.Fatalf("%s %s returned total=%d IDs=%v; want %v", tc.field, tc.direction, total, emailIDs(got), tc.want)
		}
	}
}
