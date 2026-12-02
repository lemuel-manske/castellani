package terraform

import (
	"fmt"
	"net"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
)

const terraformLockFile = ".terraform.lock.hcl"

func RepositoryRoot() (string, error) {
	_, file, _, ok := runtime.Caller(0)

	if !ok {
		return "", fmt.Errorf("locate repository root")
	}

	return filepath.Join(filepath.Dir(file), "../../../.."), nil
}

func Prepare(root string) (string, error) {
	target, err := os.MkdirTemp("", "castellani-e2e-terraform-")

	if err != nil {
		return "", err
	}

	prepared := false
	defer func() {
		if !prepared {
			_ = os.RemoveAll(target)
		}
	}()

	source := filepath.Join(
		root,
		"infra",
		"terraform",
	)
	entries, err := os.ReadDir(source)

	if err != nil {
		return "", fmt.Errorf("read terraform sources: %w", err)
	}

	for _, entry := range entries {
		if entry.IsDir() {
			continue
		}

		name := entry.Name()

		if !strings.HasSuffix(name, ".tf") && name != terraformLockFile {
			continue
		}

		contents, err := os.ReadFile(filepath.Join(source, name))

		if err != nil {
			return "", fmt.Errorf(
				"read terraform file %s: %w",
				name,
				err,
			)
		}

		if err := os.WriteFile(
			filepath.Join(target, name),
			contents,
			0o600,
		); err != nil {
			return "", fmt.Errorf(
				"write terraform file %s: %w",
				name,
				err,
			)
		}
	}

	prepared = true

	return target, nil
}

func Environment(terraformDir string) (map[string]string, error) {
	env := map[string]string{
		"AWS_REGION":               "us-east-1",
		"AWS_ACCESS_KEY_ID":        "test",
		"AWS_SECRET_ACCESS_KEY":    "test",
		"RABBITMQ_USERNAME":        "castellani",
		"RABBITMQ_USER":            "castellani",
		"RABBITMQ_PASSWORD":        "castellani",
		"COORDINATOR_URL":          "http://coordinator:8081",
		"CAPTURE_URL":              "http://capture-worker:8000",
		"CAPTURE_LOGIN_URL":        "http://capture-login:8010",
		"SEARCH_URL":               "http://search:8082",
		"CAPTURE_AUTH_PROFILE_KEY": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
		"TERRAFORM_DIR":            terraformDir,
		"TERRAFORM_UID":            strconv.Itoa(os.Getuid()),
		"TERRAFORM_GID":            strconv.Itoa(os.Getgid()),
		"CAPTURE_PORT":             "0",
	}

	names := []string{
		"MINISTACK_PORT",
		"RABBITMQ_PORT",
		"RABBITMQ_MANAGEMENT_PORT",
		"OPENSEARCH_PORT",
		"COORDINATOR_PORT",
		"GATEWAY_PORT",
		"SEARCH_PORT",
	}

	listeners := make(
		[]net.Listener,
		0,
		len(names),
	)
	defer func() {
		for _, listener := range listeners {
			listener.Close()
		}
	}()

	for _, name := range names {
		listener, err := net.Listen("tcp", "127.0.0.1:0")

		if err != nil {
			return nil, fmt.Errorf(
				"reserve %s: %w",
				name,
				err,
			)
		}

		listeners = append(listeners, listener)

		_, port, err := net.SplitHostPort(listener.Addr().String())

		if err != nil {
			return nil, fmt.Errorf(
				"resolve %s: %w",
				name,
				err,
			)
		}

		env[name] = port
	}

	return env, nil
}
