package transport

import (
	"encoding/json"
	"io"
	"reflect"

	"github.com/danielgtaylor/huma/v2"
	"github.com/danielgtaylor/huma/v2/adapters/humachi"
	"github.com/go-chi/chi/v5"
	"github.com/lemuel-manske/castellani/libs/httpx"
)

type API struct {
	api huma.API
}

func New(router chi.Router, schemaNames map[reflect.Type]string) *API {
	jsonFormat := huma.Format{
		Marshal: func(w io.Writer, body any) error {
			return json.NewEncoder(w).Encode(body)
		},
		Unmarshal: json.Unmarshal,
	}

	api := humachi.New(router, huma.Config{
		OpenAPI:       newSpecification(schemaNames),
		DefaultFormat: httpx.MediaTypeJSON,
		Formats: map[string]huma.Format{
			httpx.MediaTypeJSON:    jsonFormat,
			httpx.MediaTypeProblem: jsonFormat,
		},
	})
	api.UseMiddleware(bindRequest)

	return &API{
		api: api,
	}
}

func (a *API) OpenAPI() ([]byte, error) {
	spec := a.api.OpenAPI()

	// Huma registers its default errors even when every public endpoint declares Problem responses.
	delete(spec.Components.Schemas.Map(), "ErrorModel")
	delete(spec.Components.Schemas.Map(), "ErrorDetail")

	return spec.YAML()
}

func newSpecification(schemaNames map[reflect.Type]string) *huma.OpenAPI {
	schemas := huma.NewMapRegistry("#/components/schemas/", func(t reflect.Type, hint string) string {
		if name := schemaNames[t]; name != "" {
			return name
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

func pointer[T any](value T) *T { return &value }
