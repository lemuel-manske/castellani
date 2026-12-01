package compose

import (
	"fmt"

	testcompose "github.com/testcontainers/testcontainers-go/modules/compose"
)

func New(
	project string,
	files ...string,
) (stack *testcompose.DockerCompose, err error) {
	defer func() {
		if recovered := recover(); recovered != nil {
			err = fmt.Errorf("create compose stack: %v", recovered)
		}
	}()

	stack, err = testcompose.NewDockerComposeWith(
		testcompose.StackIdentifier(project),
		testcompose.WithStackFiles(files...),
	)

	return stack, err
}
