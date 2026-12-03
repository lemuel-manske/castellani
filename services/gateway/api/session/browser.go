package sessionapi

import (
	"net/http"
	"net/http/httputil"
	"net/url"

	"github.com/lemuel-manske/castellani/libs/httpx"
	"github.com/lemuel-manske/castellani/services/gateway/api/params"
	"github.com/lemuel-manske/castellani/services/gateway/api/response"
	"github.com/lemuel-manske/castellani/services/gateway/api/transport"
	"github.com/lemuel-manske/castellani/services/gateway/application"
	"github.com/lemuel-manske/castellani/services/gateway/common"
)

type browserHandler struct {
	app   application.Application
	proxy *httputil.ReverseProxy
}

func registerBrowser(api *transport.API, app application.Application, loginOrigin url.URL) {
	proxy := &httputil.ReverseProxy{
		FlushInterval: -1,
		Rewrite: func(request *httputil.ProxyRequest) {
			request.SetURL(&loginOrigin)
		},
	}

	h := browserHandler{
		app:   app,
		proxy: proxy,
	}

	transport.Register(api, transport.Endpoint{
		Method: http.MethodGet, Path: common.SessionBrowserPath,
		ID: "getSessionBrowser", Tag: "Sessions",
		Status: http.StatusOK,
		Responses: map[int]transport.Response{
			http.StatusOK: {Description: "Interactive browser UI for a live session", MediaType: "text/html"},
		},
		Problems: []int{400, 404, 409, 502, 503},
	}, transport.HTTP(h.serve))

	transport.Register(api, transport.Endpoint{
		Method: http.MethodGet, Path: common.SessionVNCPath,
	}, transport.HTTP(h.serve))
}

func (h browserHandler) serve(w http.ResponseWriter, r *http.Request, input *params.SessionPath) {
	id := input.SessionID

	if !httpx.ValidPathSegment(id) {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-session-id",
			"Invalid Session ID",
			"Invalid session ID.",
		))

		return
	}

	session, err := h.app.GetSession(r.Context(), id)

	if err != nil {
		response.WriteDependencyError(
			w,
			r,
			err,
			"Capture login manager",
			"Capture login manager returned invalid session metadata.",
		)

		return
	}

	closed := (session.Status == application.SessionStatusCompleted ||
		session.Status == application.SessionStatusCancelled ||
		session.Status == application.SessionStatusFailed ||
		session.Status == application.SessionStatusExpired)

	if closed {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusConflict,
			"session-closed",
			"Session Closed",
			"The interactive session is no longer available.",
		))

		return
	}

	h.proxy.ServeHTTP(w, r)
}
