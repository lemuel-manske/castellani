package main

import (
	"encoding/base64"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"

	"github.com/lemuel-manske/castellani/libs/replaywebpage"
	"github.com/lemuel-manske/castellani/services/gateway/internal/testutil"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

func TestGateway_GetArchiveReturnsCoordinatorStatus(t *testing.T) {
	status := `{
		"archiveId": "archive-1",
		"status": "COMPLETED",
		"decision": "PUBLISH",
		"replay": {"status": "READY"}
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(testutil.OK(status)),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/archives/archive-1",
	)

	assert.JSONEq(
		t,
		status,
		response.Body,
	)
}

func TestGateway_GetArchiveMergesAuthWaitIntoActiveStatus(t *testing.T) {
	status := `{
		"archiveId": "archive-1",
		"status": "ACCEPTED",
		"decision": "NONE",
		"capture": {"captured": 1, "failed": 0, "pending": 1},
		"replay": {"status": "NOT_READY"},
		"search": {"status": "PENDING", "indexed": 0, "expected": 0}
	}`

	authWait := `{
		"archiveId": "archive-1",
		"status": "WAITING_FOR_AUTH",
		"authGeneration": 1,
		"seedUrl": "https://example.org/",
		"pages": [{"url": "https://example.org/private", "reasonCode": "auth_rejected"}],
		"choices": ["RENEW", "CONTINUE"]
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(testutil.OK(status)),
		testutil.Capture(testutil.OK(authWait)),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/archives/archive-1",
	)

	assert.Equal(
		t,
		http.StatusOK,
		response.Status,
	)
	assert.JSONEq(
		t,
		`{
			"archiveId": "archive-1",
			"status": "WAITING_FOR_AUTH",
			"decision": "NONE",
			"capture": {"captured": 1, "failed": 0, "pending": 1},
			"replay": {"status": "NOT_READY"},
			"search": {"status": "PENDING", "indexed": 0, "expected": 0},
			"authWait": {
				"archiveId": "archive-1",
				"status": "WAITING_FOR_AUTH",
				"authGeneration": 1,
				"seedUrl": "https://example.org/",
				"pages": [{"url": "https://example.org/private", "reasonCode": "auth_rejected"}],
				"choices": ["RENEW", "CONTINUE"]
			}
		}`,
		response.Body,
	)
	require.Len(
		t,
		upstreams.Capture.Requests(),
		1,
	)
	assert.Equal(
		t,
		http.MethodGet,
		upstreams.Capture.Requests()[0].Method,
	)
	assert.Equal(
		t,
		"/archives/archive-1/auth",
		upstreams.Capture.Requests()[0].Path,
	)
}

func TestGateway_GetArchiveAuthWaitReturnsCapturePayload(t *testing.T) {
	authWait := `{
		"archiveId": "archive-1",
		"status": "WAITING_FOR_AUTH",
		"authGeneration": 2,
		"seedUrl": "https://example.org/",
		"pages": [{"url": "https://example.org/private", "reasonCode": "auth_rejected"}],
		"choices": ["RENEW", "CONTINUE"]
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Capture(testutil.OK(authWait)),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/archives/archive-1/auth",
	)

	assert.Equal(
		t,
		http.StatusOK,
		response.Status,
	)
	assert.JSONEq(
		t,
		authWait,
		response.Body,
	)
	require.Len(
		t,
		upstreams.Capture.Requests(),
		1,
	)
	assert.Equal(
		t,
		http.MethodGet,
		upstreams.Capture.Requests()[0].Method,
	)
	assert.Equal(
		t,
		"/archives/archive-1/auth",
		upstreams.Capture.Requests()[0].Path,
	)
}

func TestGateway_GetArchiveLeavesCompletedStatusUnchanged(t *testing.T) {
	status := `{
		"archiveId": "archive-1",
		"status": "COMPLETED",
		"decision": "PUBLISH",
		"replay": {"status": "READY"}
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(testutil.OK(status)),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/archives/archive-1",
	)

	assert.JSONEq(
		t,
		status,
		response.Body,
	)
	assert.Empty(t, upstreams.Capture.Requests())
}

func TestGateway_ContinueAuthWaitCallsCapture(t *testing.T) {
	upstreams := testutil.StartUpstreams(
		t,
		testutil.Capture(testutil.Response{
			Status: http.StatusNoContent,
		}),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Post(
		t,
		gateway,
		"/archives/archive-1/auth/continue",
		"",
		nil,
	)

	assert.Equal(
		t,
		http.StatusNoContent,
		response.Status,
	)
	require.Len(
		t,
		upstreams.Capture.Requests(),
		1,
	)
	assert.Equal(
		t,
		http.MethodPost,
		upstreams.Capture.Requests()[0].Method,
	)
	assert.Equal(
		t,
		"/archives/archive-1/auth/continue",
		upstreams.Capture.Requests()[0].Path,
	)
}

func TestGateway_GetArchiveRejectsInvalidUpstreamResponse(t *testing.T) {
	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(testutil.OK(`not json`)),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/archives/archive-1",
	)

	assert.JSONEq(
		t,
		`{
			"type": "urn:distributed-web-archive:problem:invalid-upstream",
			"title": "Invalid Upstream Response",
			"status": 502,
			"detail": "Coordinator returned an unexpected response.",
			"instance": "/archives/archive-1"
		}`,
		response.Body,
	)
}

func TestGateway_PagesRejectsUnpublishedArchive(t *testing.T) {
	status := `{
		"archiveId": "archive-1",
		"status": "COMPLETED",
		"decision": "REJECT",
		"replay": {"status": "READY"}
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(testutil.OK(status)),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/archives/archive-1/pages",
	)

	assert.Equal(
		t,
		http.StatusNotFound,
		response.Status,
	)
	assert.Empty(t, upstreams.Capture.Requests())
}

func TestGateway_PagesReturnsCapturePages(t *testing.T) {
	status := `{
		"archiveId": "archive-1",
		"status": "COMPLETED",
		"decision": "PUBLISH",
		"replay": {"status": "READY"}
	}`
	pages := `{
		"items": [{
			"url": "https://example.org/",
			"status": "CAPTURED",
			"snapshotId": "snapshot-1",
			"capturedAt": "2026-12-02T10:00:00Z",
			"outcomeCode": "PARTIAL_CAPTURE",
			"missingResources": ["https://example.org/missing.css"]
		}],
		"nextCursor": "cursor-2"
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(testutil.OK(status)),
		testutil.Capture(testutil.OK(pages)),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/archives/archive-1/pages",
	)

	assert.JSONEq(
		t,
		pages,
		response.Body,
	)
}

func TestGateway_SearchReturnsResults(t *testing.T) {
	results := `{
		"results": [{
			"archiveId": "archive-1",
			"snapshotId": "snapshot-1",
			"url": "https://example.org/",
			"capturedAt": "2026-12-02T10:00:00Z",
			"title": "",
			"snippet": "",
			"score": 0
		}],
		"nextCursor": "cursor-2"
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Search(testutil.OK(results)),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/search?q=example&limit=2",
	)

	assert.JSONEq(
		t,
		results,
		response.Body,
	)
}

func TestGateway_CreateArchiveRejectsMissingIdempotencyKey(t *testing.T) {
	upstreams := testutil.StartUpstreams(t)
	gateway := startGateway(t, upstreams)

	response := testutil.Post(
		t,
		gateway,
		"/archives",
		`{"seedUrl":"https://example.com"}`,
		nil,
	)

	assert.JSONEq(
		t,
		`{
			"type": "urn:distributed-web-archive:problem:idempotency-key",
			"title": "Invalid Idempotency Key",
			"status": 400,
			"detail": "Idempotency-Key must be 8 to 200 characters without surrounding whitespace.",
			"instance": "/archives"
		}`,
		response.Body,
	)
}

func TestGateway_GetArchiveForwardsCoordinatorProblem(t *testing.T) {
	problem := `{
		"type": "urn:distributed-web-archive:problem:archive-not-found",
		"title": "Archive Not Found",
		"status": 404,
		"detail": "Archive does not exist.",
		"instance": "/archives/missing"
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(
			testutil.Response{
				Status: http.StatusNotFound,
				Body:   problem,
			},
		),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/archives/missing",
	)

	assert.JSONEq(
		t,
		problem,
		response.Body,
	)
}

func TestGateway_GetWACZForwardsPartialContent(t *testing.T) {
	status := `{
		"archiveId": "archive-1",
		"status": "COMPLETED",
		"decision": "PUBLISH",
		"replay": {"status": "READY"}
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(testutil.OK(status)),
		testutil.Capture(
			testutil.Response{
				Status: http.StatusPartialContent,
				Headers: map[string]string{
					"Content-Type":  "application/wacz",
					"Content-Range": "bytes 0-9/100",
					"Accept-Ranges": "bytes",
					"ETag":          `"wacz-1"`,
				},
				Body: "wacz-chunk",
			},
		),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Send(
		t,
		http.MethodGet,
		gateway,
		"/archives/archive-1/wacz",
		"",
		map[string]string{
			"Range": "bytes=0-9",
		},
	)

	assert.Equal(
		t,
		http.StatusPartialContent,
		response.Status,
	)
	assert.Equal(
		t,
		"bytes 0-9/100",
		response.Header.Get("Content-Range"),
	)
	assert.Equal(
		t,
		"wacz-chunk",
		response.Body,
	)
}

func TestGateway_CreateArchiveForwardsIdempotencyKeyAndArchiveOptions(t *testing.T) {
	accepted := `{
		"archiveId": "archive-1",
		"status": "ACCEPTED",
		"statusUrl": "/archives/archive-1"
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(
			testutil.Response{
				Status: http.StatusAccepted,
				Body:   accepted,
			},
		),
	)
	gateway := startGateway(t, upstreams)
	body := `{"seedUrl": "https://example.com", "maxDepth": 1, "maxPages": 10}`

	response := testutil.Post(
		t,
		gateway,
		"/archives",
		body,
		map[string]string{
			"Content-Type":    "Application/JSON; charset=utf-8",
			"Idempotency-Key": "archive-key-1",
		},
	)

	assert.Equal(
		t,
		http.StatusAccepted,
		response.Status,
	)
	assert.Equal(
		t,
		"archive-key-1",
		upstreams.Coordinator.Requests()[0].Headers.Get("Idempotency-Key"),
	)
	assert.JSONEq(
		t,
		body,
		upstreams.Coordinator.Requests()[0].Body,
	)
}

func TestGateway_AbortArchiveForwardsToCoordinator(t *testing.T) {
	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(
			testutil.Response{
				Status: http.StatusNoContent,
			},
		),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Post(
		t,
		gateway,
		"/archives/archive-1/abort",
		"",
		nil,
	)

	assert.Equal(
		t,
		http.StatusNoContent,
		response.Status,
	)
	require.Len(
		t,
		upstreams.Coordinator.Requests(),
		1,
	)
	assert.Equal(
		t,
		http.MethodPost,
		upstreams.Coordinator.Requests()[0].Method,
	)
	assert.Equal(
		t,
		"/archives/archive-1/abort",
		upstreams.Coordinator.Requests()[0].Path,
	)
}

func TestGateway_AbortArchiveForwardsCoordinatorProblem(t *testing.T) {
	problem := `{
		"type": "urn:distributed-web-archive:problem:archive-not-abortable",
		"title": "Archive Not Abortable",
		"status": 409,
		"detail": "A publication decision was already recorded for this archive.",
		"instance": "/archives/archive-1/abort"
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(
			testutil.Response{
				Status: http.StatusConflict,
				Body:   problem,
			},
		),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Post(
		t,
		gateway,
		"/archives/archive-1/abort",
		"",
		nil,
	)

	assert.Equal(
		t,
		http.StatusConflict,
		response.Status,
	)
	assert.JSONEq(
		t,
		problem,
		response.Body,
	)
}

func TestGateway_GetArchiveReportsUpstreamTimeout(t *testing.T) {
	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(
			testutil.Response{
				Body:  `{"archiveId":"archive-1"}`,
				Delay: 1500 * time.Millisecond,
			},
		),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/archives/archive-1",
	)

	assert.JSONEq(
		t,
		`{
			"type": "urn:distributed-web-archive:problem:coordinator-unavailable",
			"title": "Coordinator Unavailable",
			"status": 503,
			"detail": "Archive status is temporarily unavailable.",
			"instance": "/archives/archive-1"
		}`,
		response.Body,
	)
}

func TestGateway_GetSnapshotReturnsSnapshot(t *testing.T) {
	status := `{
		"archiveId": "archive-1",
		"status": "COMPLETED",
		"decision": "PUBLISH",
		"replay": {"status": "READY"}
	}`
	snapshot := `{
		"archiveId": "archive-1",
		"snapshotId": "snapshot-1",
		"url": "https://example.com",
		"finalUrl": "https://example.com/",
		"capturedAt": "2026-01-01T00:00:00Z",
		"contentType": "text/html"
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(testutil.OK(status)),
		testutil.Capture(testutil.OK(snapshot)),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/archives/archive-1/snapshots/snapshot-1",
	)

	assert.JSONEq(
		t,
		snapshot,
		response.Body,
	)
}

func TestGateway_PagesForwardsCaptureProblem(t *testing.T) {
	status := `{
		"archiveId": "archive-1",
		"status": "COMPLETED",
		"decision": "PUBLISH",
		"replay": {"status": "READY"}
	}`
	problem := `{
		"type": "urn:distributed-web-archive:problem:page-limit-exceeded",
		"title": "Page Limit Exceeded",
		"status": 422,
		"detail": "Too many pages requested.",
		"instance": "/archives/archive-1/pages"
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(testutil.OK(status)),
		testutil.Capture(
			testutil.Response{
				Status: http.StatusUnprocessableEntity,
				Body:   problem,
			},
		),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/archives/archive-1/pages",
	)

	assert.JSONEq(
		t,
		problem,
		response.Body,
	)
}

func TestGateway_SearchRejectsRepeatedParameter(t *testing.T) {
	upstreams := testutil.StartUpstreams(t)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/search?q=one&q=two",
	)

	assert.JSONEq(
		t,
		`{
			"type": "urn:distributed-web-archive:problem:invalid-search",
			"title": "Invalid Search",
			"status": 400,
			"detail": "unknown or repeated search parameter",
			"instance": "/search"
		}`,
		response.Body,
	)
	assert.Empty(t, upstreams.Search.Requests())
}

func TestGateway_HeadWACZReturnsMetadataWithoutBody(t *testing.T) {
	status := `{
		"archiveId": "archive-1",
		"status": "COMPLETED",
		"decision": "PUBLISH",
		"replay": {"status": "READY"}
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(testutil.OK(status)),
		testutil.Capture(
			testutil.Response{
				Status: http.StatusOK,
				Headers: map[string]string{
					"Content-Type":  "application/wacz",
					"Accept-Ranges": "bytes",
					"ETag":          `"wacz-1"`,
				},
			},
		),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Head(
		t,
		gateway,
		"/archives/archive-1/wacz",
		nil,
	)

	assert.Equal(
		t,
		http.StatusOK,
		response.Status,
	)
	assert.Equal(
		t,
		"application/wacz",
		response.Header.Get("Content-Type"),
	)
	assert.Equal(
		t,
		"bytes",
		response.Header.Get("Accept-Ranges"),
	)
	assert.Equal(
		t,
		`"wacz-1"`,
		response.Header.Get("ETag"),
	)
	assert.Empty(t, response.Body)
}

func TestGateway_GetWACZRejectsMultipleRanges(t *testing.T) {
	status := `{
		"archiveId": "archive-1",
		"status": "COMPLETED",
		"decision": "PUBLISH",
		"replay": {"status": "READY"}
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(testutil.OK(status)),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Send(
		t,
		http.MethodGet,
		gateway,
		"/archives/archive-1/wacz",
		"",
		map[string]string{
			"Range": "bytes=0-1,3-4",
		},
	)

	assert.Equal(
		t,
		http.StatusBadRequest,
		response.Status,
	)
	assert.JSONEq(
		t,
		`{
			"type": "urn:distributed-web-archive:problem:invalid-range",
			"title": "Invalid Range",
			"status": 400,
			"detail": "Only one valid byte range is supported.",
			"instance": "/archives/archive-1/wacz"
		}`,
		response.Body,
	)
	assert.Empty(t, upstreams.Capture.Requests())
}

func TestGateway_GetWACZForwardsUnsatisfiedRange(t *testing.T) {
	status := `{
		"archiveId": "archive-1",
		"status": "COMPLETED",
		"decision": "PUBLISH",
		"replay": {"status": "READY"}
	}`
	problem := `{
		"type": "urn:distributed-web-archive:problem:range-not-satisfiable",
		"title": "Range Not Satisfiable",
		"status": 416,
		"detail": "The requested range is outside the archive."
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(testutil.OK(status)),
		testutil.Capture(
			testutil.Response{
				Status: http.StatusRequestedRangeNotSatisfiable,
				Headers: map[string]string{
					"Content-Range": "bytes */100",
				},
				Body: problem,
			},
		),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Send(
		t,
		http.MethodGet,
		gateway,
		"/archives/archive-1/wacz",
		"",
		map[string]string{
			"Range": "bytes=200-300",
		},
	)

	assert.Equal(
		t,
		http.StatusRequestedRangeNotSatisfiable,
		response.Status,
	)
	assert.Equal(
		t,
		"bytes */100",
		response.Header.Get("Content-Range"),
	)
	assert.JSONEq(
		t,
		`{
			"type": "urn:distributed-web-archive:problem:range-not-satisfiable",
			"title": "Range Not Satisfiable",
			"status": 416,
			"detail": "The requested range is outside the archive.",
			"instance": "/archives/archive-1/wacz"
		}`,
		response.Body,
	)

	requests := upstreams.Capture.Requests()
	require.Len(
		t,
		requests,
		1,
	)
	assert.Equal(
		t,
		"bytes=200-300",
		requests[0].Headers.Get("Range"),
	)
}

func TestGateway_CreateArchiveSetsStatusURL(t *testing.T) {
	accepted := `{
		"archiveId": "archive-1",
		"status": "ACCEPTED",
		"statusUrl": "upstream-status"
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(
			testutil.Response{
				Status: http.StatusAccepted,
				Body:   accepted,
			},
		),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Post(
		t,
		gateway,
		"/archives",
		`{"seedUrl":"https://example.com"}`,
		map[string]string{
			"Content-Type":    "application/json",
			"Idempotency-Key": "archive-key-1",
		},
	)

	assert.Equal(
		t,
		http.StatusAccepted,
		response.Status,
	)
	assert.Equal(
		t,
		"/archives/archive-1",
		response.Header.Get("Location"),
	)
	assert.JSONEq(
		t,
		`{
			"archiveId": "archive-1",
			"status": "ACCEPTED",
			"statusUrl": "/archives/archive-1"
		}`,
		response.Body,
	)
}

func TestGateway_SearchForwardsUpstreamProblem(t *testing.T) {
	problem := `{
		"type": "urn:distributed-web-archive:problem:search-unavailable",
		"title": "Search Unavailable",
		"status": 503,
		"detail": "Search index is rebuilding."
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Search(
			testutil.Response{
				Status: http.StatusServiceUnavailable,
				Body:   problem,
			},
		),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/search?q=example",
	)

	assert.Equal(
		t,
		http.StatusServiceUnavailable,
		response.Status,
	)
	assert.JSONEq(
		t,
		`{
			"type": "urn:distributed-web-archive:problem:search-unavailable",
			"title": "Search Unavailable",
			"status": 503,
			"detail": "Search index is rebuilding.",
			"instance": "/search"
		}`,
		response.Body,
	)
}

func TestGateway_PagesRejectsInvalidPagination(t *testing.T) {
	status := `{
		"archiveId": "archive-1",
		"status": "COMPLETED",
		"decision": "PUBLISH",
		"replay": {"status": "READY"}
	}`

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(testutil.OK(status)),
	)
	gateway := startGateway(t, upstreams)

	response := testutil.Get(
		t,
		gateway,
		"/archives/archive-1/pages?limit=many",
	)

	assert.Equal(
		t,
		http.StatusBadRequest,
		response.Status,
	)
	assert.JSONEq(
		t,
		`{
			"type": "urn:distributed-web-archive:problem:invalid-pagination",
			"title": "Invalid Pagination",
			"status": 400,
			"detail": "limit must be an integer",
			"instance": "/archives/archive-1/pages"
		}`,
		response.Body,
	)
	assert.Empty(t, upstreams.Capture.Requests())
}

func TestGateway_RemovedTheInteractiveLoginEndpoint(t *testing.T) {
	gateway := startGateway(t, testutil.StartUpstreams(t))

	response := testutil.Post(
		t,
		gateway,
		"/sessions",
		"",
		nil,
	)

	assert.Equal(
		t,
		http.StatusNotFound,
		response.Status,
	)
}

func TestGateway_RejectsNullBrowserSession(t *testing.T) {
	upstreams := testutil.StartUpstreams(t)

	gateway := startGatewayWithPassword(
		t,
		upstreams,
		"test-private-password",
	)

	response := testutil.Post(
		t,
		gateway,
		"/archives",
		`{
			"seedUrl": "https://example.org/private",
			"maxDepth": 1,
			"maxPages": 2,
			"browserSession": null
		}`,
		privateHeaders(),
	)

	assert.Equal(
		t,
		http.StatusBadRequest,
		response.Status,
	)
	assert.Empty(t, upstreams.Coordinator.Requests())
}

func TestGateway_RequiresPrivateAccessForBrowserAuthAndArchives(t *testing.T) {
	upstreams := testutil.StartUpstreams(t)

	public := startGateway(t, upstreams)
	private := startGatewayWithPassword(
		t,
		upstreams,
		"test-private-password",
	)

	response := testutil.Post(
		t,
		public,
		"/archives",
		`{
			"seedUrl": "https://example.org/private",
			"maxDepth": 1,
			"maxPages": 2,
			"browserSession": {
				"cookies": []
			}
		}`,
		privateHeaders(),
	)

	assert.Equal(
		t,
		http.StatusForbidden,
		response.Status,
	)
	assert.Empty(t, upstreams.Capture.Requests())

	for _, path := range []string{"/archives/archive-1/wacz", "/search?query=secret", "/replay"} {
		assert.Equal(
			t,
			http.StatusUnauthorized,
			testutil.Get(
				t,
				private,
				path,
			).Status,
			path,
		)
	}
}

func TestGateway_RefreshesCookiesThroughCapture(t *testing.T) {
	upstreams := testutil.StartUpstreams(
		t,
		testutil.Capture(testutil.Response{
			Status: http.StatusNoContent,
		}),
	)

	gateway := startGatewayWithPassword(
		t,
		upstreams,
		"test-private-password",
	)

	body := `{
		"authGeneration": 1,
		"cookies": [{
			"name": "auth",
			"value": "replacement",
			"domain": "example.org",
			"path": "/",
			"secure": true,
			"httpOnly": true,
			"sameSite": "lax"
		}]
	}`

	response := testutil.Put(
		t,
		gateway,
		"/archives/archive-1/auth",
		body,
		privateHeaders(),
	)

	assert.Equal(
		t,
		http.StatusNoContent,
		response.Status,
	)
	assert.Empty(t, upstreams.Coordinator.Requests())

	requests := upstreams.Capture.Requests()
	require.Len(
		t,
		requests,
		1,
	)
	assert.Equal(
		t,
		"/internal/browser-auth/archive-1",
		requests[0].Path,
	)
	assert.JSONEq(
		t,
		body,
		requests[0].Body,
	)
}

func TestGateway_AdmitsAnAuthenticatedCrawlWithoutForwardingCookiesToCoordinator(t *testing.T) {
	reference := strings.Repeat("a", 64)

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Capture(
			testutil.OK(`{
				"authImportId": "`+reference+`"
			}`),
		),
		testutil.Coordinator(testutil.Response{
			Status: http.StatusAccepted,
			Body: `{
				"archiveId": "archive-1",
				"status": "ACCEPTED",
				"statusUrl": "/archives/archive-1"
			}`,
		}),
	)

	gateway := startGatewayWithPassword(
		t,
		upstreams,
		"test-private-password",
	)

	body := `{
		"seedUrl": "https://example.org/private",
		"maxDepth": 1,
		"maxPages": 2,
		"browserSession": {
			"cookies": [{
				"name": "auth",
				"value": "test-cookie",
				"domain": "example.org",
				"path": "/",
				"secure": true,
				"httpOnly": true,
				"sameSite": "lax"
			}]
		}
	}`

	response := testutil.Post(
		t,
		gateway,
		"/archives",
		body,
		privateHeaders(),
	)

	assert.Equal(
		t,
		http.StatusAccepted,
		response.Status,
	)

	capture := upstreams.Capture.Requests()
	require.Len(
		t,
		capture,
		1,
	)
	assert.Equal(
		t,
		"/internal/browser-auth/imports",
		capture[0].Path,
	)
	assert.Equal(
		t,
		"Bearer test-private-password",
		capture[0].Headers.Get("Authorization"),
	)
	assert.JSONEq(
		t,
		`{
			"idempotencyKey": "request-key",
			"seedUrl": "https://example.org/private",
			"cookies": [{
				"name": "auth",
				"value": "test-cookie",
				"domain": "example.org",
				"path": "/",
				"secure": true,
				"httpOnly": true,
				"sameSite": "lax"
			}]
		}`,
		capture[0].Body,
	)

	coordinator := upstreams.Coordinator.Requests()
	require.Len(
		t,
		coordinator,
		1,
	)
	assert.JSONEq(
		t,
		`{
			"seedUrl": "https://example.org/private",
			"maxDepth": 1,
			"maxPages": 2,
			"normalizerVersion": "v1",
			"authImportId": "`+reference+`"
		}`,
		coordinator[0].Body,
	)
}

func TestGateway_GetWACZPreservesRangeContentLengthAndBytes(t *testing.T) {
	status := `{
		"archiveId": "archive-1",
		"status": "COMPLETED",
		"decision": "PUBLISH",
		"replay": {"status": "READY"}
	}`

	const body = "PK\x03\x04"

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(testutil.OK(status)),
		testutil.Capture(
			testutil.Response{
				Status: http.StatusPartialContent,
				Headers: map[string]string{
					"Content-Type":   "application/wacz",
					"Content-Length": "4",
					"Content-Range":  "bytes 0-3/128",
					"Accept-Ranges":  "bytes",
					"ETag":           `"wacz-1"`,
				},
				Body: body,
			},
		),
	)

	gateway := startGateway(t, upstreams)

	response := testutil.Send(
		t,
		http.MethodGet,
		gateway,
		"/archives/archive-1/wacz",
		"",
		map[string]string{
			"Range": "bytes=0-3",
		},
	)

	assert.Equal(
		t,
		http.StatusPartialContent,
		response.Status,
	)
	assert.Equal(
		t,
		"4",
		response.Header.Get("Content-Length"),
	)
	assert.Equal(
		t,
		"bytes 0-3/128",
		response.Header.Get("Content-Range"),
	)
	assert.Equal(
		t,
		"application/wacz",
		response.Header.Get("Content-Type"),
	)
	assert.Equal(
		t,
		body,
		response.Body,
	)

	requests := upstreams.Capture.Requests()
	require.Len(
		t,
		requests,
		1,
	)
	assert.Equal(
		t,
		"bytes=0-3",
		requests[0].Headers.Get("Range"),
	)
}

func TestGateway_ReplaysOnlyTheGrantedPrivateArchiveOnTheReplayOrigin(t *testing.T) {
	status := testutil.OK(`{
		"archiveId": "archive-1",
		"status": "COMPLETED",
		"decision": "PUBLISH",
		"replay": {
			"status": "READY"
		}
	}`)

	upstreams := testutil.StartUpstreams(
		t,
		testutil.Coordinator(status, status),
		testutil.Capture(
			testutil.OK(`{
				"archiveId": "archive-1",
				"snapshotId": "snapshot-1",
				"url": "https://example.org/private"
			}`),
			testutil.Response{
				Status: http.StatusPartialContent,
				Body:   "selected-bytes",
				Headers: map[string]string{
					"Content-Type":  "application/wacz",
					"Content-Range": "bytes 0-13/100",
				},
			},
		),
	)

	gateway := NewGatewayServer(
		Config{
			coordinatorURL:  upstreams.Coordinator.URL,
			captureURL:      upstreams.Capture.URL,
			searchURL:       upstreams.Search.URL,
			upstreamTimeout: time.Second,
			privatePassword: "test-private-password",
			replayOrigin: &url.URL{
				Scheme: "https",
				Host:   "replay.example.org",
			},
		},
		testutil.Logger(),
	).http.Handler

	snapshot := httptest.NewRequest(
		http.MethodGet,
		"https://gateway.example.org/archives/archive-1/snapshots/snapshot-1/replay",
		nil,
	)
	snapshot.SetBasicAuth("castellani", "test-private-password")

	redirect := httptest.NewRecorder()
	gateway.ServeHTTP(redirect, snapshot)

	assert.Equal(
		t,
		http.StatusFound,
		redirect.Code,
	)

	location, err := url.Parse(redirect.Header().Get("Location"))
	require.NoError(t, err)
	assert.Equal(
		t,
		"replay.example.org",
		location.Host,
	)

	source := location.Query().Get("source")
	require.NotEmpty(t, source)

	expected, err := replaywebpage.RenderPage(
		source,
		"https://example.org/private",
		"",
	)
	require.NoError(t, err)

	page := httptest.NewRecorder()
	gateway.ServeHTTP(
		page,
		httptest.NewRequest(
			http.MethodGet,
			location.String(),
			nil,
		),
	)

	assert.Equal(
		t,
		string(expected),
		page.Body.String(),
	)
	assert.Equal(
		t,
		"no-referrer",
		page.Header().Get("Referrer-Policy"),
	)

	for _, path := range []string{
		"/archives/archive-1/wacz",
		strings.Replace(
			source,
			"archive-1",
			"archive-2",
			1,
		),
		"/search?q=private",
	} {
		request := httptest.NewRequest(
			http.MethodGet,
			"https://replay.example.org"+path,
			nil,
		)
		request.SetBasicAuth("castellani", "test-private-password")

		denied := httptest.NewRecorder()
		gateway.ServeHTTP(denied, request)

		assert.Equal(
			t,
			http.StatusNotFound,
			denied.Code,
			path,
		)
	}

	read := httptest.NewRequest(
		http.MethodGet,
		"https://replay.example.org"+source,
		nil,
	)
	read.Header.Set("Range", "bytes=0-13")

	packageBytes := httptest.NewRecorder()
	gateway.ServeHTTP(packageBytes, read)

	assert.Equal(
		t,
		http.StatusPartialContent,
		packageBytes.Code,
	)
	assert.Equal(
		t,
		"selected-bytes",
		packageBytes.Body.String(),
	)
}

func privateHeaders() map[string]string {
	return map[string]string{
		"Authorization":   "Basic " + base64.StdEncoding.EncodeToString([]byte("castellani:test-private-password")),
		"Content-Type":    "application/json",
		"Idempotency-Key": "request-key",
	}
}
