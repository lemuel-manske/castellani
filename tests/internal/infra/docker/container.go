package docker

import (
	"context"
	"fmt"
	"io"
	"time"

	dockertypes "github.com/docker/docker/api/types/container"
	"github.com/docker/docker/api/types/filters"
	"github.com/docker/docker/client"
)

const (
	composeProjectLabel = "com.docker.compose.project"
	composeServiceLabel = "com.docker.compose.service"
	healthyStatus       = "healthy"
)

type Container struct {
	service string
	id      string
}

func (c Container) ID() string {
	return c.id
}

func (c Container) ServiceName() string {
	return c.service
}

func (c Container) HealthStatus(ctx context.Context) (string, error) {
	dockerClient, err := newClient()

	if err != nil {
		return "", err
	}

	defer dockerClient.Close()

	inspect, err := dockerClient.ContainerInspect(ctx, c.id)

	if err != nil {
		return "", fmt.Errorf(
			"inspect %s: %w",
			c.service,
			err,
		)
	}

	if inspect.State == nil || inspect.State.Health == nil {
		return "", fmt.Errorf("%s has no health status", c.service)
	}

	return inspect.State.Health.Status, nil
}

func (c Container) WaitForHealthy(
	ctx context.Context,
	interval time.Duration,
) error {
	ticker := time.NewTicker(interval)
	defer ticker.Stop()

	var lastErr error

	for {
		status, err := c.HealthStatus(ctx)

		if err == nil && status == healthyStatus {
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
				c.service,
				ctx.Err(),
				lastErr,
			)
		case <-ticker.C:
		}
	}
}

func (c Container) Stop(ctx context.Context, timeout time.Duration) error {
	dockerClient, err := newClient()

	if err != nil {
		return err
	}

	defer dockerClient.Close()

	seconds := int(timeout / time.Second)

	return dockerClient.ContainerStop(
		ctx,
		c.id,
		dockertypes.StopOptions{
			Timeout: &seconds,
		},
	)
}

func (c Container) Restart(ctx context.Context, timeout time.Duration) error {
	dockerClient, err := newClient()

	if err != nil {
		return err
	}

	defer dockerClient.Close()

	seconds := int(timeout / time.Second)

	return dockerClient.ContainerRestart(
		ctx,
		c.id,
		dockertypes.StopOptions{
			Timeout: &seconds,
		},
	)
}

func (c Container) Start(ctx context.Context) error {
	dockerClient, err := newClient()

	if err != nil {
		return err
	}

	defer dockerClient.Close()

	return dockerClient.ContainerStart(
		ctx,
		c.id,
		dockertypes.StartOptions{},
	)
}

func (c Container) Logs(ctx context.Context) (string, error) {
	dockerClient, err := newClient()

	if err != nil {
		return "", err
	}

	defer dockerClient.Close()

	reader, err := dockerClient.ContainerLogs(
		ctx,
		c.id,
		dockertypes.LogsOptions{
			ShowStdout: true,
			ShowStderr: true,
			Timestamps: true,
		},
	)

	if err != nil {
		return "", fmt.Errorf(
			"read %s logs: %w",
			c.service,
			err,
		)
	}

	defer reader.Close()

	data, err := io.ReadAll(reader)

	if err != nil {
		return "", fmt.Errorf(
			"read %s logs: %w",
			c.service,
			err,
		)
	}

	return string(data), nil
}

func ListServiceContainers(
	ctx context.Context,
	project string,
	service string,
) ([]Container, error) {
	dockerClient, err := newClient()

	if err != nil {
		return nil, err
	}

	defer dockerClient.Close()

	summaries, err := dockerClient.ContainerList(ctx, dockertypes.ListOptions{
		All: true,
		Filters: filters.NewArgs(
			filters.Arg("label", composeProjectLabel+"="+project),
			filters.Arg("label", composeServiceLabel+"="+service),
		),
	})

	if err != nil {
		return nil, fmt.Errorf(
			"list %s containers: %w",
			service,
			err,
		)
	}

	containers := make(
		[]Container,
		0,
		len(summaries),
	)

	for _, summary := range summaries {
		containers = append(containers, Container{
			service: service,
			id:      summary.ID,
		})
	}

	return containers, nil
}

func WaitForHealthy(
	ctx context.Context,
	project string,
	service string,
	count int,
	interval time.Duration,
) error {
	ticker := time.NewTicker(interval)
	defer ticker.Stop()

	var lastErr error

	for {
		containers, err := ListServiceContainers(
			ctx,
			project,
			service,
		)

		if err != nil {
			lastErr = err
		} else if len(containers) != count {
			lastErr = fmt.Errorf(
				"found %d %s containers; want %d",
				len(containers),
				service,
				count,
			)
		} else {
			lastErr = requireHealthy(
				ctx,
				containers,
				count,
			)
		}

		if lastErr == nil {
			return nil
		}

		select {
		case <-ctx.Done():
			return fmt.Errorf(
				"wait for %s replicas: %w; last error: %v",
				service,
				ctx.Err(),
				lastErr,
			)
		case <-ticker.C:
		}
	}
}

func requireHealthy(
	ctx context.Context,
	containers []Container,
	count int,
) error {
	healthyCount := 0

	for _, container := range containers {
		status, err := container.HealthStatus(ctx)

		if err != nil {
			return err
		}

		if status == healthyStatus {
			healthyCount++
		}
	}

	if healthyCount != count {
		return fmt.Errorf(
			"%d/%d containers are healthy",
			healthyCount,
			count,
		)
	}

	return nil
}

func newClient() (*client.Client, error) {
	dockerClient, err := client.NewClientWithOpts(
		client.FromEnv,
		client.WithAPIVersionNegotiation(),
	)

	if err != nil {
		return nil, fmt.Errorf("create docker client: %w", err)
	}

	return dockerClient, nil
}
