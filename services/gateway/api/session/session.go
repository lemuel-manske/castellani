// Package sessionapi provides HTTP handlers for the Sessions API.
package sessionapi

import (
	"context"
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
				Path:        common.SessionsPath,
				OperationID: "createSession",
				Tags:        []string{"Sessions"},
				Summary:     "Start short-lived target-site interactive authentication",
				Middlewares: huma.Middlewares{
					transport.JSONRequest[application.SessionCreateRequest](invalidSessionBody, invalidSessionKey),
				},
			},
			http.StatusCreated,
			"Session created or replay of the prior session-creation response",
			400,
			409,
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
				Path:        common.SessionPath,
				OperationID: "getSession",
				Tags:        []string{"Sessions"},
			},
			http.StatusOK,
			"Session lifecycle status",
			400,
			404,
			502,
			503,
		),
		h.get,
	)

	huma.Register(
		api,
		transport.Operation(
			huma.Operation{
				Method:      http.MethodPut,
				Path:        common.SessionPath,
				OperationID: "updateSession",
				Tags:        []string{"Sessions"},
				Summary:     "Idempotently transition an interactive session to a terminal desired state",
				Middlewares: huma.Middlewares{
					transport.JSONRequest[application.SessionUpdateRequest](invalidSessionBody, nil),
				},
			},
			http.StatusOK,
			"Existing or newly finalized session; repeated completion returns the same auth generation",
			400,
			404,
			409,
			502,
			503,
		),
		h.update,
	)
}

type handler struct {
	app application.Application
}

type createInput struct {
	Key  transport.IdempotencyKey `header:"Idempotency-Key" required:"true" doc:"Repeated requests with the same key and body return the same session during the retention period."`
	Body application.SessionCreateRequest
}

type createOutput struct {
	Location string `header:"Location" doc:"Session status resource"`
	Body     application.Session
}

type updateInput struct {
	params.SessionPath
	Body application.SessionUpdateRequest
}

func (h handler) create(ctx context.Context, input *createInput) (*createOutput, error) {
	result, err := h.app.CreateSession(
		ctx,
		string(input.Key),
		input.Body,
		transport.RawBody(ctx),
	)

	if err != nil {
		return nil, sessionFailure(transport.Request(ctx), err)
	}

	return &createOutput{
		Location: sessionURL(result.SessionID),
		Body:     withBrowserURL(result),
	}, nil
}

func (h handler) get(ctx context.Context, input *params.SessionPath) (*transport.JSON[application.Session], error) {
	r := transport.Request(ctx)

	if err := input.Validate(r); err != nil {
		return nil, err
	}

	result, err := h.app.GetSession(ctx, input.SessionID)

	if err != nil {
		return nil, sessionFailure(r, err)
	}

	return transport.OK(withBrowserURL(result))
}

func (h handler) update(ctx context.Context, input *updateInput) (*transport.JSON[application.Session], error) {
	r := transport.Request(ctx)

	if err := input.Validate(r); err != nil {
		return nil, err
	}

	result, err := h.app.UpdateSession(
		ctx,
		input.SessionID,
		transport.RawBody(ctx),
	)

	if err != nil {
		return nil, sessionFailure(r, err)
	}

	return transport.OK(withBrowserURL(result))
}

func sessionFailure(r *http.Request, err error) error {
	return response.DependencyError(
		r,
		err,
		"Capture login manager",
		"Capture login manager returned invalid session metadata.",
	)
}

func invalidSessionKey(r *http.Request) httpx.Problem {
	return httpx.NewProblem(
		r,
		http.StatusBadRequest,
		"invalid-idempotency-key",
		"Invalid Idempotency Key",
		"Idempotency-Key is required and must contain 8 to 200 characters.",
	)
}

func invalidSessionBody(r *http.Request, err error) httpx.Problem {
	return httpx.NewProblem(
		r,
		http.StatusBadRequest,
		"invalid-session",
		"Invalid Session",
		err.Error(),
	)
}

func sessionURL(id string) string {
	return common.SessionPathPrefix + url.PathEscape(id)
}

func withBrowserURL(session application.Session) application.Session {
	session.BrowserURL = sessionURL(session.SessionID) + "/browser"

	return session
}
