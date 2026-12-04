package attachmentstore

import (
	"context"
	"errors"
	"io"
	"reflect"
	"strings"
	"testing"

	"github.com/aws/aws-sdk-go-v2/aws"
	"github.com/aws/aws-sdk-go-v2/service/s3"
	s3types "github.com/aws/aws-sdk-go-v2/service/s3/types"
)

type paginatedAttachmentClient struct {
	*fakeS3Client
	listed  []string
	deleted []string
	nextErr error
	output  *s3.GetObjectOutput
}

func (c *paginatedAttachmentClient) GetObject(context.Context, *s3.GetObjectInput, ...func(*s3.Options)) (*s3.GetObjectOutput, error) {
	return c.output, nil
}

func (c *paginatedAttachmentClient) ListObjectsV2(_ context.Context, in *s3.ListObjectsV2Input, _ ...func(*s3.Options)) (*s3.ListObjectsV2Output, error) {
	cursor := aws.ToString(in.ContinuationToken)
	c.listed = append(c.listed, cursor)
	prefix := aws.ToString(in.Prefix)
	if cursor != "" {
		if c.nextErr != nil {
			return nil, c.nextErr
		}
		return &s3.ListObjectsV2Output{Contents: []s3types.Object{
			{Key: aws.String(prefix + "page-two.txt")},
		}}, nil
	}
	return &s3.ListObjectsV2Output{
		Contents: []s3types.Object{
			{Key: aws.String(prefix + "page-one.txt")}, {}, {Key: aws.String("different-email/retain.txt")},
		},
		IsTruncated: aws.Bool(true), NextContinuationToken: aws.String("next"),
	}, nil
}

func (c *paginatedAttachmentClient) DeleteObject(_ context.Context, in *s3.DeleteObjectInput, _ ...func(*s3.Options)) (*s3.DeleteObjectOutput, error) {
	c.deleted = append(c.deleted, aws.ToString(in.Key))
	return &s3.DeleteObjectOutput{}, nil
}

func TestS3AttachmentDeletionWaitsForCompleteInventoryAndScopesKeys(t *testing.T) {
	client := &paginatedAttachmentClient{fakeS3Client: newFakeS3Client()}
	store := newS3Store(client, "bucket", "")
	unavailable := errors.New("next page unavailable")
	client.nextErr = unavailable
	if err := store.DeleteEmail(t.Context(), "fixture"); !errors.Is(err, unavailable) || len(client.deleted) != 0 {
		t.Fatalf("failed listing returned %v and deleted %v", err, client.deleted)
	}
	client.nextErr, client.listed = nil, nil
	if err := store.DeleteEmail(t.Context(), "fixture"); err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(client.listed, []string{"", "next"}) ||
		!reflect.DeepEqual(client.deleted, []string{"fixture/page-one.txt", "fixture/page-two.txt"}) {
		t.Fatalf("listed cursors = %v, deleted keys = %v", client.listed, client.deleted)
	}
}

func TestS3AttachmentOpenHandlesMissingBodyAndUnknownLength(t *testing.T) {
	client := &paginatedAttachmentClient{fakeS3Client: newFakeS3Client(), output: &s3.GetObjectOutput{}}
	store := newS3Store(client, "bucket", "")
	if object, err := store.Open(t.Context(), "fixture", "file.txt"); object != nil || err == nil || !strings.Contains(err.Error(), "response body is empty") {
		t.Fatalf("missing body returned %+v, %v", object, err)
	}
	client.output.Body = io.NopCloser(strings.NewReader("fixture contents"))
	object, err := store.Open(t.Context(), "fixture", "file.txt")
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = object.Body.Close() }()
	content, err := io.ReadAll(object.Body)
	if err != nil || string(content) != "fixture contents" || object.Size != -1 {
		t.Fatalf("unknown length object = %+v, %q, %v", object, content, err)
	}
}
