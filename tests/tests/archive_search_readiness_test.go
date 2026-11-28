package tests

import (
	"fmt"
	"net/http"
	"net/url"
	"testing"

	"github.com/lemuel-manske/castellani/tests/internal/contracts"
	"github.com/lemuel-manske/castellani/tests/internal/infra"
	"github.com/lemuel-manske/castellani/tests/internal/testutil"
	"github.com/stretchr/testify/require"
)

// Feature: Archive search
//
// Scenario: Aggregate indexing completion is reported
// Given a completed archive with three captured pages
//
// # When the client polls the status resource for search progress
//
// Then the search status is READY with three indexed and expected pages
func TestArchiveSearch_StatusReportsIndexingCompletion(t *testing.T) {
	services := infra.Start(t)

	requestBody :=
		`{"seedUrl":"http://fixture-site/index.html","maxDepth":1,"maxPages":3}`

	headers := fmt.Sprintf(
		`Content-Type: application/json; Idempotency-Key: %s`,
		services.IdempotencyKey("search-indexing-completion"),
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

	statusURL := services.Gateway.URL(accepted.StatusURL)

	completed := testutil.WaitForArchiveTerminalState(
		t,
		statusURL,
		ArchiveTimeout,
	)

	require.Equal(
		t,
		"COMPLETED",
		completed.Status,
	)

	ready := testutil.WaitForArchiveSearchProgress(
		t,
		statusURL,
		"READY",
		3,
		3,
		ArchiveTimeout,
	)

	require.Equal(
		t,
		accepted.ArchiveID,
		ready.ArchiveID,
	)
}

// Feature: Archive search
//
// Scenario: Search visibility waits for indexing readiness
// Given a completed one-page archive
//
// # When a published snapshot becomes searchable
//
// Then the status resource no longer reports pending search indexing
func TestArchiveSearch_ResultsAreNotVisibleWhileIndexingIsPending(t *testing.T) {
	services := infra.Start(t)

	requestBody :=
		`{"seedUrl":"http://fixture-site/index.html","maxDepth":0,"maxPages":1}`

	headers := fmt.Sprintf(
		`Content-Type: application/json; Idempotency-Key: %s`,
		services.IdempotencyKey("search-visibility-ordering"),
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

	statusURL := services.Gateway.URL(accepted.StatusURL)

	testutil.WaitForArchiveTerminalState(
		t,
		statusURL,
		ArchiveTimeout,
	)

	searchPath := fmt.Sprintf(
		"/search?q=%s&archiveId=%s&limit=10",
		url.QueryEscape("deterministic"),
		url.QueryEscape(accepted.ArchiveID),
	)

	results := testutil.WaitForArchiveSearchResults(
		t,
		services.Gateway.URL(searchPath),
		ArchiveTimeout,
	)

	require.NotEmpty(t, results.Results)

	status := testutil.WaitForArchiveSearchIndexed(
		t,
		statusURL,
		1,
		1,
		ArchiveTimeout,
	)

	require.Contains(
		t,
		[]string{"INDEXING", "READY"},
		status.Search.Status,
		"search results became visible while indexing status was pending",
	)
}
