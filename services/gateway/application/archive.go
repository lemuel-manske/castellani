package application

import (
	"context"
	"encoding/json"
	"net/http"
)

const (
	archiveDecisionPublish = "PUBLISH"
	archiveReplayReady     = "READY"
)

var publishedArchiveStatuses = map[string]bool{
	"COMPLETED":             true,
	"COMPLETED_WITH_ERRORS": true,
}

func (a Application) CreateArchive(
	ctx context.Context,
	key string,
	request ArchiveRequest,
) (ArchiveAccepted, error) {
	if a.coordinator == nil {
		return ArchiveAccepted{}, ErrDependencyUnavailable
	}

	var reference string

	if request.BrowserSession != nil {
		var err error

		reference, err = a.stageBrowserAuth(
			ctx,
			key,
			request,
		)

		if err != nil {
			return ArchiveAccepted{}, err
		}
	}

	request.BrowserSession = nil

	body, err := json.Marshal(struct {
		ArchiveRequest
		AuthImportID string `json:"authImportId,omitempty"`
	}{request, reference})

	if err != nil {
		return ArchiveAccepted{}, err
	}

	return a.coordinator.CreateArchive(
		ctx,
		key,
		body,
	)
}

func (a Application) RefreshBrowserAuth(
	ctx context.Context,
	archiveID string,
	refresh BrowserAuthRefresh,
) error {
	capture, err := a.browserAuthCapture()

	if err != nil {
		return err
	}

	return capture.RefreshBrowserAuth(
		ctx,
		archiveID,
		refresh,
	)
}

func (a Application) AbortArchive(ctx context.Context, id string) error {
	if a.coordinator == nil {
		return ErrDependencyUnavailable
	}

	return a.coordinator.AbortArchive(ctx, id)
}

func (a Application) GetArchive(ctx context.Context, id string) (ArchiveStatus, error) {
	if a.coordinator == nil {
		return ArchiveStatus{}, ErrDependencyUnavailable
	}

	return a.coordinator.GetArchive(ctx, id)
}

func (a Application) RequirePublishedArchive(ctx context.Context, id string) error {
	status, err := a.GetArchive(ctx, id)

	if err != nil {
		return err
	}

	isPublished := status.Decision != nil && *status.Decision == archiveDecisionPublish &&
		status.Replay.Status == archiveReplayReady &&
		publishedArchiveStatuses[status.Status]

	if !isPublished {
		return ErrArchiveNotPublished
	}

	return nil
}

func (a Application) stageBrowserAuth(
	ctx context.Context,
	key string,
	request ArchiveRequest,
) (string, error) {
	capture, err := a.browserAuthCapture()

	if err != nil {
		return "", err
	}

	if len(request.AllowedOrigins) != 0 {
		return "", invalidBrowserAuth("Authenticated crawls are limited to the seed origin.")
	}

	return capture.StageBrowserAuth(
		ctx,
		key,
		request.SeedURL,
		*request.BrowserSession,
	)
}

func (a Application) browserAuthCapture() (BrowserAuthCapture, error) {
	if !a.browserAuthEnabled {
		return nil, &DependencyFailure{
			Status: http.StatusForbidden,
			Title:  "Browser Authentication Unavailable",
			Detail: "Browser authentication requires a private Gateway deployment.",
		}
	}

	capture, available := a.capture.(BrowserAuthCapture)

	if !available {
		return nil, ErrDependencyUnavailable
	}

	return capture, nil
}

func invalidBrowserAuth(detail string) *DependencyFailure {
	return &DependencyFailure{
		Status: http.StatusBadRequest,
		Title:  "Invalid Browser Session",
		Detail: detail,
	}
}
