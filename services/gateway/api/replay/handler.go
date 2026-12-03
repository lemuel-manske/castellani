// Package replayapi provides HTTP handlers for replaying archived web pages.
package replayapi

import (
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/go-chi/chi/v5"
	"github.com/lemuel-manske/castellani/libs/httpx"
	"github.com/lemuel-manske/castellani/libs/replaywebpage"
	"github.com/lemuel-manske/castellani/services/gateway/api/response"
	"github.com/lemuel-manske/castellani/services/gateway/application"
	"github.com/lemuel-manske/castellani/services/gateway/common"
)

type Handler struct {
	app application.Application
}

func NewHandler(app application.Application) Handler {
	return Handler{
		app: app,
	}
}

func (h Handler) Snapshot(w http.ResponseWriter, r *http.Request) {
	archiveID := chi.URLParam(r, common.ArchiveIDParameter)
	snapshotID := chi.URLParam(r, common.SnapshotIDParameter)

	if !httpx.ValidPathSegment(archiveID) {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-archive-id",
			"Invalid Archive ID",
			"Invalid archive ID.",
		),
		)

		return
	}

	if !httpx.ValidPathSegment(snapshotID) {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-snapshot-id",
			"Invalid Snapshot ID",
			"Invalid snapshot ID.",
		),
		)

		return
	}

	if err := h.app.RequirePublishedArchive(r.Context(), archiveID); err != nil {
		if response.WritePublicationError(
			w,
			r,
			err,
		) {
			return
		}

		response.WriteDependencyError(
			w,
			r,
			err,
			"Coordinator",
			"Coordinator returned invalid archive status.",
		)

		return
	}

	snapshot, err := h.app.GetSnapshot(
		r.Context(),
		archiveID,
		snapshotID,
	)

	if err != nil {
		response.WriteDependencyError(
			w,
			r,
			err,
			"Capture",
			"Capture returned invalid snapshot metadata.",
		)

		return
	}

	w.Header().Set(httpx.HeaderLocation, replayPageURL(
		archiveID,
		snapshot.URL,
		snapshot.CapturedAt,
	))
	w.Header().Set(httpx.HeaderCacheControl, httpx.CacheNoStore)

	w.WriteHeader(http.StatusFound)
}

func (h Handler) Page(w http.ResponseWriter, r *http.Request) {
	pageURL := r.URL.Query().Get("url")
	source := r.URL.Query().Get("source")
	ts := r.URL.Query().Get("ts")

	if source == "" || pageURL == "" {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-replay",
			"Invalid Replay Request",
			"source and url query parameters are required.",
		))

		return
	}

	if !validReplaySource(source) || !httpx.ValidHTTPURL(pageURL) {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-replay",
			"Invalid Replay Request",
			"Replay source or url is invalid.",
		))

		return
	}

	doc, err := replaywebpage.RenderPage(
		source,
		pageURL,
		ts,
	)

	if err != nil {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusInternalServerError,
			"internal",
			"Internal Server Error",
			"Replay page could not be rendered.",
		))

		return
	}

	w.Header().Set(httpx.HeaderContentType, "text/html; charset=utf-8")
	w.Header().Set(httpx.HeaderCacheControl, httpx.CacheNoStore)

	_, _ = w.Write(doc)
}

func (h Handler) Asset(w http.ResponseWriter, r *http.Request) {
	name := strings.TrimPrefix(chi.URLParam(r, "*"), "/")

	replaywebpage.ServeAsset(
		w,
		r,
		name,
	)
}

func replayPageURL(archiveID, pageURL, capturedAt string) string {
	values := url.Values{}

	values.Set("source", common.ArchivePathPrefix+url.PathEscape(archiveID)+common.WACZPathSuffix)
	values.Set("url", pageURL)

	if ts := replayTimestamp(capturedAt); ts != "" {
		values.Set("ts", ts)
	}

	return common.ReplayPath + "?" + values.Encode()
}

func replayTimestamp(capturedAt string) string {
	if capturedAt == "" {
		return ""
	}

	t, err := time.Parse(time.RFC3339Nano, capturedAt)

	if err != nil {
		t, err = time.Parse(time.RFC3339, capturedAt)

		if err != nil {
			return ""
		}
	}

	return t.UTC().Format(time.RFC3339)
}

func validReplaySource(source string) bool {
	if !strings.HasPrefix(source, common.ArchivePathPrefix) || !strings.HasSuffix(source, common.WACZPathSuffix) {
		return false
	}

	archiveID := strings.TrimSuffix(strings.TrimPrefix(source, common.ArchivePathPrefix), common.WACZPathSuffix)

	return httpx.ValidPathSegment(archiveID)
}
