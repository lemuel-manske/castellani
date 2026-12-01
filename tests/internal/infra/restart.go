package infra

import (
	"context"
	"sync"
	"testing"
	"time"

	"github.com/lemuel-manske/castellani/tests/internal/infra/docker"
	"github.com/lemuel-manske/castellani/tests/internal/infra/service"
	"github.com/stretchr/testify/require"
)

const (
	restartTimeout     = readinessTimeout
	serviceStopTimeout = 10 * time.Second
)

var restartMu sync.Mutex

// RestartService restarts a resolved service in place and waits for it to become healthy again.
func (e TestEnv) RestartService(t *testing.T, service service.Service) {
	t.Helper()

	restartCtx, cancel := context.WithTimeout(context.Background(), restartTimeout)
	defer cancel()

	require.NoError(
		t,
		service.Restart(restartCtx),
		"restart %s",
		service.Name(),
	)
}

// WithContainerStopped stops one container, runs during, and restores it afterwards.
func (TestEnv) WithContainerStopped(
	t *testing.T,
	container docker.Container,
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
		container.ServiceName(),
	)

	defer func() {
		startCtx, startCancel := context.WithTimeout(context.Background(), restartTimeout)
		defer startCancel()

		require.NoError(
			t,
			container.Start(startCtx),
			"start %s container",
			container.ServiceName(),
		)
		require.NoError(
			t,
			container.WaitForHealthy(startCtx, readinessInterval),
			"wait for %s container",
			container.ServiceName(),
		)
	}()

	during()
}

// WithServiceStopped stops a service, runs during, and restores the service afterwards.
func (TestEnv) WithServiceStopped(
	t *testing.T,
	service service.Service,
	during func(),
) {
	t.Helper()

	restartMu.Lock()
	defer restartMu.Unlock()

	stopCtx, stopCancel := context.WithTimeout(context.Background(), restartTimeout)
	defer stopCancel()

	require.NoError(
		t,
		service.Stop(stopCtx),
		"stop %s",
		service.Name(),
	)

	defer func() {
		startCtx, startCancel := context.WithTimeout(context.Background(), restartTimeout)
		defer startCancel()

		require.NoError(
			t,
			service.Start(startCtx),
			"start %s",
			service.Name(),
		)
	}()

	during()
}
