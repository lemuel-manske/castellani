package infra

import (
	"context"
	"errors"
	"sync"
	"time"

	"github.com/lemuel-manske/castellani/tests/internal/infra/service"
)

const (
	readinessTimeout  = 120 * time.Second
	readinessInterval = 500 * time.Millisecond
)

func waitForAllHealthy(ctx context.Context, services ...service.Service) error {
	var (
		group sync.WaitGroup
		errs  = make(chan error, len(services))
	)

	for _, service := range services {
		group.Go(func() {
			if err := service.WaitForHealthy(ctx); err != nil {
				errs <- err
			}
		})
	}

	group.Wait()
	close(errs)

	var failures []error
	for err := range errs {
		failures = append(failures, err)
	}

	return errors.Join(failures...)
}
