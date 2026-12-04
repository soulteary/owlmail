package maildev

import (
	"testing"
	"time"
)

func TestFilterAndPageKeepsStableOrderAndBoundsOffsets(t *testing.T) {
	stamp := time.Unix(100, 0)
	emails := []Email{
		{ID: "later", Time: stamp.Add(time.Second), Subject: "match"},
		{ID: "first", Time: stamp, Subject: "match"},
		{ID: "second", Time: stamp, Subject: "match"},
		{ID: "filtered", Time: stamp, Subject: "ignore"},
	}
	limit := 2
	filters := map[string]string{"subject": "match"}
	page := FilterAndPage(emails, filters, -2, &limit, "asc")
	if len(page) != 2 || page[0].ID != "first" || page[1].ID != "second" || emails[0].ID != "later" {
		t.Fatalf("ascending page or source ordering changed: %+v", page)
	}
	next := FilterAndPage(emails, filters, 2, &limit, "asc")
	if len(next) != 1 || next[0].ID != "later" {
		t.Fatalf("final page = %+v", next)
	}
	if beyond := FilterAndPage(emails, filters, 3, &limit, "asc"); len(beyond) != 0 {
		t.Fatalf("past the final page returned %+v", beyond)
	}
}
