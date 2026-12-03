package assembly

import (
	"context"
	"encoding/json"
	"errors"

	"github.com/lemuel-manske/castellani/services/gateway/application"
	"github.com/lemuel-manske/castellani/services/gateway/clients/coordinator"
)

type coordinatorAdapter struct {
	client *coordinator.Client
}

func (a coordinatorAdapter) CreateArchive(
	ctx context.Context,
	key string,
	raw []byte,
) (application.ArchiveAccepted, error) {
	result, err := a.client.CreateArchive(
		ctx,
		key,
		raw,
	)

	if err != nil {
		return application.ArchiveAccepted{}, coordinatorError(err)
	}

	return application.ArchiveAccepted{
		ArchiveID: result.ArchiveID,
		Status:    result.Status,
		StatusURL: result.StatusURL,
	}, nil
}

func (a coordinatorAdapter) AbortArchive(ctx context.Context, id string) error {
	err := a.client.AbortArchive(ctx, id)

	if err != nil {
		return coordinatorError(err)
	}

	return nil
}

func (a coordinatorAdapter) GetArchive(ctx context.Context, id string) (application.ArchiveStatus, error) {
	raw, err := a.client.GetArchive(ctx, id)

	if err != nil {
		return application.ArchiveStatus{}, coordinatorError(err)
	}

	var status application.ArchiveStatus

	if err := json.Unmarshal(raw, &status); err != nil {
		return application.ArchiveStatus{}, application.ErrInvalidUpstream
	}

	return status, nil
}

func coordinatorError(err error) error {
	var failure *coordinator.Failure
	switch {
	case errors.Is(err, coordinator.ErrInvalidResponse):
		return application.ErrInvalidUpstream
	case errors.As(err, &failure):
		return &application.DependencyFailure{
			Status: failure.Status,
			Type:   failure.Type,
			Title:  failure.Title,
			Detail: failure.Detail,
		}
	default:
		return errUnavailable(err)
	}
}
