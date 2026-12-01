package infra

import (
	"context"
	"fmt"
	"sync"
	"testing"
	"time"

	"github.com/stretchr/testify/require"
)

const (
	restartTimeout     = readinessTimeout
	serviceStopTimeout = 10 * time.Second
)

var restartMu sync.Mutex

// RestartService restarts a resolved service in place and waits for it to become healthy again.
func (e TestEnv) RestartService(t *testing.T, service Service) {
	t.Helper()

	e.WithServiceStopped(
		t,
		service,
		func() {},
	)
}

// WithContainerStopped stops one container, runs during, and restores it afterwards.
func (TestEnv) WithContainerStopped(
	t *testing.T,
	container Container,
	during func(),
) {
	t.Helper()

	restartMu.Lock()
	defer restartMu.Unlock()

	stopCtx, stopCancel := context.WithTimeout(context.Background(), restartTimeout)
	defer stopCancel()

	require.NoError(
		t,
		container.Stop(stopCtx, serviceStopTimeout),
		"stop %s container",
		container.service,
	)

	defer func() {
		startCtx, startCancel := context.WithTimeout(context.Background(), restartTimeout)
		defer startCancel()

		require.NoError(
			t,
			container.Start(startCtx),
			"start %s container",
			container.service,
		)
		require.NoError(
			t,
			waitForContainerHealthy(startCtx, container),
			"wait for %s container",
			container.service,
		)
	}()

	during()
}

// WithServiceStopped stops a service, runs during, and restores the service afterwards.
func (TestEnv) WithServiceStopped(
	t *testing.T,
	service Service,
	during func(),
) {
	t.Helper()

	restartMu.Lock()
	defer restartMu.Unlock()

	stopCtx, stopCancel := context.WithTimeout(context.Background(), restartTimeout)
	defer stopCancel()

	require.NoError(
		t,
		stopService(stopCtx, service),
		"stop %s",
		service.name,
	)

	defer func() {
		startCtx, startCancel := context.WithTimeout(context.Background(), restartTimeout)
		defer startCancel()

		require.NoError(
			t,
			startService(startCtx, service),
			"start %s",
			service.name,
		)
	}()

	during()
}

func waitForContainerHealthy(ctx context.Context, container Container) error {
	ticker := time.NewTicker(readinessInterval)
	defer ticker.Stop()

	var lastErr error

	for {
		status, err := container.HealthStatus(ctx)
		if err == nil && status == containerHealthy {
			return nil
		}

		lastErr = err
		if err == nil {
			lastErr = fmt.Errorf("container is %s", status)
		}

		select {
		case <-ctx.Done():
			return fmt.Errorf(
				"wait for %s container: %w; last error: %v",
				container.service,
				ctx.Err(),
				lastErr,
			)
		case <-ticker.C:
		}
	}
}

func stopService(ctx context.Context, service Service) error {
	containers, err := listServiceContainers(ctx, service.name)

	if err != nil {
		return fmt.Errorf(
			"resolve %s for stop: %w",
			service.name,
			err,
		)
	}

	if len(containers) == 0 {
		return fmt.Errorf("no %s containers found for stop", service.name)
	}

	for _, container := range containers {
		if err := container.Stop(ctx, serviceStopTimeout); err != nil {
			return fmt.Errorf(
				"stop %s: %w",
				service.name,
				err,
			)
		}
	}

	return nil
}

func startService(ctx context.Context, service Service) error {
	containers, err := listServiceContainers(ctx, service.name)

	if err != nil {
		return fmt.Errorf(
			"resolve %s for start: %w",
			service.name,
			err,
		)
	}

	if len(containers) == 0 {
		return fmt.Errorf("no %s containers found for start", service.name)
	}

	for _, container := range containers {
		if err = container.Start(ctx); err != nil {
			return fmt.Errorf(
				"start %s: %w",
				service.name,
				err,
			)
		}
	}

	restarted, err := newService(
		ctx,
		stack,
		service.name,
		string(service.port),
		service.healthPath,
		service.username,
		service.password,
	)

	if err != nil {
		return fmt.Errorf(
			"resolve %s after restart: %w",
			service.name,
			err,
		)
	}

	if restarted.baseURL != service.baseURL {
		return fmt.Errorf(
			"restart changed the published URL for %s: %s -> %s",
			service.name,
			service.baseURL,
			restarted.baseURL,
		)
	}

	return waitForHealthy(ctx, service)
}
