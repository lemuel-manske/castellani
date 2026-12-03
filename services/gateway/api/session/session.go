// Package sessionapi provides HTTP handlers for the Sessions API.
package sessionapi

import (
	"context"
	"net/http"
	"net/url"

	"github.com/lemuel-manske/castellani/libs/httpx"
	"github.com/lemuel-manske/castellani/services/gateway/api/params"
	"github.com/lemuel-manske/castellani/services/gateway/api/response"
	"github.com/lemuel-manske/castellani/services/gateway/api/transport"
	"github.com/lemuel-manske/castellani/services/gateway/application"
	"github.com/lemuel-manske/castellani/services/gateway/common"
)

func Register(api *transport.API, app application.Application, loginOrigin url.URL) {
	h := handler{app: app}

	transport.Register(api, transport.Endpoint{
		Method: http.MethodPost, Path: common.SessionsPath,
		ID: "createSession", Tag: "Sessions",
		Summary:   "Start short-lived target-site interactive authentication",
		Status:    http.StatusCreated,
		Success:   "Session created or replay of the prior session-creation response",
		Problems:  []int{400, 409, 502, 503},
		BodyCheck: transport.JSONRequest[application.SessionCreateRequest](invalidSessionBody, invalidSessionKey),
	}, h.create)

	transport.Register(api, transport.Endpoint{
		Method: http.MethodGet, Path: common.SessionPath,
		ID: "getSession", Tag: "Sessions",
		Status:   http.StatusOK,
		Success:  "Session lifecycle status",
		Problems: []int{400, 404, 502, 503},
	}, h.get)

	transport.Register(api, transport.Endpoint{
		Method: http.MethodPut, Path: common.SessionPath,
		ID: "updateSession", Tag: "Sessions",
		Summary:   "Idempotently transition an interactive session to a terminal desired state",
		Status:    http.StatusOK,
		Success:   "Existing or newly finalized session; repeated completion returns the same auth generation",
		Problems:  []int{400, 404, 409, 502, 503},
		BodyCheck: transport.JSONRequest[application.SessionUpdateRequest](invalidSessionBody, nil),
	}, h.update)

	registerBrowser(api, app, loginOrigin)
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
