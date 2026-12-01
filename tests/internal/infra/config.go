package infra

import "time"

const (
	e2eProjectName = "castellani-e2e"

	captureWorkerReplicaCount = 3

	rabbitMQUsername = "castellani"
	rabbitMQPassword = "castellani"

	cleanupRequestTimeout = 30 * time.Second
)
