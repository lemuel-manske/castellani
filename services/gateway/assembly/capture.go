package assembly

import (
	"context"
	"encoding/json"
	"errors"

	"github.com/lemuel-manske/castellani/services/gateway/application"
	"github.com/lemuel-manske/castellani/services/gateway/clients/capture"
)

type captureAdapter struct {
	client *capture.Client
}

func (a captureAdapter) StageBrowserAuth(
	ctx context.Context,
	key, seedURL string,
	session application.BrowserSession,
) (string, error) {
	reference, err := a.client.StageBrowserAuth(
		ctx,
		key,
		seedURL,
		session.Cookies,
	)

	if err != nil {
		return "", captureError(err)
	}

	return reference, nil
}

func (a captureAdapter) RefreshBrowserAuth(
	ctx context.Context,
	archiveID string,
	refresh application.BrowserAuthRefresh,
) error {
	if err := a.client.RefreshBrowserAuth(
		ctx,
		archiveID,
		refresh,
	); err != nil {
		return captureError(err)
	}

	return nil
}

func (a captureAdapter) GetAuthWait(
	ctx context.Context,
	archiveID string,
) (application.AuthWait, error) {
	result, err := a.client.GetAuthWait(ctx, archiveID)

	if err != nil {
		return application.AuthWait{}, captureError(err)
	}

	pages := make(
		[]application.AuthWaitPage,
		0,
		len(result.Pages),
	)

	for _, page := range result.Pages {
		pages = append(
			pages,
			application.AuthWaitPage{
				URL:        page.URL,
				ReasonCode: page.ReasonCode,
			},
		)
	}

	return application.AuthWait{
		ArchiveID:      result.ArchiveID,
		Status:         result.Status,
		AuthGeneration: result.AuthGeneration,
		SeedURL:        result.SeedURL,
		Pages:          pages,
		Choices:        result.Choices,
	}, nil
}

func (a captureAdapter) ContinueAuthWait(ctx context.Context, archiveID string) error {
	if err := a.client.ContinueAuthWait(ctx, archiveID); err != nil {
		return captureError(err)
	}

	return nil
}

func (a captureAdapter) ListPages(
	ctx context.Context,
	archiveID string,
	page application.Pagination,
) (application.Pages, error) {
	raw, err := a.client.ListPages(
		ctx,
		archiveID,
		capture.Pagination{
			Limit:  page.Limit,
			Cursor: page.Cursor,
		},
	)

	if err != nil {
		return application.Pages{}, captureError(err)
	}

	var pages application.Pages

	if err := json.Unmarshal(raw, &pages); err != nil {
		return application.Pages{}, application.ErrInvalidUpstream
	}

	return pages, nil
}

func (a captureAdapter) GetSnapshot(ctx context.Context, archiveID, snapshotID string) (application.Snapshot, error) {
	result, err := a.client.GetSnapshot(
		ctx,
		archiveID,
		snapshotID,
	)

	if err != nil {
		return application.Snapshot{}, captureError(err)
	}

	return application.Snapshot{
		ArchiveID:   result.ArchiveID,
		SnapshotID:  result.SnapshotID,
		URL:         result.URL,
		FinalURL:    result.FinalURL,
		CapturedAt:  result.CapturedAt,
		ContentType: result.ContentType,
	}, nil
}

func (a captureAdapter) GetWACZ(
	ctx context.Context,
	archiveID string,
	options application.WACZOptions,
) (application.WACZ, error) {
	result, err := a.client.GetWACZ(
		ctx,
		archiveID,
		capture.WACZOptions{
			MetadataOnly: options.MetadataOnly,
			Range:        options.Range,
			IfRange:      options.IfRange,
		},
	)

	if err != nil {
		return application.WACZ{}, captureError(err)
	}

	return application.WACZ{
		Body:          result.Body,
		Partial:       result.Partial,
		AcceptRanges:  result.AcceptRanges,
		ContentRange:  result.ContentRange,
		ETag:          result.ETag,
		LastModified:  result.LastModified,
		ContentLength: result.ContentLength,
	}, nil
}

func captureError(err error) error {
	var failure *capture.Failure
	switch {
	case errors.Is(err, capture.ErrInvalidResponse):
		return application.ErrInvalidUpstream
	case errors.Is(err, capture.ErrUnavailable):
		return errUnavailable(err)
	case errors.As(err, &failure):
		return &application.DependencyFailure{
			Status:       failure.Status,
			Type:         failure.Type,
			Title:        failure.Title,
			Detail:       failure.Detail,
			ContentRange: failure.ContentRange,
		}
	default:
		return errUnavailable(err)
	}
}
