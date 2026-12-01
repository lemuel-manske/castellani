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

// Feature: Archive lifecycle
//
// Scenario: Recovering after one capture worker container fails
// Given an archive with work assigned to competing capture workers
//
// # When one capture worker container is stopped and restarted
//
// Then the archive completes
// And each logical page is committed once
func TestArchive_CaptureWorkerRestart_RecoversRun(t *testing.T) {
	services := infra.Start(t)

	require.Len(
		t,
		services.CaptureWorkers,
		3,
	)

	requestBody :=
		`{"seedUrl":"http://fixture-site/index.html","maxDepth":1,"maxPages":3}`

	headers := fmt.Sprintf(
		`Content-Type: application/json; Idempotency-Key: %s`,
		services.IdempotencyKey("capture-worker-restart"),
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

	services.WithContainerStopped(
		t,
		services.CaptureWorkers[0],
		func() {},
	)

	status := testutil.WaitForArchiveTerminalState(
		t,
		services.Gateway.URL(accepted.StatusURL),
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
	require.Zero(t, status.Capture.Failed)

	getURL := services.Gateway.URL(
		fmt.Sprintf("/archives/%s/pages?limit=10", accepted.ArchiveID),
	)

	pages := testutil.Decode[contracts.ArchivePages](
		t,
		testutil.Get(
			t,
			getURL,
		),
	)

	require.Len(
		t,
		pages.Items,
		3,
	)

	testutil.RequireDistinctCapturedPages(t, pages.Items)
}
