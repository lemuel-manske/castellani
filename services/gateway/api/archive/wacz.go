package archiveapi

import (
	"io"
	"net/http"
	"strings"

	"github.com/lemuel-manske/castellani/libs/httpx"
	"github.com/lemuel-manske/castellani/services/gateway/api/params"
	"github.com/lemuel-manske/castellani/services/gateway/api/response"
	"github.com/lemuel-manske/castellani/services/gateway/api/transport"
	"github.com/lemuel-manske/castellani/services/gateway/application"
	"github.com/lemuel-manske/castellani/services/gateway/common"
)

const maxRangeHeaderBytes = 256

type waczInput struct {
	params.ArchivePath
	Range   string `header:"Range" doc:"Standard HTTP bytes range; only one range is supported."`
	IfRange string `header:"If-Range"`
}

func (h handler) registerWACZ(api *transport.API) {
	transport.Register(
		api,
		transport.Endpoint{
			Method:  http.MethodGet,
			Path:    common.WACZPath,
			ID:      "getArchiveWacz",
			Tag:     "Archives",
			Status:  http.StatusOK,
			Summary: "Stream an immutable published WACZ with range support",
			Responses: map[int]transport.Response{
				http.StatusOK: waczResponse(
					"Entire published WACZ",
					httpx.WACZMediaType,
					false,
				),
				http.StatusPartialContent: waczResponse(
					"Requested byte range",
					httpx.WACZMediaType,
					true,
				),
				http.StatusRequestedRangeNotSatisfiable: {
					Description: "The requested range is outside the published WACZ",
					MediaType:   httpx.MediaTypeProblem,
					Headers: map[string]transport.Header{
						"Content-Range": {},
					},
				},
			},
			Problems: []int{400, 404, 502, 503},
		},
		transport.HTTP(h.deliver),
	)

	transport.Register(
		api,
		transport.Endpoint{
			Method:  http.MethodHead,
			Path:    common.WACZPath,
			ID:      "headArchiveWacz",
			Tag:     "Archives",
			Status:  http.StatusOK,
			Summary: "Read published WACZ metadata without bytes",
			Responses: map[int]transport.Response{
				http.StatusOK: waczResponse(
					"Metadata for entire published WACZ",
					"",
					false,
				),
				http.StatusPartialContent: waczResponse(
					"Metadata for requested byte range",
					"",
					true,
				),
			},
			Problems: []int{400, 404, 502, 503},
		},
		transport.HTTP(h.deliver),
	)
}

func (h handler) deliver(
	w http.ResponseWriter,
	r *http.Request,
	input *waczInput,
) {
	id := input.ArchiveID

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

	if err := h.app.RequirePublishedArchive(r.Context(), id); err != nil {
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

	rangeHeader, ifRange := input.Range, input.IfRange

	if len(rangeHeader) > maxRangeHeaderBytes ||
		strings.ContainsAny(rangeHeader, "\r\n,") ||
		len(ifRange) > maxRangeHeaderBytes ||
		strings.ContainsAny(ifRange, "\r\n") {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-range",
			"Invalid Range",
			"Only one valid byte range is supported.",
		))

		return
	}

	options := application.WACZOptions{
		MetadataOnly: r.Method == http.MethodHead,
		Range:        rangeHeader,
		IfRange:      ifRange,
	}

	result, err := h.app.GetWACZ(
		r.Context(),
		id,
		options,
	)

	if err != nil {
		response.WriteDependencyError(
			w,
			r,
			err,
			"Capture",
			"Capture returned unexpected WACZ metadata.",
		)

		return
	}

	defer result.Body.Close()

	for name, value := range map[string]string{
		"Accept-Ranges":  result.AcceptRanges,
		"Content-Range":  result.ContentRange,
		"ETag":           result.ETag,
		"Last-Modified":  result.LastModified,
		"Content-Length": result.ContentLength,
	} {
		if value != "" {
			w.Header().Set(name, value)
		}
	}

	w.Header().Set(httpx.HeaderContentType, httpx.WACZMediaType)
	w.Header().Set("Cache-Control", "private, no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")

	status := http.StatusOK

	if result.Partial {
		status = http.StatusPartialContent
	}

	w.WriteHeader(status)

	if options.MetadataOnly {
		return
	}

	_, _ = io.Copy(w, result.Body)
}

func waczResponse(description, mediaType string, partial bool) transport.Response {
	headers := map[string]transport.Header{
		"Accept-Ranges": {
			Value: "bytes",
		},
		"Content-Length": {
			Integer: true,
		},
		"ETag":          {},
		"Last-Modified": {},
	}

	if partial {
		headers["Content-Range"] = transport.Header{}
	}

	return transport.Response{
		Description: description,
		MediaType:   mediaType,
		Headers:     headers,
	}
}
