// Package tests is about end-to-end tests for the Castellani service. It is not intended to be imported by other packages.
package tests

import (
	"os"
	"testing"

	"github.com/lemuel-manske/castellani/tests/internal/infra"
)

func TestMain(m *testing.M) {
	code := m.Run()

	infra.Stop()

	os.Exit(code)
}
