// Package infra provides utilities for managing the infrastructure required for end-to-end tests.
package infra

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"testing"
	"time"

	infraCompose "github.com/lemuel-manske/castellani/tests/internal/infra/compose"
	infraDocker "github.com/lemuel-manske/castellani/tests/internal/infra/docker"
	infraService "github.com/lemuel-manske/castellani/tests/internal/infra/service"
	infraTerraform "github.com/lemuel-manske/castellani/tests/internal/infra/terraform"
	"github.com/stretchr/testify/require"
	"github.com/testcontainers/testcontainers-go/modules/compose"
)

const (
	stackStartupTimeout  = 5 * time.Minute
	stackShutdownTimeout = 60 * time.Second
)

type testStack struct {
	composeStack *compose.DockerCompose
	terraformDir string
}

// Start returns a test-scoped environment backed by a fresh Compose stack.
func Start(t *testing.T) TestEnv {
	t.Helper()

	stack := &testStack{}
	t.Cleanup(func() {
		if err := stack.stop(); err != nil {
			t.Errorf("stop e2e services: %v", err)
		}
	})

	dependencies, err := stack.start()
	require.NoError(
		t,
		err,
		"start e2e services",
	)

	return newTestEnv(t, dependencies)
}

func (s *testStack) start() (Dependencies, error) {
	ctx, cancel := context.WithTimeout(context.Background(), stackStartupTimeout)
	defer cancel()

	root, err := infraTerraform.RepositoryRoot()

	if err != nil {
		return Dependencies{}, err
	}

	s.terraformDir, err = infraTerraform.Prepare(root)

	if err != nil {
		return Dependencies{}, fmt.Errorf("prepare terraform: %w", err)
	}

	stackEnv, err := infraTerraform.Environment(s.terraformDir)

	if err != nil {
		return Dependencies{}, fmt.Errorf("configure e2e ports: %w", err)
	}

	currentStack, err := infraCompose.New(
		e2eProjectName,
		filepath.Join(root, "docker-compose.yaml"),
		filepath.Join(
			root,
			"tests",
			"compose.yaml",
		),
	)

	if err != nil {
		return Dependencies{}, err
	}

	// Keep the handle before starting Compose so cleanup also handles
	// failures partway through startup.
	s.composeStack = currentStack
	currentStack.WithEnv(stackEnv)

	if err = currentStack.Down(ctx, compose.RemoveVolumes(true)); err != nil {
		return Dependencies{}, fmt.Errorf("clear stale e2e stack: %w", err)
	}

	if err = currentStack.Up(ctx); err != nil {
		return Dependencies{}, fmt.Errorf("start e2e services: %w", err)
	}

	services, err := resolveServices(ctx, currentStack)

	if err != nil {
		return Dependencies{}, err
	}

	captureWorkers, err := infraDocker.ListServiceContainers(
		ctx,
		e2eProjectName,
		captureWorkerService,
	)

	if err != nil {
		return Dependencies{}, err
	}
	services.CaptureWorkers = captureWorkers

	readinessCtx, readinessCancel := context.WithTimeout(ctx, readinessTimeout)
	defer readinessCancel()

	if err := waitForAllHealthy(
		readinessCtx,
		services.MiniStack,
		services.RabbitMQ,
		services.OpenSearch,
		services.Gateway,
		services.Coordinator,
		services.Capture,
		services.Search,
	); err != nil {
		return Dependencies{}, fmt.Errorf("wait for e2e services to become healthy: %w", err)
	}

	if err := infraDocker.WaitForHealthy(
		readinessCtx,
		e2eProjectName,
		captureWorkerService,
		captureWorkerReplicaCount,
		readinessInterval,
	); err != nil {
		return Dependencies{}, fmt.Errorf("wait for capture worker replicas: %w", err)
	}

	if err := services.RabbitMQ.WaitForQueueConsumers(
		readinessCtx,
		capturePageQueue,
		captureWorkerReplicaCount,
	); err != nil {
		return Dependencies{}, fmt.Errorf("wait for capture page consumers: %w", err)
	}

	return services, nil
}

func (s *testStack) stop() error {
	ctx, cancel := context.WithTimeout(context.Background(), stackShutdownTimeout)
	defer cancel()

	var errs []error

	if s.composeStack != nil {
		if err := s.composeStack.Down(ctx, compose.RemoveVolumes(true)); err != nil {
			errs = append(errs, fmt.Errorf("remove Compose stack: %w", err))
		}
		s.composeStack = nil
	}

	if s.terraformDir != "" {
		if err := os.RemoveAll(s.terraformDir); err != nil {
			errs = append(errs, fmt.Errorf("remove Terraform directory: %w", err))
		}
		s.terraformDir = ""
	}

	return errors.Join(errs...)
}

func resolveServices(ctx context.Context, currentStack compose.ComposeStack) (Dependencies, error) {
	var dependencies Dependencies

	services := []struct {
		target     *infraService.Service
		definition infraService.Definition
	}{
		{&dependencies.MiniStack, infraService.Definition{
			Project: e2eProjectName,
			Name:    ministackService,
			Port:    "4566",
			Path:    "/_ministack/health",
		}},
		{&dependencies.RabbitMQ, infraService.Definition{
			Project:  e2eProjectName,
			Name:     rabbitMQService,
			Port:     "15672",
			Path:     "/api/overview",
			AMQPPort: "5672",
			Username: rabbitMQUsername,
			Password: rabbitMQPassword,
		}},
		{&dependencies.OpenSearch, infraService.Definition{
			Project: e2eProjectName,
			Name:    openSearchService,
			Port:    "9200",
			Path:    "/_cluster/health",
		}},
		{&dependencies.Gateway, infraService.Definition{
			Project: e2eProjectName,
			Name:    gatewayService,
			Port:    "8080",
			Path:    "/health/ready",
		}},
		{&dependencies.Coordinator, infraService.Definition{
			Project: e2eProjectName,
			Name:    coordinatorService,
			Port:    "8081",
			Path:    "/health/ready",
		}},
		{&dependencies.Capture, infraService.Definition{
			Project: e2eProjectName,
			Name:    captureWorkerService,
			Port:    "8000",
			Path:    "/health/ready",
		}},
		{&dependencies.Search, infraService.Definition{
			Project: e2eProjectName,
			Name:    searchService,
			Port:    "8082",
			Path:    "/health/ready",
		}},
	}

	for _, entry := range services {
		resolved, err := infraService.New(
			ctx,
			currentStack,
			entry.definition,
		)

		if err != nil {
			return Dependencies{}, err
		}
		*entry.target = resolved
	}

	return dependencies, nil
}
