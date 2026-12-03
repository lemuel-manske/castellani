package archiveapi

import (
	"context"
	"net/http"

	"github.com/danielgtaylor/huma/v2"
	"github.com/lemuel-manske/castellani/libs/httpx"
	"github.com/lemuel-manske/castellani/services/gateway/api/params"
	"github.com/lemuel-manske/castellani/services/gateway/api/response"
	"github.com/lemuel-manske/castellani/services/gateway/api/transport"
	"github.com/lemuel-manske/castellani/services/gateway/application"
	"github.com/lemuel-manske/castellani/services/gateway/common"
)

func (h handler) registerMetadata(api huma.API) {
	huma.Register(
		api,
		transport.Operation(
			huma.Operation{
				Method:      http.MethodGet,
				Path:        common.ArchiveAuthPath,
				OperationID: "getArchiveAuthWait",
				Tags:        []string{"Archives"},
			},
			http.StatusOK,
			"Current authentication wait and available client choices",
			400,
			502,
			503,
		),
		h.getAuthWait,
	)

	huma.Register(
		api,
		transport.Operation(
			huma.Operation{
				Method:      http.MethodPost,
				Path:        common.ArchiveAuthContinuePath,
				OperationID: "continueArchiveWithoutAuthRenewal",
				Tags:        []string{"Archives"},
			},
			http.StatusNoContent,
			"Authentication wait closed without renewal",
			400,
			502,
			503,
		),
		h.continueAuthWait,
	)

	huma.Register(
		api,
		transport.Operation(
			huma.Operation{
				Method:      http.MethodGet,
				Path:        common.PagesPath,
				OperationID: "listArchivePages",
				Tags:        []string{"Archives"},
			},
			http.StatusOK,
			"Page capture outcomes and snapshot metadata",
			400,
			404,
			502,
			503,
		),
		h.pages,
	)

	huma.Register(
		api,
		transport.Operation(
			huma.Operation{
				Method:      http.MethodGet,
				Path:        common.SnapshotPath,
				OperationID: "getSnapshot",
				Tags:        []string{"Archives"},
			},
			http.StatusOK,
			"Committed snapshot reference, without the raw captured HTTP body",
			400,
			404,
			502,
			503,
		),
		h.snapshot,
	)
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
