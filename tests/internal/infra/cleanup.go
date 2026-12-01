package infra

import (
	"context"

	"github.com/lemuel-manske/castellani/tests/internal/infra/archive"
)

func cleanupTestArchives(
	ctx context.Context,
	dependencies Dependencies,
	runID string,
) error {
	return archive.Cleanup(
		ctx,
		archive.Config{
			MiniStackURL:  dependencies.MiniStack.BaseURL(),
			OpenSearchURL: dependencies.OpenSearch.BaseURL(),
		},
		runID,
	)
}
