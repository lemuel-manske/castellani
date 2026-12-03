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
	"github.com/lemuel-manske/castellani/services/gateway/api/params"
	"github.com/lemuel-manske/castellani/services/gateway/api/response"
	"github.com/lemuel-manske/castellani/services/gateway/api/transport"
	"github.com/lemuel-manske/castellani/services/gateway/application"
	"github.com/lemuel-manske/castellani/services/gateway/common"
)

type handler struct {
	app     application.Application
	private *PrivateReplay
}

func Register(
	api *transport.API,
	app application.Application,
	private *PrivateReplay,
) {
	h := handler{
		app:     app,
		private: private,
	}

	transport.Register(
		api,
		transport.Endpoint{
			Method:  http.MethodGet,
			Path:    common.SnapshotReplayPath,
			ID:      "replaySnapshot",
			Tag:     "Archives",
			Status:  http.StatusFound,
			Summary: "Resolve a committed snapshot to the self-hosted ReplayWeb.page view",
			Responses: map[int]transport.Response{
				http.StatusFound: {
					Description: "Redirect to the replay URL for the published snapshot",
					Headers: map[string]transport.Header{
						httpx.HeaderLocation: {
							Description: "Replay page URL",
						},
					},
				},
			},
			Problems: []int{400, 404, 502, 503},
		},
		transport.HTTP(h.snapshot),
	)

	transport.Register(
		api,
		transport.Endpoint{
			Method:  http.MethodGet,
			Path:    common.ReplayPath,
			ID:      "getReplayPage",
			Tag:     "Archives",
			Status:  http.StatusOK,
			Summary: "Serve the self-hosted ReplayWeb.page embed",
			Responses: map[int]transport.Response{
				http.StatusOK: {
					Description: "ReplayWeb.page embed page",
					MediaType:   "text/html",
				},
			},
			Problems: []int{400, 500},
		},
		transport.HTTP(h.page),
	)

	transport.Register(
		api,
		transport.Endpoint{
			Method: http.MethodGet,
			Path:   common.ReplayAssetsPath,
		},
		transport.Native(h.asset),
	)
}

func (h handler) snapshot(
	w http.ResponseWriter,
	r *http.Request,
	input *params.SnapshotPath,
) {
	archiveID, snapshotID := input.ArchiveID, input.SnapshotID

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

	location := replayPageURL(
		common.ArchivePathPrefix+url.PathEscape(archiveID)+common.WACZPathSuffix,
		snapshot.URL,
		snapshot.CapturedAt,
	).String()

	if h.private != nil {
		location = h.private.pageURL(
			archiveID,
			snapshot.URL,
			snapshot.CapturedAt,
		)
	}

	w.Header().Set(httpx.HeaderLocation, location)
	w.Header().Set(httpx.HeaderCacheControl, httpx.CacheNoStore)

	w.WriteHeader(http.StatusFound)
}

type pageInput struct {
	Source    string `query:"source" required:"true"`
	URL       string `query:"url" required:"true" format:"uri"`
	Timestamp string `query:"ts"`
}

func (h handler) page(
	w http.ResponseWriter,
	r *http.Request,
	input *pageInput,
) {
	pageURL, source := input.URL, input.Source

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

	_, grant, valid := parseReplaySource(source)

	if !valid || (grant != "" && h.private == nil) || !httpx.ValidHTTPURL(pageURL) {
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
		input.Timestamp,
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

func (h handler) asset(w http.ResponseWriter, r *http.Request) {
	name := strings.TrimPrefix(chi.URLParam(r, "*"), "/")

	replaywebpage.ServeAsset(
		w,
		r,
		name,
	)
}

func replayPageURL(source, pageURL, capturedAt string) *url.URL {
	values := url.Values{}

	values.Set("source", source)
	values.Set("url", pageURL)

	if ts := replayTimestamp(capturedAt); ts != "" {
		values.Set("ts", ts)
	}

	return &url.URL{
		Path:     common.ReplayPath,
		RawQuery: values.Encode(),
	}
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

func parseReplaySource(source string) (archiveID, grant string, valid bool) {
	path, query, hasQuery := strings.Cut(source, "?")

	if !strings.HasPrefix(path, common.ArchivePathPrefix) || !strings.HasSuffix(path, common.WACZPathSuffix) {
		return "", "", false
	}

	archiveID = strings.TrimSuffix(strings.TrimPrefix(path, common.ArchivePathPrefix), common.WACZPathSuffix)

	if !httpx.ValidPathSegment(archiveID) {
		return "", "", false
	}

	values, err := url.ParseQuery(query)
	grant = values.Get(replayGrantParameter)

	if err != nil || (hasQuery && (len(values) != 1 || len(values[replayGrantParameter]) != 1 || grant == "")) {
		return "", "", false
	}

	return archiveID, grant, true
}
