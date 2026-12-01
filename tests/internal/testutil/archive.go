package testutil

import (
	"fmt"
	"io"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/lemuel-manske/castellani/tests/internal/contracts"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

const (
	archiveTimeout            = 90 * time.Second
	archivePollInterval       = 500 * time.Millisecond
	archiveUnavailableTimeout = 10 * time.Second
	maxArchiveDiagnosticBody  = 512
)

type StatusProgression struct {
	Observed         []string
	Ordered          bool
	CaptureIncreased bool
	Final            contracts.ArchiveStatus
}

func WaitForArchiveTerminalState(
	t *testing.T,
	url string,
) contracts.ArchiveStatus {
	t.Helper()

	var status contracts.ArchiveStatus
	var lastResponse Result
	var lastResponseError error
	var unavailableSince time.Time
	var statusEndpointUnavailable bool
	var pollCount int

	reachedTerminalState := assert.Eventually(
		t,
		func() bool {
			response, err := getArchiveStatus(url)

			pollCount++
			lastResponse = response
			lastResponseError = err

			if err != nil || response.Status != http.StatusOK {
				if unavailableSince.IsZero() {
					unavailableSince = time.Now()
				}

				if time.Since(unavailableSince) >= archiveUnavailableTimeout {
					statusEndpointUnavailable = true

					return true
				}

				return false
			}

			unavailableSince = time.Time{}
			status = Decode[contracts.ArchiveStatus](t, response)

			switch status.Status {
			case "COMPLETED", "COMPLETED_WITH_ERRORS", "FAILED":
				return true
			default:
				if pollCount%20 == 0 {
					t.Logf(
						"archive still %s after %d polls: %+v; last response: %s",
						status.Status,
						pollCount,
						status,
						archiveResponseDiagnostic(lastResponse, lastResponseError),
					)
				}

				return false
			}
		},
		archiveTimeout,
		archivePollInterval,
	)

	if !reachedTerminalState {
		require.FailNowf(
			t,
			"archive did not reach a terminal state",
			"%s; last response: %s",
			status,
			archiveResponseDiagnostic(lastResponse, lastResponseError),
		)
	}

	if statusEndpointUnavailable {
		require.FailNow(
			t,
			"archive status endpoint became unavailable",
			"URL: %s; last response: %s",
			url,
			archiveResponseDiagnostic(lastResponse, lastResponseError),
		)
	}

	return status
}

func WaitForArchiveStatus(
	t *testing.T,
	url string,
	expected string,
) contracts.ArchiveStatus {
	t.Helper()

	var status contracts.ArchiveStatus

	require.Eventually(
		t,
		func() bool {
			response := Get(t, url)

			if response.Status != http.StatusOK {
				return false
			}

			status = Decode[contracts.ArchiveStatus](t, response)

			return status.Status == expected
		},
		archiveTimeout,
		100*time.Millisecond,
		"archive did not reach %s",
		expected,
	)

	return status
}

func WaitForArchiveSearchProgress(
	t *testing.T,
	url string,
	status string,
	indexed int,
	expected int,
) contracts.ArchiveStatus {
	t.Helper()

	var archive contracts.ArchiveStatus

	require.Eventually(
		t,
		func() bool {
			response := Get(t, url)

			if response.Status != http.StatusOK {
				return false
			}

			archive = Decode[contracts.ArchiveStatus](t, response)

			return archive.Search.Status == status &&
				archive.Search.Indexed == indexed &&
				archive.Search.Expected == expected
		},
		archiveTimeout,
		500*time.Millisecond,
		"archive search did not reach %s with indexed=%d expected=%d",
		status,
		indexed,
		expected,
	)

	return archive
}

func WaitForArchiveSearchIndexed(
	t *testing.T,
	url string,
	indexed int,
	expected int,
) contracts.ArchiveStatus {
	t.Helper()

	var archive contracts.ArchiveStatus

	require.Eventually(
		t,
		func() bool {
			response := Get(t, url)

			if response.Status != http.StatusOK {
				return false
			}

			archive = Decode[contracts.ArchiveStatus](t, response)

			return archive.Search.Indexed == indexed &&
				archive.Search.Expected == expected &&
				archive.Search.Status != "PENDING"
		},
		archiveTimeout,
		500*time.Millisecond,
		"archive search did not report indexed=%d expected=%d",
		indexed,
		expected,
	)

	return archive
}

func WaitForArchiveStatusProgression(
	t *testing.T,
	url string,
) StatusProgression {
	t.Helper()

	statusRanks := map[string]int{
		"ACCEPTED":     0,
		"RUNNING":      1,
		"FINALIZING":   2,
		"COMPENSATING": 2,
		"COMPLETED":    3,
	}

	progression := StatusProgression{
		Observed:         []string{"ACCEPTED"},
		Ordered:          true,
		CaptureIncreased: true,
	}

	var lastCaptured int

	require.Eventually(
		t,
		func() bool {
			response := Get(t, url)

			if response.Status != http.StatusOK {
				return false
			}

			status := Decode[contracts.ArchiveStatus](t, response)

			if status.Capture.Captured < lastCaptured {
				progression.CaptureIncreased = false
			}

			lastCaptured = status.Capture.Captured

			lastObserved := progression.Observed[len(progression.Observed)-1]

			if lastObserved != status.Status {
				progression.Observed = append(progression.Observed, status.Status)
			}

			switch status.Status {
			case "COMPLETED", "COMPLETED_WITH_ERRORS", "FAILED", "COMPENSATED":
				progression.Final = status

				return true
			default:
				return false
			}
		},
		archiveTimeout,
		100*time.Millisecond,
		"archive did not reach a terminal state",
	)

	for index := 1; index < len(progression.Observed); index++ {
		if statusRanks[progression.Observed[index-1]] > statusRanks[progression.Observed[index]] {
			progression.Ordered = false
		}
	}

	return progression
}

func RequireCapturedPageURLs(
	t *testing.T,
	pages []contracts.PageOutcome,
	expected []string,
) {
	t.Helper()

	actual := make(
		[]string,
		0,
		len(pages),
	)

	for _, page := range pages {
		actual = append(actual, page.URL)
	}

	require.ElementsMatch(
		t,
		expected,
		actual,
	)
}

func RequireDistinctCapturedPages(
	t *testing.T,
	pages []contracts.PageOutcome,
) {
	t.Helper()

	seenURLs := make(map[string]bool)
	seenSnapshotIDs := make(map[string]bool)

	for _, page := range pages {
		require.False(
			t,
			seenURLs[page.URL],
			"duplicate page URL: %s",
			page.URL,
		)

		require.Equal(
			t,
			"CAPTURED",
			page.Status,
		)

		require.False(
			t,
			seenSnapshotIDs[page.SnapshotID],
		)

		seenURLs[page.URL] = true
		seenSnapshotIDs[page.SnapshotID] = true
	}
}

func getArchiveStatus(url string) (Result, error) {
	request, err := http.NewRequest(
		http.MethodGet,
		url,
		nil,
	)

	if err != nil {
		return Result{}, err
	}

	response, err := client.Do(request)

	if err != nil {
		return Result{}, err
	}

	defer response.Body.Close()

	body, err := io.ReadAll(response.Body)

	if err != nil {
		return Result{
			Status: response.StatusCode,
		}, err
	}

	return Result{
		Status: response.StatusCode,
		Header: response.Header.Clone(),
		Body:   string(body),
	}, nil
}

func archiveResponseDiagnostic(response Result, responseErr error) string {
	if responseErr != nil {
		return fmt.Sprintf("request error: %v", responseErr)
	}

	body := strings.TrimSpace(response.Body)

	if len(body) > maxArchiveDiagnosticBody {
		body = body[:maxArchiveDiagnosticBody] + "..."
	}

	return fmt.Sprintf(
		"HTTP %d: %s",
		response.Status,
		body,
	)
}
