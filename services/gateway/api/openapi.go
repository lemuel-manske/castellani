package api

import (
	"encoding/json"
	"io"
	"reflect"

	"github.com/danielgtaylor/huma/v2"
	"github.com/danielgtaylor/huma/v2/adapters/humachi"
	"github.com/go-chi/chi/v5"
	"github.com/lemuel-manske/castellani/libs/httpx"
	archiveapi "github.com/lemuel-manske/castellani/services/gateway/api/archive"
	searchapi "github.com/lemuel-manske/castellani/services/gateway/api/search"
	sessionapi "github.com/lemuel-manske/castellani/services/gateway/api/session"
	"github.com/lemuel-manske/castellani/services/gateway/api/transport"
	"github.com/lemuel-manske/castellani/services/gateway/application"
)

// OpenAPI returns the specification produced by the Gateway's route registrations.
func OpenAPI() *huma.OpenAPI {
	return registerPublicRoutes(
		chi.NewRouter(),
		application.Application{},
		map[string]Proxy{},
	)
}

func registerPublicRoutes(
	router chi.Router,
	app application.Application,
	proxies map[string]Proxy,
) *huma.OpenAPI {
	loginOrigin := proxies[LoginProxyKey].Origin

	spec := newSpecification()

	jsonFormat := huma.Format{
		Marshal: func(w io.Writer, body any) error {
			return json.NewEncoder(w).Encode(body)
		},
		Unmarshal: json.Unmarshal,
	}

	api := humachi.New(router, huma.Config{
		OpenAPI:       spec,
		DefaultFormat: httpx.MediaTypeJSON,
		Formats: map[string]huma.Format{
			httpx.MediaTypeJSON:    jsonFormat,
			httpx.MediaTypeProblem: jsonFormat,
		},
	})

	api.UseMiddleware(transport.BindRequest)

	archiveapi.Register(api, app)
	sessionapi.Register(api, app)
	searchapi.Register(api, app)

	registerHTTPRoutes(
		router,
		spec,
		app,
		loginOrigin,
	)

	// Huma registers its default error schema even when operations declare their own responses.
	delete(spec.Components.Schemas.Map(), "ErrorModel")
	delete(spec.Components.Schemas.Map(), "ErrorDetail")

	return spec
}

func newSpecification() *huma.OpenAPI {
	schemas := huma.NewMapRegistry("#/components/schemas/", func(t reflect.Type, hint string) string {
		switch t {
		case reflect.TypeFor[application.Session]():
			return "AuthSession"
		case reflect.TypeFor[application.Pages]():
			return "ArchivePages"
		}

		return huma.DefaultSchemaNamer(t, hint)
	})

	problem := schemas.Schema(
		reflect.TypeFor[httpx.Problem](),
		true,
		"",
	)

	problemSchema := schemas.SchemaFromRef(problem.Ref)

	problemSchema.AdditionalProperties = nil
	problemSchema.Properties["type"].Format = "uri-reference"
	problemSchema.Properties["status"].Minimum = pointer(400.0)
	problemSchema.Properties["status"].Maximum = pointer(599.0)

	return &huma.OpenAPI{
		OpenAPI: "3.1.0",
		Info: &huma.Info{
			Title:       "Distributed Web Archive API",
			Version:     "1.0.0",
			Description: "Public API contract. Application is single tenant; network-level access control still required.",
		},
		Servers: []*huma.Server{{
			URL: "/",
		}},
		Tags: []*huma.Tag{{
			Name: "Archives",
		}, {
			Name: "Search",
		}, {
			Name: "Sessions",
		}},
		Components: &huma.Components{
			Schemas: schemas,
			Responses: map[string]*huma.Response{
				"Problem": {
					Description: "Standard RFC 9457 problem response",
					Content:     content(httpx.MediaTypeProblem, problem),
				},
			},
		},
	}
}

func content(mediaType string, schema *huma.Schema) map[string]*huma.MediaType {
	return map[string]*huma.MediaType{
		mediaType: {
			Schema: schema,
		},
	}
}
