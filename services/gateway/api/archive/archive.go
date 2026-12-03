// Package archiveapi provides HTTP handlers for the Archiving API.
package archiveapi

import (
	"context"
	"errors"
	"net/http"
	"net/url"

	"github.com/danielgtaylor/huma/v2"
	"github.com/lemuel-manske/castellani/libs/httpx"
	"github.com/lemuel-manske/castellani/services/gateway/api/params"
	"github.com/lemuel-manske/castellani/services/gateway/api/response"
	"github.com/lemuel-manske/castellani/services/gateway/api/transport"
	"github.com/lemuel-manske/castellani/services/gateway/application"
	"github.com/lemuel-manske/castellani/services/gateway/common"
)

func Register(api huma.API, app application.Application) {
	h := handler{
		app: app,
	}

	huma.Register(
		api,
		transport.Operation(
			huma.Operation{
				Method:      http.MethodPost,
				Path:        common.ArchivesPath,
				OperationID: "createArchive",
				Tags:        []string{"Archives"},
				Summary:     "Durably admit an asynchronous archive run",
				Middlewares: huma.Middlewares{
					transport.JSONRequest[application.ArchiveRequest](invalidArchiveBody, invalidArchiveKey),
				},
			},
			http.StatusAccepted,
			"Admitted or idempotent replay of prior admission",
			400,
			409,
			422,
			502,
			503,
		),
		h.create,
	)

	huma.Register(
		api,
		transport.Operation(
			huma.Operation{
				Method:      http.MethodGet,
				Path:        common.ArchivePath,
				OperationID: "getArchive",
				Tags:        []string{"Archives"},
			},
			http.StatusOK,
			"Durable archive state; search progress is independent",
			400,
			404,
			502,
			503,
		),
		h.status,
	)

	huma.Register(
		api,
		transport.Operation(
			huma.Operation{
				Method:      http.MethodPost,
				Path:        common.ArchiveAbortPath,
				OperationID: "abortArchive",
				Tags:        []string{"Archives"},
				Summary:     "Abort an archive before the publication decision",
				Description: "Repeating an abort for an already compensating archive is idempotent.",
			},
			http.StatusNoContent,
			"Abort committed; archive is compensating",
			400,
			404,
			409,
			502,
			503,
		),
		h.abort,
	)

	h.registerMetadata(api)
}

type handler struct {
	app application.Application
}

type createInput struct {
	Key  transport.IdempotencyKey `header:"Idempotency-Key" required:"true" doc:"Opaque caller-supplied key; retained for at least 24 hours."`
	Body application.ArchiveRequest
}

type createOutput struct {
	Location string `header:"Location" doc:"Archive status resource"`
	Body     application.ArchiveAccepted
}

func (h handler) create(ctx context.Context, input *createInput) (*createOutput, error) {
	accepted, err := h.app.CreateArchive(
		ctx,
		string(input.Key),
		transport.RawBody(ctx),
	)

	if err != nil {
		return nil, archiveFailure(
			transport.Request(ctx),
			err,
			"Admission could not be confirmed. Retry with the same Idempotency-Key.",
		)
	}

	accepted.StatusURL = common.ArchivePathPrefix + url.PathEscape(accepted.ArchiveID)

	return &createOutput{
		Location: accepted.StatusURL,
		Body:     accepted,
	}, nil
}

func (h handler) abort(ctx context.Context, input *params.ArchivePath) (*struct{}, error) {
	r := transport.Request(ctx)

	if err := input.Validate(r); err != nil {
		return nil, err
	}

	if err := h.app.AbortArchive(ctx, input.ArchiveID); err != nil {
		return nil, archiveFailure(
			r,
			err,
			"Archive abort is temporarily unavailable.",
		)
	}

	return nil, nil
}

func (h handler) status(ctx context.Context, input *params.ArchivePath) (*transport.JSON[application.ArchiveStatus], error) {
	r := transport.Request(ctx)

	if err := input.Validate(r); err != nil {
		return nil, err
	}

	status, err := h.app.GetArchive(ctx, input.ArchiveID)

	if err != nil {
		return nil, archiveFailure(
			r,
			err,
			"Archive status is temporarily unavailable.",
		)
	}

	if pollsAuthWait(status.Status) {
		authWait, err := h.app.GetAuthWait(ctx, input.ArchiveID)

		if err != nil {
			return nil, archiveFailure(
				r,
				err,
				"Archive status is temporarily unavailable.",
			)
		}

		if authWait.Status == application.AuthWaitStatus {
			status.Status = application.AuthWaitStatus
			status.AuthWait = &authWait
		}
	}

	return transport.OK(status)
}

func pollsAuthWait(status string) bool {
	switch status {
	case application.ArchiveStatusAccepted, application.ArchiveStatusRunning, application.ArchiveStatusFinalizing,
		application.ArchiveStatusCompensating:
		return true
	default:
		return false
	}
}

func invalidArchiveKey(r *http.Request) httpx.Problem {
	return httpx.NewProblem(
		r,
		http.StatusBadRequest,
		"idempotency-key",
		"Invalid Idempotency Key",
		"Idempotency-Key must be 8 to 200 characters without surrounding whitespace.",
	)
}

func invalidArchiveBody(r *http.Request, err error) httpx.Problem {
	switch {
	case errors.Is(err, httpx.ErrContentType):
		return httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"content-type",
			"Invalid Content Type",
			"Expected application/json.",
		)
	case errors.Is(err, httpx.ErrExtraJSON):
		return httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-json",
			"Invalid Request",
			"Expected exactly one JSON object.",
		)
	case errors.Is(err, httpx.ErrInvalidJSON):
		return httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-json",
			"Invalid Request",
			"Expected a valid archive JSON object.",
		)
	default:
		return httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-json",
			"Invalid Request",
			"The archive request is invalid or exceeds the size limit.",
		)
	}
}

func archiveFailure(
	r *http.Request,
	err error,
	unavailableDetail string,
) error {
	var failure *application.DependencyFailure

	switch {
	case errors.As(err, &failure):
		return response.WithProblem(httpx.Problem{
			Type:     failure.Type,
			Title:    failure.Title,
			Status:   failure.Status,
			Detail:   failure.Detail,
			Instance: r.URL.Path,
		})
	case errors.Is(err, application.ErrInvalidUpstream):
		return response.Problem(
			r,
			http.StatusBadGateway,
			"invalid-upstream",
			"Invalid Upstream Response",
			"Coordinator returned an unexpected response.",
		)
	default:
		return response.Problem(
			r,
			http.StatusServiceUnavailable,
			"coordinator-unavailable",
			"Coordinator Unavailable",
			unavailableDetail,
		)
	}
}
