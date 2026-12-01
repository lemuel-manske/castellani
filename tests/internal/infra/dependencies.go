package infra

import (
	"github.com/lemuel-manske/castellani/tests/internal/infra/docker"
	"github.com/lemuel-manske/castellani/tests/internal/infra/service"
)

type Dependencies struct {
	MiniStack      service.Service
	RabbitMQ       service.Service
	OpenSearch     service.Service
	Gateway        service.Service
	Coordinator    service.Service
	Capture        service.Service
	CaptureWorkers []docker.Container
	Search         service.Service
}
