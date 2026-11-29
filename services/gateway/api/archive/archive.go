// Package archiveapi provides HTTP handlers for the Archiving API
package archiveapi

import (
	"encoding/json"
	"errors"
	"net/http"
	"net/url"

	"github.com/go-chi/chi/v5"
	"github.com/lemuel-manske/castellani/libs/httpx"
	"github.com/lemuel-manske/castellani/services/gateway/application"
	"github.com/lemuel-manske/castellani/services/gateway/common"
)

const (
	archiveStatusAccepted     = "ACCEPTED"
	archiveStatusCompensating = "COMPENSATING"
	archiveStatusFinalizing   = "FINALIZING"
	archiveStatusRunning      = "RUNNING"
	authWaitStatus            = "WAITING_FOR_AUTH"
)

func pollsAuthWait(status string) bool {
	switch status {
	case archiveStatusAccepted, archiveStatusRunning, archiveStatusFinalizing,
		archiveStatusCompensating:
		return true
	default:
		return false
	}
}

type Handler struct {
	app application.Application
}

type createRequest struct {
	SeedURL           string   `json:"seedUrl"`
	CollectionID      string   `json:"collectionId,omitempty"`
	MaxDepth          *int     `json:"maxDepth"`
	MaxPages          *int     `json:"maxPages"`
	AllowedOrigins    []string `json:"allowedOrigins,omitempty"`
	AuthGeneration    *int     `json:"authGeneration,omitempty"`
	NormalizerVersion *string  `json:"normalizerVersion,omitempty"`
}

func NewHandler(app application.Application) Handler {
	return Handler{
		app: app,
	}
}

func (h Handler) Create(w http.ResponseWriter, r *http.Request) {
	key := r.Header.Get(httpx.HeaderIdempotencyKey)

	if !httpx.ValidIdempotencyKey(key) {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"idempotency-key",
			"Invalid Idempotency Key",
			"Idempotency-Key must be 8 to 200 characters without surrounding whitespace.",
		))

		return
	}

	var input createRequest
	raw, err := httpx.DecodeJSONBytes(
		w,
		r,
		&input,
	)

	if err != nil {
		switch {
		case errors.Is(err, httpx.ErrContentType):
			httpx.WriteProblem(w, httpx.NewProblem(
				r,
				http.StatusBadRequest,
				"content-type",
				"Invalid Content Type",
				"Expected application/json.",
			))
		case errors.Is(err, httpx.ErrExtraJSON):
			httpx.WriteProblem(w, httpx.NewProblem(
				r,
				http.StatusBadRequest,
				"invalid-json",
				"Invalid Request",
				"Expected exactly one JSON object.",
			))
		case errors.Is(err, httpx.ErrInvalidJSON):
			httpx.WriteProblem(w, httpx.NewProblem(
				r,
				http.StatusBadRequest,
				"invalid-json",
				"Invalid Request",
				"Expected a valid archive JSON object.",
			))
		default:
			httpx.WriteProblem(w, httpx.NewProblem(
				r,
				http.StatusBadRequest,
				"invalid-json",
				"Invalid Request",
				"The archive request is invalid or exceeds the size limit.",
			))
		}

		return
	}

	accepted, err := h.app.CreateArchive(
		r.Context(),
		key,
		raw,
	)

	if err != nil {
		writeFailure(
			w,
			r,
			err,
			"Admission could not be confirmed. Retry with the same Idempotency-Key.",
		)

		return
	}

	accepted.StatusURL = common.ArchivePathPrefix + url.PathEscape(accepted.ArchiveID)
	w.Header().Set(httpx.HeaderLocation, accepted.StatusURL)
	httpx.JSON(
		w,
		http.StatusAccepted,
		accepted,
	)
}

func (h Handler) Abort(w http.ResponseWriter, r *http.Request) {
	id := chi.URLParam(r, common.ArchiveIDParameter)

	if !httpx.ValidPathSegment(id) {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-archive-id",
			"Invalid Archive ID",
			"Invalid archive ID.",
		))

		return
	}

	if err := h.app.AbortArchive(r.Context(), id); err != nil {
		writeFailure(
			w,
			r,
			err,
			"Archive abort is temporarily unavailable.",
		)

		return
	}

	w.WriteHeader(http.StatusNoContent)
}

func (h Handler) Status(w http.ResponseWriter, r *http.Request) {
	id := chi.URLParam(r, common.ArchiveIDParameter)

	if !httpx.ValidPathSegment(id) {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-archive-id",
			"Invalid Archive ID",
			"Invalid archive ID.",
		))

		return
	}

	document, err := h.app.GetArchive(r.Context(), id)

	if err != nil {
		writeFailure(
			w,
			r,
			err,
			"Archive status is temporarily unavailable.",
		)

		return
	}

	var status struct {
		Status string `json:"status"`
	}

	if err := json.Unmarshal(document, &status); err == nil && pollsAuthWait(status.Status) {
		authWait, err := h.app.GetAuthWait(r.Context(), id)

		if err != nil {
			writeFailure(
				w,
				r,
				err,
				"Archive status is temporarily unavailable.",
			)

			return
		}

		if authWait.Status == authWaitStatus {
			document = withAuthWait(document, authWait)
		}
	}

	httpx.JSON(
		w,
		http.StatusOK,
		document,
	)
}

func withAuthWait(document []byte, authWait application.AuthWait) []byte {
	var fields map[string]json.RawMessage

	if err := json.Unmarshal(document, &fields); err != nil {
		return document
	}

	status, err := json.Marshal(authWait)

	if err != nil {
		return document
	}

	fields["status"] = json.RawMessage(`"WAITING_FOR_AUTH"`)
	fields["authWait"] = status

	merged, err := json.Marshal(fields)

	if err != nil {
		return document
	}

	return merged
}

func writeFailure(
	w http.ResponseWriter,
	r *http.Request,
	err error,
	unavailableDetail string,
) {
	var dependencyFailure *application.DependencyFailure

	switch {
	case errors.As(err, &dependencyFailure):
		httpx.WriteProblem(w, httpx.Problem{
			Type:     dependencyFailure.Type,
			Title:    dependencyFailure.Title,
			Status:   dependencyFailure.Status,
			Detail:   dependencyFailure.Detail,
			Instance: r.URL.Path,
		})
	case errors.Is(err, application.ErrInvalidUpstream):
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadGateway,
			"invalid-upstream",
			"Invalid Upstream Response",
			"Coordinator returned an unexpected response.",
		))
	default:
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusServiceUnavailable,
			"coordinator-unavailable",
			"Coordinator Unavailable",
			unavailableDetail,
		))
	}
}
