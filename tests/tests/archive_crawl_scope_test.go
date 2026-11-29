package tests

import (
	"fmt"
	"net/http"
	"testing"

	"github.com/lemuel-manske/castellani/tests/internal/contracts"
	"github.com/lemuel-manske/castellani/tests/internal/infra"
	"github.com/lemuel-manske/castellani/tests/internal/testutil"
	"github.com/stretchr/testify/require"
)

// Feature: Crawl scope
//
// Scenario: A crawl stays within its requested origins
// Given a website that links to an origin outside the requested scope
//
// # When a client archives it without allowing additional origins
//
// Then only pages in the seed origin are captured
func TestArchive_CrawlScope_ExcludesUnlistedOrigins(t *testing.T) {
	services := infra.Start(t)

	requestBody :=
		`{"seedUrl":"http://fixture-site/index.html","maxDepth":1,"maxPages":10}`

	headers := fmt.Sprintf(
		`Content-Type: application/json; Idempotency-Key: %s`,
		services.IdempotencyKey("crawl-scope-excludes"),
	)

	response := testutil.Post(
		t,
		services.Gateway.URL("/archives"),
		requestBody,
		headers,
	)

	require.Equal(
		t,
		http.StatusAccepted,
		response.Status,
	)

	accepted := testutil.Decode[contracts.ArchiveAccepted](t, response)

	status := testutil.WaitForArchiveTerminalState(
		t,
		services.Gateway.URL(accepted.StatusURL),
		ArchiveTimeout,
	)

	require.Equal(
		t,
		"COMPLETED",
		status.Status,
	)

	require.Equal(
		t,
		3,
		status.Capture.Captured,
	)

	getURL := fmt.Sprintf("/archives/%s/pages?limit=10", accepted.ArchiveID)

	pagesResponse := testutil.Get(
		t,
		services.Gateway.URL(getURL),
	)

	require.Equal(
		t,
		http.StatusOK,
		pagesResponse.Status,
	)

	pages := testutil.Decode[contracts.ArchivePages](t, pagesResponse)

	testutil.RequireCapturedPageURLs(
		t,
		pages.Items,
		[]string{
			"http://fixture-site/index.html",
			"http://fixture-site/about.html",
			"http://fixture-site/docs.html",
		},
	)
}

// Scenario: A crawl follows an explicitly allowed origin
// Given a website that links to another origin
//
// # When a client allows that origin in the archive request
//
// Then pages from both origins are captured
func TestArchive_CrawlScope_AllowsConfiguredOrigins(t *testing.T) {
	services := infra.Start(t)

	requestBody :=
		`{"seedUrl":"http://fixture-site/index.html","maxDepth":1,"maxPages":10,"allowedOrigins":["http://fixture-offsite"]}`

	headers := fmt.Sprintf(
		`Content-Type: application/json; Idempotency-Key: %s`,
		services.IdempotencyKey("crawl-scope-allows"),
	)

	response := testutil.Post(
		t,
		services.Gateway.URL("/archives"),
		requestBody,
		headers,
	)

	require.Equal(
		t,
		http.StatusAccepted,
		response.Status,
	)

	accepted := testutil.Decode[contracts.ArchiveAccepted](t, response)

	status := testutil.WaitForArchiveTerminalState(
		t,
		services.Gateway.URL(accepted.StatusURL),
		ArchiveTimeout,
	)

	require.Equal(
		t,
		"COMPLETED",
		status.Status,
	)

	require.Equal(
		t,
		4,
		status.Capture.Captured,
	)

	getURL := fmt.Sprintf("/archives/%s/pages?limit=10", accepted.ArchiveID)

	pagesResponse := testutil.Get(
		t,
		services.Gateway.URL(getURL),
	)

	require.Equal(
		t,
		http.StatusOK,
		pagesResponse.Status,
	)

	pages := testutil.Decode[contracts.ArchivePages](t, pagesResponse)

	testutil.RequireCapturedPageURLs(
		t,
		pages.Items,
		[]string{
			"http://fixture-site/index.html",
			"http://fixture-site/about.html",
			"http://fixture-site/docs.html",
			"http://fixture-offsite/index.html",
		},
	)
}

// Feature: Crawl depth
//
// Scenario: A crawl does not follow links beyond its depth limit
// Given a website with navigational links
//
// # When a client archives it with zero permitted depth
//
// Then only the seed page is captured
func TestArchive_CrawlDepth_StopsAtSeed(t *testing.T) {
	services := infra.Start(t)

	requestBody :=
		`{"seedUrl":"http://fixture-site/index.html","maxDepth":0,"maxPages":10}`

	headers := fmt.Sprintf(
		`Content-Type: application/json; Idempotency-Key: %s`,
		services.IdempotencyKey("crawl-depth-seed"),
	)

	response := testutil.Post(
		t,
		services.Gateway.URL("/archives"),
		requestBody,
		headers,
	)

	require.Equal(
		t,
		http.StatusAccepted,
		response.Status,
	)

	accepted := testutil.Decode[contracts.ArchiveAccepted](t, response)

	status := testutil.WaitForArchiveTerminalState(
		t,
		services.Gateway.URL(accepted.StatusURL),
		ArchiveTimeout,
	)

	require.Equal(
		t,
		"COMPLETED",
		status.Status,
	)

	require.Equal(
		t,
		1,
		status.Capture.Captured,
	)

	getURL := fmt.Sprintf("/archives/%s/pages?limit=10", accepted.ArchiveID)

	pagesResponse := testutil.Get(
		t,
		services.Gateway.URL(getURL),
	)

	require.Equal(
		t,
		http.StatusOK,
		pagesResponse.Status,
	)

	pages := testutil.Decode[contracts.ArchivePages](t, pagesResponse)

	testutil.RequireCapturedPageURLs(
		t,
		pages.Items,
		[]string{"http://fixture-site/index.html"},
	)
}
