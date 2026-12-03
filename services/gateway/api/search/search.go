// Package searchapi provides HTTP handlers for the Searching API.
package searchapi

import (
	"context"
	"net/http"
	"slices"

	"github.com/danielgtaylor/huma/v2"
	"github.com/lemuel-manske/castellani/services/gateway/api/params"
	"github.com/lemuel-manske/castellani/services/gateway/api/response"
	"github.com/lemuel-manske/castellani/services/gateway/api/transport"
	"github.com/lemuel-manske/castellani/services/gateway/application"
	"github.com/lemuel-manske/castellani/services/gateway/common"
)

func Register(api huma.API, app application.Application) {
	huma.Register(
		api,
		transport.Operation(
			huma.Operation{
				Method:      http.MethodGet,
				Path:        common.SearchPath,
				OperationID: "searchSnapshots",
				Tags:        []string{"Search"},
			},
			http.StatusOK,
			"Matching published historical snapshots only",
			400,
			502,
			503,
		),
		handler{
			app: app,
		}.search,
	)
}

type handler struct {
	app application.Application
}

type searchInput struct {
	Text         string `query:"q" required:"true" minLength:"1" maxLength:"500"`
	CollectionID string `query:"collectionId"`
	ArchiveID    string `query:"archiveId"`
	SnapshotID   string `query:"snapshotId"`
	CapturedFrom string `query:"capturedFrom" format:"date-time"`
	CapturedTo   string `query:"capturedTo" format:"date-time"`
	params.Pagination
}

func (h handler) search(ctx context.Context, input *searchInput) (*transport.JSON[application.SearchResults], error) {
	r := transport.Request(ctx)
	parameters := transport.QueryParameters(ctx)

	for name, values := range transport.Query(ctx) {
		known := slices.ContainsFunc(parameters, func(param *huma.Param) bool {
			return param.In == "query" && param.Name == name
		})

		if !known || len(values) != 1 {
			return nil, response.Problem(
				r,
				http.StatusBadRequest,
				"invalid-search",
				"Invalid Search",
				"unknown or repeated search parameter",
			)
		}
	}

	pagination, err := input.Parse(ctx)

	if err != nil {
		return nil, response.Problem(
			r,
			http.StatusBadRequest,
			"invalid-search",
			"Invalid Search",
			err.Error(),
		)
	}

	result, err := h.app.Search(ctx, application.SearchQuery{
		Text:         input.Text,
		CollectionID: input.CollectionID,
		ArchiveID:    input.ArchiveID,
		SnapshotID:   input.SnapshotID,
		CapturedFrom: input.CapturedFrom,
		CapturedTo:   input.CapturedTo,
		Pagination:   pagination,
	})

	if err != nil {
		return nil, response.DependencyError(
			r,
			err,
			"Search",
			"Search returned invalid results.",
		)
	}

	return transport.OK(result)
}
