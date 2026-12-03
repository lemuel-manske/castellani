// Package params defines public HTTP parameters and their validation.
package params

import (
	"context"
	"errors"
	"net/http"
	"strconv"

	"github.com/danielgtaylor/huma/v2"
	"github.com/lemuel-manske/castellani/libs/httpx"
	"github.com/lemuel-manske/castellani/services/gateway/api/response"
	"github.com/lemuel-manske/castellani/services/gateway/api/transport"
	"github.com/lemuel-manske/castellani/services/gateway/application"
)

type ArchivePath struct {
	ArchiveID string `path:"archiveId"`
}

func (p ArchivePath) Validate(r *http.Request) error {
	if !httpx.ValidPathSegment(p.ArchiveID) {
		return response.Problem(
			r,
			http.StatusBadRequest,
			"invalid-archive-id",
			"Invalid Archive ID",
			"Invalid archive ID.",
		)
	}

	return nil
}

type SnapshotPath struct {
	ArchivePath
	SnapshotID string `path:"snapshotId"`
}

func (p SnapshotPath) Validate(r *http.Request) error {
	if err := p.ArchivePath.Validate(r); err != nil {
		return err
	}

	if !httpx.ValidPathSegment(p.SnapshotID) {
		return response.Problem(
			r,
			http.StatusBadRequest,
			"invalid-snapshot-id",
			"Invalid Snapshot ID",
			"Invalid snapshot ID.",
		)
	}

	return nil
}

type SessionPath struct {
	SessionID string `path:"sessionId"`
}

func (p SessionPath) Validate(r *http.Request) error {
	if !httpx.ValidPathSegment(p.SessionID) {
		return response.Problem(
			r,
			http.StatusBadRequest,
			"invalid-session-id",
			"Invalid Session ID",
			"Invalid session ID.",
		)
	}

	return nil
}

type Pagination struct {
	Limit  pageLimit `query:"limit"`
	Cursor string    `query:"cursor" doc:"Opaque pagination cursor; never an access token."`
}

// Keep the limit as text until the handler can validate it in the existing order.
type pageLimit string

func (pageLimit) Schema(huma.Registry) *huma.Schema {
	minimum, maximum := 1.0, 100.0

	return &huma.Schema{
		Type:    "integer",
		Minimum: &minimum,
		Maximum: &maximum,
		Default: 25,
	}
}

func (p Pagination) Parse(ctx context.Context) (application.Pagination, error) {
	values := transport.Query(ctx)

	if len(values["limit"]) > 1 {
		return application.Pagination{}, errors.New("limit must be supplied once")
	}

	if len(values["cursor"]) > 1 {
		return application.Pagination{}, errors.New("cursor must be supplied once")
	}

	pagination := application.Pagination{
		Cursor: p.Cursor,
	}

	if values.Has("limit") {
		limit, err := strconv.Atoi(string(p.Limit))

		if err != nil {
			return application.Pagination{}, errors.New("limit must be an integer")
		}

		pagination.Limit = &limit
	}

	return pagination, nil
}
