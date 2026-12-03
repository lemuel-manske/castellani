// Package response formats public Gateway HTTP failures.
package response

import (
	"errors"
	"net/http"

	"github.com/lemuel-manske/castellani/libs/httpx"
	"github.com/lemuel-manske/castellani/services/gateway/application"
)

type problemError struct {
	httpx.Problem
	contentRange string
}

func (p problemError) Error() string { return p.Detail }

func (p problemError) GetStatus() int { return p.Status }

func (p problemError) GetHeaders() http.Header {
	headers := http.Header{
		httpx.HeaderCacheControl: {httpx.CacheNoStore},
	}

	if p.contentRange != "" {
		headers.Set("Content-Range", p.contentRange)
	}

	return headers
}

func (p problemError) ContentType(string) string { return httpx.MediaTypeProblem }

func Problem(
	r *http.Request,
	status int,
	kind, title, detail string,
) error {
	return WithProblem(httpx.NewProblem(
		r,
		status,
		kind,
		title,
		detail,
	))
}

func WithProblem(problem httpx.Problem) error {
	return problemError{
		Problem: problem,
	}
}

func WritePublicationError(
	w http.ResponseWriter,
	r *http.Request,
	err error,
) bool {
	if !errors.Is(err, application.ErrArchiveNotPublished) {
		return false
	}

	httpx.WriteProblem(w, archiveNotPublished(r))

	return true
}

func archiveNotPublished(r *http.Request) httpx.Problem {
	return httpx.NewProblem(
		r,
		http.StatusNotFound,
		"archive-not-published",
		"Archive Not Published",
		"The requested archive content is not available.",
	)
}

func PublicationError(r *http.Request, err error) error {
	if errors.Is(err, application.ErrArchiveNotPublished) {
		return problemError{
			Problem: archiveNotPublished(r),
		}
	}

	return DependencyError(
		r,
		err,
		"Coordinator",
		"Coordinator returned invalid archive status.",
	)
}

func WriteDependencyError(
	w http.ResponseWriter,
	r *http.Request,
	err error,
	service, invalidDetail string,
) {
	problem := dependencyProblem(
		r,
		err,
		service,
		invalidDetail,
	)

	if problem.contentRange != "" {
		w.Header().Set("Content-Range", problem.contentRange)
	}

	httpx.WriteProblem(w, problem.Problem)
}

func DependencyError(
	r *http.Request,
	err error,
	service, invalidDetail string,
) error {
	return dependencyProblem(
		r,
		err,
		service,
		invalidDetail,
	)
}

func dependencyProblem(
	r *http.Request,
	err error,
	service, invalidDetail string,
) problemError {
	var failure *application.DependencyFailure

	if errors.As(err, &failure) {
		result := problemError{
			Problem: httpx.Problem{
				Type:     failure.Type,
				Title:    failure.Title,
				Status:   failure.Status,
				Detail:   failure.Detail,
				Instance: r.URL.Path,
			},
		}

		if failure.Status == http.StatusRequestedRangeNotSatisfiable {
			result.contentRange = failure.ContentRange
		}

		return result
	}

	if errors.Is(err, application.ErrInvalidUpstream) {
		return problemError{
			Problem: httpx.NewProblem(
				r,
				http.StatusBadGateway,
				"invalid-upstream",
				"Invalid Upstream Response",
				invalidDetail,
			),
		}
	}

	return problemError{
		Problem: httpx.NewProblem(
			r,
			http.StatusServiceUnavailable,
			"dependency-unavailable",
			"Dependency Unavailable",
			service+" could not complete the request.",
		),
	}
}
