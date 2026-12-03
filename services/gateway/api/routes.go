package api

import (
	"net/http"
	"net/url"
	"strconv"
	"strings"

	"github.com/danielgtaylor/huma/v2"
	"github.com/go-chi/chi/v5"
	"github.com/lemuel-manske/castellani/libs/httpx"
	archiveapi "github.com/lemuel-manske/castellani/services/gateway/api/archive"
	replayapi "github.com/lemuel-manske/castellani/services/gateway/api/replay"
	sessionapi "github.com/lemuel-manske/castellani/services/gateway/api/session"
	"github.com/lemuel-manske/castellani/services/gateway/api/transport"
	"github.com/lemuel-manske/castellani/services/gateway/application"
	"github.com/lemuel-manske/castellani/services/gateway/common"
)

func registerHTTPRoutes(
	router chi.Router,
	spec *huma.OpenAPI,
	app application.Application,
	loginOrigin url.URL,
) {
	wacz := archiveapi.NewWACZHandler(app)
	replay := replayapi.NewHandler(app)
	browser := sessionapi.NewBrowserHandler(app, loginOrigin)

	router.Get(common.ReplayAssetsPath, replay.Asset)
	router.Get(common.SessionVNCPath, browser.ServeHTTP)

	mountHTTP(
		router,
		spec,
		replay.Snapshot,
		huma.Operation{
			Method:      http.MethodGet,
			Path:        common.SnapshotReplayPath,
			OperationID: "replaySnapshot",
			Tags:        []string{"Archives"},
			Summary:     "Resolve a committed snapshot to the self-hosted ReplayWeb.page view",
			Responses: map[string]*huma.Response{
				"302": {
					Description: "Redirect to the replay URL for the published snapshot",
					Headers: map[string]*huma.Header{
						httpx.HeaderLocation: {
							Description: "Replay page URL",
							Schema: &huma.Schema{
								Type: "string",
							},
						},
					},
				},
			},
		},
		400,
		404,
		502,
		503,
	)

	mountHTTP(
		router,
		spec,
		replay.Page,
		huma.Operation{
			Method:      http.MethodGet,
			Path:        common.ReplayPath,
			OperationID: "getReplayPage",
			Tags:        []string{"Archives"},
			Summary:     "Serve the self-hosted ReplayWeb.page embed",
			Parameters: []*huma.Param{
				{
					Name:     "source",
					In:       "query",
					Required: true,
					Schema: &huma.Schema{
						Type: "string",
					},
				},
				{
					Name:     "url",
					In:       "query",
					Required: true,
					Schema: &huma.Schema{
						Type:   "string",
						Format: "uri",
					},
				},
				{
					Name: "ts",
					In:   "query",
					Schema: &huma.Schema{
						Type: "string",
					},
				},
			},
			Responses: map[string]*huma.Response{
				"200": htmlResponse("ReplayWeb.page embed page"),
			},
		},
		400,
		500,
	)

	mountHTTP(
		router,
		spec,
		wacz.Get,
		huma.Operation{
			Method:      http.MethodGet,
			Path:        common.WACZPath,
			OperationID: "getArchiveWacz",
			Tags:        []string{"Archives"},
			Summary:     "Stream an immutable published WACZ with range support",
			Parameters:  rangeParameters(),
			Responses: map[string]*huma.Response{
				"200": waczResponse(http.StatusOK, false),
				"206": waczResponse(http.StatusPartialContent, false),
				"416": {
					Description: "The requested range is outside the published WACZ",
					Content: content(httpx.MediaTypeProblem, &huma.Schema{
						Ref: "#/components/schemas/Problem",
					}),
					Headers: map[string]*huma.Header{
						"Content-Range": {
							Schema: &huma.Schema{
								Type: "string",
							},
						},
					},
				},
			},
		},
		400,
		404,
		502,
		503,
	)

	mountHTTP(
		router,
		spec,
		wacz.Head,
		huma.Operation{
			Method:      http.MethodHead,
			Path:        common.WACZPath,
			OperationID: "headArchiveWacz",
			Tags:        []string{"Archives"},
			Summary:     "Read published WACZ metadata without bytes",
			Parameters:  rangeParameters(),
			Responses: map[string]*huma.Response{
				"200": waczResponse(http.StatusOK, true),
				"206": waczResponse(http.StatusPartialContent, true),
			},
		},
		400,
		404,
		502,
		503,
	)

	mountHTTP(
		router,
		spec,
		browser.ServeHTTP,
		huma.Operation{
			Method:      http.MethodGet,
			Path:        common.SessionBrowserPath,
			OperationID: "getSessionBrowser",
			Tags:        []string{"Sessions"},
			Responses: map[string]*huma.Response{
				"200": htmlResponse("Interactive browser UI for a live session"),
			},
		},
		400,
		404,
		409,
		502,
		503,
	)
}

func mountHTTP(
	router chi.Router,
	spec *huma.OpenAPI,
	handler http.HandlerFunc,
	op huma.Operation,
	problems ...int,
) {
	router.MethodFunc(
		op.Method,
		op.Path,
		handler,
	)

	for segment := range strings.SplitSeq(op.Path, "/") {
		if strings.HasPrefix(segment, "{") && strings.HasSuffix(segment, "}") {
			op.Parameters = append(op.Parameters, &huma.Param{
				Name:     segment[1 : len(segment)-1],
				In:       "path",
				Required: true,
				Schema: &huma.Schema{
					Type: "string",
				},
			})
		}
	}

	for _, status := range problems {
		result := &huma.Response{
			Ref: transport.ProblemRef,
		}

		if op.Method == http.MethodHead {
			result = &huma.Response{
				Description: http.StatusText(status),
			}
		}

		op.Responses[strconv.Itoa(status)] = result
	}

	spec.AddOperation(&op)
}

func rangeParameters() []*huma.Param {
	return []*huma.Param{
		{
			Name:        "Range",
			In:          "header",
			Description: "Standard HTTP bytes range; only one range is supported.",
			Schema: &huma.Schema{
				Type: "string",
			},
		},
		{
			Name: "If-Range",
			In:   "header",
			Schema: &huma.Schema{
				Type: "string",
			},
		},
	}
}

func htmlResponse(description string) *huma.Response {
	return &huma.Response{
		Description: description,
		Content: content("text/html", &huma.Schema{
			Type: "string",
		}),
	}
}

func waczResponse(status int, metadataOnly bool) *huma.Response {
	headers := map[string]*huma.Header{
		"Accept-Ranges": {
			Schema: &huma.Schema{
				Type: "string",
				Enum: []any{"bytes"},
			},
		},
		"Content-Length": {
			Schema: &huma.Schema{
				Type:    "integer",
				Minimum: pointer(0.0),
			},
		},
		"ETag": {
			Schema: &huma.Schema{
				Type: "string",
			},
		},
		"Last-Modified": {
			Schema: &huma.Schema{
				Type: "string",
			},
		},
	}
	description := "Entire published WACZ"

	if status == http.StatusPartialContent {
		description = "Requested byte range"
		headers["Content-Range"] = &huma.Header{
			Schema: &huma.Schema{
				Type: "string",
			},
		}
	}

	if metadataOnly {
		return &huma.Response{
			Description: "Metadata for " + strings.ToLower(description),
			Headers:     headers,
		}
	}

	return &huma.Response{
		Description: description,
		Headers:     headers,
		Content: content(httpx.WACZMediaType, &huma.Schema{
			Type:   "string",
			Format: "binary",
		}),
	}
}

func pointer[T any](value T) *T { return &value }
