package application

import "context"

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
	raw []byte,
) (ArchiveAccepted, error) {
	if a.coordinator == nil {
		return ArchiveAccepted{}, ErrDependencyUnavailable
	}

	return a.coordinator.CreateArchive(
		ctx,
		key,
		raw,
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
