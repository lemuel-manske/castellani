package archiveapi

import (
	"context"
	"net/http"

	"github.com/lemuel-manske/castellani/libs/httpx"
	"github.com/lemuel-manske/castellani/services/gateway/api/params"
	"github.com/lemuel-manske/castellani/services/gateway/api/response"
	"github.com/lemuel-manske/castellani/services/gateway/api/transport"
	"github.com/lemuel-manske/castellani/services/gateway/application"
	"github.com/lemuel-manske/castellani/services/gateway/common"
)

func (h handler) registerMetadata(api *transport.API) {
	transport.Register(
		api,
		transport.Endpoint{
			Method:    http.MethodPut,
			Path:      common.ArchiveAuthPath,
			ID:        "refreshArchiveBrowserAuth",
			Tag:       "Archives",
			Status:    http.StatusNoContent,
			Success:   "Browser cookies activated for the existing archive",
			Problems:  []int{400, 401, 403, 409, 413, 422, 502, 503},
			BodyCheck: transport.JSONRequest[application.BrowserAuthRefresh](invalidArchiveBody, nil),
		},
		h.refreshBrowserAuth,
	)

	transport.Register(
		api,
		transport.Endpoint{
			Method:   http.MethodGet,
			Path:     common.ArchiveAuthPath,
			ID:       "getArchiveAuthWait",
			Tag:      "Archives",
			Status:   http.StatusOK,
			Success:  "Current authentication wait and available client choices",
			Problems: []int{400, 502, 503},
		},
		h.getAuthWait,
	)

	transport.Register(
		api,
		transport.Endpoint{
			Method:   http.MethodPost,
			Path:     common.ArchiveAuthContinuePath,
			ID:       "continueArchiveWithoutAuthRenewal",
			Tag:      "Archives",
			Status:   http.StatusNoContent,
			Success:  "Authentication wait closed without renewal",
			Problems: []int{400, 502, 503},
		},
		h.continueAuthWait,
	)

	transport.Register(
		api,
		transport.Endpoint{
			Method:   http.MethodGet,
			Path:     common.PagesPath,
			ID:       "listArchivePages",
			Tag:      "Archives",
			Status:   http.StatusOK,
			Success:  "Page capture outcomes and snapshot metadata",
			Problems: []int{400, 404, 502, 503},
		},
		h.pages,
	)

	transport.Register(
		api,
		transport.Endpoint{
			Method:   http.MethodGet,
			Path:     common.SnapshotPath,
			ID:       "getSnapshot",
			Tag:      "Archives",
			Status:   http.StatusOK,
			Success:  "Committed snapshot reference, without the raw captured HTTP body",
			Problems: []int{400, 404, 502, 503},
		},
		h.snapshot,
	)
}

type refreshBrowserAuthInput struct {
	params.ArchivePath
	Body application.BrowserAuthRefresh
}

func (h handler) refreshBrowserAuth(ctx context.Context, input *refreshBrowserAuthInput) (*struct{}, error) {
	r := transport.Request(ctx)

	if err := input.Validate(r); err != nil {
		return nil, err
	}

	if err := h.app.RefreshBrowserAuth(
		ctx,
		input.ArchiveID,
		input.Body,
	); err != nil {
		return nil, response.DependencyError(
			r,
			err,
			"Capture",
			"Capture could not refresh authentication.",
		)
	}

	return nil, nil
}

func (h handler) getAuthWait(ctx context.Context, input *params.ArchivePath) (*transport.JSON[application.AuthWait], error) {
	r := transport.Request(ctx)

	if err := input.Validate(r); err != nil {
		return nil, err
	}

	result, err := h.app.GetAuthWait(ctx, input.ArchiveID)

	if err != nil {
		return nil, response.DependencyError(
			r,
			err,
			"Capture",
			"Capture could not report the authentication wait.",
		)
	}

	return transport.OK(result)
}

func (h handler) continueAuthWait(ctx context.Context, input *params.ArchivePath) (*struct{}, error) {
	r := transport.Request(ctx)

	if err := input.Validate(r); err != nil {
		return nil, err
	}

	if err := h.app.ContinueAuthWait(ctx, input.ArchiveID); err != nil {
		return nil, response.DependencyError(
			r,
			err,
			"Capture",
			"Capture could not close the authentication wait.",
		)
	}

	return nil, nil
}

type pagesInput struct {
	params.ArchivePath
	params.Pagination
}

func (h handler) pages(ctx context.Context, input *pagesInput) (*transport.JSON[application.Pages], error) {
	r := transport.Request(ctx)

	if err := input.Validate(r); err != nil {
		return nil, err
	}

	if err := h.app.RequirePublishedArchive(ctx, input.ArchiveID); err != nil {
		return nil, response.PublicationError(r, err)
	}

	pagination, err := input.Parse(ctx)

	if err != nil {
		return nil, response.Problem(
			r,
			http.StatusBadRequest,
			"invalid-pagination",
			"Invalid Pagination",
			err.Error(),
		)
	}

	result, err := h.app.ListPages(
		ctx,
		input.ArchiveID,
		pagination,
	)

	if err != nil {
		return nil, response.DependencyError(
			r,
			err,
			"Capture",
			"Capture returned invalid page metadata.",
		)
	}

	return transport.OK(result)
}

func (h handler) snapshot(ctx context.Context, input *params.SnapshotPath) (*transport.JSON[application.Snapshot], error) {
	r := transport.Request(ctx)

	if !httpx.ValidPathSegment(input.ArchiveID) || !httpx.ValidPathSegment(input.SnapshotID) {
		return nil, response.Problem(
			r,
			http.StatusBadRequest,
			"invalid-snapshot-id",
			"Invalid Snapshot ID",
			"Invalid snapshot ID.",
		)
	}

	if err := h.app.RequirePublishedArchive(ctx, input.ArchiveID); err != nil {
		return nil, response.PublicationError(r, err)
	}

	result, err := h.app.GetSnapshot(
		ctx,
		input.ArchiveID,
		input.SnapshotID,
	)

	if err != nil {
		return nil, response.DependencyError(
			r,
			err,
			"Capture",
			"Capture returned invalid snapshot metadata.",
		)
	}

	return transport.OK(result)
}
