package application

import "context"

func (a Application) GetAuthWait(
	ctx context.Context,
	archiveID string,
) (AuthWait, error) {
	if a.capture == nil {
		return AuthWait{}, ErrDependencyUnavailable
	}

	return a.capture.GetAuthWait(ctx, archiveID)
}

func (a Application) ContinueAuthWait(
	ctx context.Context,
	archiveID string,
) error {
	if a.capture == nil {
		return ErrDependencyUnavailable
	}

	return a.capture.ContinueAuthWait(ctx, archiveID)
}

func (a Application) ListPages(
	ctx context.Context,
	archiveID string,
	pagination Pagination,
) (Pages, error) {
	if a.capture == nil {
		return Pages{}, ErrDependencyUnavailable
	}

	return a.capture.ListPages(
		ctx,
		archiveID,
		pagination,
	)
}

func (a Application) GetSnapshot(ctx context.Context, archiveID, snapshotID string) (Snapshot, error) {
	if a.capture == nil {
		return Snapshot{}, ErrDependencyUnavailable
	}

	return a.capture.GetSnapshot(
		ctx,
		archiveID,
		snapshotID,
	)
}

func (a Application) GetWACZ(
	ctx context.Context,
	archiveID string,
	options WACZOptions,
) (WACZ, error) {
	if a.capture == nil {
		return WACZ{}, ErrDependencyUnavailable
	}

	return a.capture.GetWACZ(
		ctx,
		archiveID,
		options,
	)
}
