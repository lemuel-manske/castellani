package transport

import (
	"context"
	"net/http"
	"strconv"

	"github.com/danielgtaylor/huma/v2"
	"github.com/lemuel-manske/castellani/libs/httpx"
)

const problemRef = "#/components/responses/Problem"

type Endpoint struct {
	Method      string
	Path        string
	ID          string
	Tag         string
	Summary     string
	Description string
	Status      int
	Success     string
	Problems    []int
	Responses   map[int]Response
	BodyCheck   BodyCheck
}

type Response struct {
	Description string
	MediaType   string
	Headers     map[string]Header
}

type Header struct {
	Description string
	Integer     bool
	Value       string
}

// Register mounts an endpoint and adds it to OpenAPI when it has an ID.
func Register[I, O any](
	api *API,
	endpoint Endpoint,
	handler func(context.Context, *I) (*O, error),
) {
	op := huma.Operation{
		Method:             endpoint.Method,
		Path:               endpoint.Path,
		OperationID:        endpoint.ID,
		Summary:            endpoint.Summary,
		Description:        endpoint.Description,
		Hidden:             endpoint.ID == "",
		DefaultStatus:      endpoint.Status,
		SkipValidateParams: true,
		SkipValidateBody:   true,
		Responses:          make(map[string]*huma.Response),
	}

	if endpoint.Tag != "" {
		op.Tags = []string{endpoint.Tag}
	}

	if endpoint.BodyCheck.check != nil {
		op.Middlewares = huma.Middlewares{endpoint.BodyCheck.check}
	}

	if endpoint.Success != "" {
		op.Responses[strconv.Itoa(endpoint.Status)] = &huma.Response{
			Description: endpoint.Success,
		}
	}

	for status, response := range endpoint.Responses {
		op.Responses[strconv.Itoa(status)] = describeResponse(response)
	}

	for _, status := range endpoint.Problems {
		response := &huma.Response{
			Ref: problemRef,
		}

		if endpoint.Method == http.MethodHead {
			response = &huma.Response{
				Description: http.StatusText(status),
			}
		}

		op.Responses[strconv.Itoa(status)] = response
	}

	huma.Register(
		api.api,
		op,
		handler,
	)
}

func describeResponse(response Response) *huma.Response {
	result := &huma.Response{
		Description: response.Description,
	}

	if response.MediaType != "" {
		schema := &huma.Schema{
			Type: "string",
		}

		switch response.MediaType {
		case httpx.WACZMediaType:
			schema.Format = "binary"
		case httpx.MediaTypeProblem:
			schema = &huma.Schema{
				Ref: "#/components/schemas/Problem",
			}
		}

		result.Content = content(response.MediaType, schema)
	}

	if len(response.Headers) > 0 {
		result.Headers = make(map[string]*huma.Header, len(response.Headers))
	}

	for name, header := range response.Headers {
		schema := &huma.Schema{
			Type: "string",
		}

		if header.Integer {
			schema = &huma.Schema{
				Type:    "integer",
				Minimum: pointer(0.0),
			}
		}

		if header.Value != "" {
			schema.Enum = []any{header.Value}
		}

		result.Headers[name] = &huma.Header{
			Description: header.Description,
			Schema:      schema,
		}
	}

	return result
}
