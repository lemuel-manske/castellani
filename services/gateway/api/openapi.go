package api

import (
	"reflect"

	"github.com/go-chi/chi/v5"
	archiveapi "github.com/lemuel-manske/castellani/services/gateway/api/archive"
	replayapi "github.com/lemuel-manske/castellani/services/gateway/api/replay"
	searchapi "github.com/lemuel-manske/castellani/services/gateway/api/search"
	"github.com/lemuel-manske/castellani/services/gateway/api/transport"
	"github.com/lemuel-manske/castellani/services/gateway/application"
)

//go:generate go run ../cmd/openapi ../../../contracts/openapi/api.yaml

// OpenAPI returns the YAML specification produced by the Gateway's route registrations.
func OpenAPI() ([]byte, error) {
	return registerPublicRoutes(
		chi.NewRouter(),
		application.Application{},
		nil,
	).OpenAPI()
}

func registerPublicRoutes(
	router chi.Router,
	app application.Application,
	privateReplay *replayapi.PrivateReplay,
) *transport.API {
	api := transport.New(router, map[reflect.Type]string{
		reflect.TypeFor[application.Pages](): "ArchivePages",
	})
	archiveapi.Register(api, app)
	replayapi.Register(
		api,
		app,
		privateReplay,
	)
	searchapi.Register(api, app)

	return api
}
