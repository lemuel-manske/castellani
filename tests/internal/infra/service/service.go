package service

import (
	"context"
	"fmt"
	"net"
	"net/http"
	"time"

	"github.com/docker/go-connections/nat"
	"github.com/lemuel-manske/castellani/tests/internal/infra/docker"
	"github.com/testcontainers/testcontainers-go/modules/compose"
)

const (
	requestTimeout     = 5 * time.Second
	serviceStopTimeout = 30 * time.Second
)

var httpClient = &http.Client{
	Timeout: requestTimeout,
}

type Service struct {
	project     string
	name        string
	baseURL     string
	healthURL   string
	healthPath  string
	port        nat.Port
	amqpAddress string
	username    string
	password    string
}

func (s Service) BaseURL() string {
	return s.baseURL
}

func (s Service) Name() string {
	return s.name
}

func (s Service) URL(path string) string {
	return s.baseURL + path
}

func (s Service) HealthStatus(ctx context.Context) (int, error) {
	request, err := http.NewRequestWithContext(
		ctx,
		http.MethodGet,
		s.healthURL,
		nil,
	)

	if err != nil {
		return 0, err
	}

	if s.username != "" {
		request.SetBasicAuth(s.username, s.password)
	}

	response, err := httpClient.Do(request)

	if err != nil {
		return 0, err
	}
	defer response.Body.Close()

	return response.StatusCode, nil
}

func (s Service) Stop(ctx context.Context) error {
	containers, err := docker.ListServiceContainers(
		ctx,
		s.project,
		s.name,
	)

	if err != nil {
		return fmt.Errorf(
			"resolve %s for stop: %w",
			s.name,
			err,
		)
	}

	if len(containers) == 0 {
		return fmt.Errorf("no %s containers found for stop", s.name)
	}

	for _, container := range containers {
		if err := container.Stop(ctx, serviceStopTimeout); err != nil {
			return fmt.Errorf(
				"stop %s: %w",
				s.name,
				err,
			)
		}
	}

	return nil
}

func (s Service) Start(ctx context.Context) error {
	containers, err := docker.ListServiceContainers(
		ctx,
		s.project,
		s.name,
	)

	if err != nil {
		return fmt.Errorf(
			"resolve %s for start: %w",
			s.name,
			err,
		)
	}

	if len(containers) == 0 {
		return fmt.Errorf("no %s containers found for start", s.name)
	}

	for _, container := range containers {
		if err = container.Start(ctx); err != nil {
			return fmt.Errorf(
				"start %s: %w",
				s.name,
				err,
			)
		}
	}

	return s.WaitForHealthy(ctx)
}

func (s Service) Restart(ctx context.Context) error {
	containers, err := docker.ListServiceContainers(
		ctx,
		s.project,
		s.name,
	)

	if err != nil {
		return err
	}

	if len(containers) == 0 {
		return fmt.Errorf("no %s containers found for restart", s.name)
	}

	for _, container := range containers {
		if err := container.Restart(ctx, serviceStopTimeout); err != nil {
			return fmt.Errorf(
				"restart %s: %w",
				s.name,
				err,
			)
		}
	}

	return s.WaitForHealthy(ctx)
}

func (s Service) WaitForHealthy(ctx context.Context) error {
	if err := waitForHealthyHTTP(ctx, s); err != nil {
		return err
	}

	if s.amqpAddress != "" {
		return waitForAMQP(ctx, s.amqpAddress)
	}

	return nil
}

type Definition struct {
	Project  string
	Name     string
	Port     string
	Path     string
	AMQPPort string
	Username string
	Password string
}

func New(
	ctx context.Context,
	stack compose.ComposeStack,
	definition Definition,
) (Service, error) {
	name := definition.Name

	container, err := stack.ServiceContainer(ctx, name)

	if err != nil {
		return Service{}, fmt.Errorf(
			"resolve service %s: %w",
			name,
			err,
		)
	}

	mappedPort, err := container.MappedPort(ctx, nat.Port(definition.Port))

	if err != nil {
		return Service{}, fmt.Errorf(
			"resolve port %s for %s: %w",
			definition.Port,
			name,
			err,
		)
	}

	baseURL := "http://" + net.JoinHostPort("localhost", mappedPort.Port())

	var amqpAddress string

	if definition.AMQPPort != "" {
		amqpPort, err := container.MappedPort(ctx, nat.Port(definition.AMQPPort))

		if err != nil {
			return Service{}, fmt.Errorf(
				"resolve AMQP port for %s: %w",
				name,
				err,
			)
		}

		amqpAddress = net.JoinHostPort("localhost", amqpPort.Port())
	}

	return Service{
		project:     definition.Project,
		name:        name,
		baseURL:     baseURL,
		healthURL:   baseURL + definition.Path,
		healthPath:  definition.Path,
		port:        nat.Port(definition.Port),
		amqpAddress: amqpAddress,
		username:    definition.Username,
		password:    definition.Password,
	}, nil
}
