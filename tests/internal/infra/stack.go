// Package infra provides utilities for managing the infrastructure required for end-to-end tests.
package infra

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"sync"
	"testing"

	infraCompose "github.com/lemuel-manske/castellani/tests/internal/infra/compose"
	infraDocker "github.com/lemuel-manske/castellani/tests/internal/infra/docker"
	infraService "github.com/lemuel-manske/castellani/tests/internal/infra/service"
	infraTerraform "github.com/lemuel-manske/castellani/tests/internal/infra/terraform"
	"github.com/stretchr/testify/require"
	"github.com/testcontainers/testcontainers-go/modules/compose"
)

var (
	stackMu      sync.Mutex
	shared       Dependencies
	stack        *compose.DockerCompose
	terraformDir string
)

// Start returns a test-scoped environment backed by a fresh Compose stack.
func Start(t *testing.T) TestEnv {
	t.Helper()

	// Register teardown first so a partially started stack is also removed if
	// startup fails. TestEnv registers its data cleanup afterwards, so that
	// cleanup runs before the stack is torn down.
	t.Cleanup(Stop)

	stackMu.Lock()
	err := start()
	stackMu.Unlock()

	require.NoError(
		t,
		err,
		"start e2e services",
	)

	return newTestEnv(t, shared)
}

// Stop tears down the current test's stack and removes its volumes.
func Stop() {
	stackMu.Lock()
	defer stackMu.Unlock()

	if stack != nil {
		if err := stack.Down(context.Background(), compose.RemoveVolumes(true)); err != nil {
			fmt.Fprintf(
				os.Stderr,
				"stop e2e services: %v\n",
				err,
			)
		}
	}

	if terraformDir != "" {
		if err := os.RemoveAll(terraformDir); err != nil {
			fmt.Fprintf(
				os.Stderr,
				"remove e2e terraform directory: %v\n",
				err,
			)
		}
	}

	stack = nil
	terraformDir = ""
	shared = Dependencies{}
}

func start() error {
	ctx := context.Background()

	root, err := infraTerraform.RepositoryRoot()

	if err != nil {
		return err
	}

	terraformDir, err = infraTerraform.Prepare(root)

	if err != nil {
		return fmt.Errorf("prepare terraform: %w", err)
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
		return err
	}

	stack = currentStack

	stackEnv, err := infraTerraform.Environment(terraformDir)

	if err != nil {
		return fmt.Errorf("configure e2e ports: %w", err)
	}

	stack.WithEnv(stackEnv)

	cleanupCtx, cleanupCancel := context.WithTimeout(ctx, readinessTimeout)
	defer cleanupCancel()

	if downErr := stack.Down(
		cleanupCtx,
		compose.RemoveVolumes(true),
	); downErr != nil {
		fmt.Fprintf(
			os.Stderr,
			"clear stale e2e stack: %v\n",
			downErr,
		)
	}

	if err = stack.Up(ctx); err != nil {
		return fmt.Errorf(
			"start e2e services: %w",
			err,
		)
	}

	services, err := resolveServices(ctx, stack)

	if err != nil {
		return err
	}

	captureWorkers, err := infraDocker.ListServiceContainers(
		ctx,
		e2eProjectName,
		captureWorkerService,
	)

	if err != nil {
		return err
	}

	services.CaptureWorkers = captureWorkers

	readinessCtx, cancel := context.WithTimeout(ctx, readinessTimeout)
	defer cancel()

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
		return fmt.Errorf("wait for e2e services to become healthy: %w", err)
	}

	if err := infraDocker.WaitForHealthy(
		readinessCtx,
		e2eProjectName,
		captureWorkerService,
		captureWorkerReplicaCount,
		readinessInterval,
	); err != nil {
		return fmt.Errorf("wait for capture worker replicas: %w", err)
	}

	if err := services.RabbitMQ.WaitForQueueConsumers(
		readinessCtx,
		capturePageQueue,
		captureWorkerReplicaCount,
	); err != nil {
		return fmt.Errorf("wait for capture page consumers: %w", err)
	}

	shared = services

	return nil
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
