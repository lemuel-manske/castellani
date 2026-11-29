package testutil

import (
	"fmt"
	"net/http"
	"testing"
	"time"

	"github.com/lemuel-manske/castellani/tests/internal/contracts"
	"github.com/stretchr/testify/require"
)

type lastArchiveResponse struct {
	HTTPStatus int
	Body       string
	Status     contracts.ArchiveStatus
}

func (last *lastArchiveResponse) String() string {
	return fmt.Sprintf(
		"http=%d status=%+v body=%s",
		last.HTTPStatus,
		last.Status,
		last.Body,
	)
}

type StatusProgression struct {
	Observed         []string
	Ordered          bool
	CaptureIncreased bool
	Final            contracts.ArchiveStatus
}

func WaitForArchiveTerminalState(
	t *testing.T,
	url string,
	timeout time.Duration,
) contracts.ArchiveStatus {
	t.Helper()

	var status contracts.ArchiveStatus

	last := &lastArchiveResponse{}

	require.Eventually(
		t,
		func() bool {
			response := Get(
				t,
				url,
			)

			last.HTTPStatus = response.Status
			last.Body = response.Body

			if response.Status != http.StatusOK {
				return false
			}

			status = Decode[contracts.ArchiveStatus](t, response)
			last.Status = status

			switch status.Status {
			case "COMPLETED", "COMPLETED_WITH_ERRORS", "FAILED":
				return true
			default:
				return false
			}
		},
		timeout,
		500*time.Millisecond,
		"archive did not reach a terminal state: %s",
		last,
	)

	return status
}

func WaitForArchiveStatus(
	t *testing.T,
	url string,
	expected string,
	timeout time.Duration,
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
		timeout,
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
	timeout time.Duration,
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
		timeout,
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
	timeout time.Duration,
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
		timeout,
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
	timeout time.Duration,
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
		timeout,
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
