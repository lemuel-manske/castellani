// Package transport registers Gateway handlers and generates their OpenAPI contract.
package transport

import (
	"bytes"
	"context"
	"io"
	"net/http"
	"net/url"
	"slices"

	"github.com/danielgtaylor/huma/v2"
	"github.com/danielgtaylor/huma/v2/adapters/humachi"
	"github.com/go-chi/chi/v5"
	"github.com/lemuel-manske/castellani/libs/httpx"
)

type IdempotencyKey string

func (IdempotencyKey) Schema(huma.Registry) *huma.Schema {
	minimum, maximum := httpx.MinIdempotencyKeyLength, httpx.MaxIdempotencyKeyLength

	return &huma.Schema{
		Type:      "string",
		MinLength: &minimum,
		MaxLength: &maximum,
	}
}

type PageLimit string

func (PageLimit) Schema(huma.Registry) *huma.Schema {
	minimum, maximum := 1.0, 100.0

	return &huma.Schema{
		Type:    "integer",
		Minimum: &minimum,
		Maximum: &maximum,
		Default: 25,
	}
}

type JSON[T any] struct {
	Body T
}

func OK[T any](body T) (*JSON[T], error) {
	return &JSON[T]{
		Body: body,
	}, nil
}

type requestKey struct{}

type rawBodyKey struct{}

type humaContext = huma.Context

type requestContext struct {
	humaContext
	request *http.Request
	query   url.Values
}

func (c requestContext) Unwrap() huma.Context { return c.humaContext }

func (c requestContext) Param(name string) string {
	return chi.URLParam(c.request, name)
}

func (c requestContext) Query(name string) string {
	return c.query.Get(name)
}

func (c requestContext) Header(name string) string {
	if name == "Accept" {
		return ""
	}

	return c.humaContext.Header(name)
}

func bindRequest(ctx huma.Context, next func(huma.Context)) {
	r, _ := humachi.Unwrap(ctx)
	request := requestContext{
		humaContext: ctx,
		request:     r,
		query:       r.URL.Query(),
	}

	next(huma.WithValue(
		request,
		requestKey{},
		request,
	))
}

func Request(ctx context.Context) *http.Request {
	return ctx.Value(requestKey{}).(requestContext).request
}

func Query(ctx context.Context) url.Values {
	return ctx.Value(requestKey{}).(requestContext).query
}

func HasQueryParameter(ctx context.Context, name string) bool {
	parameters := ctx.Value(requestKey{}).(requestContext).Operation().Parameters

	return slices.ContainsFunc(parameters, func(param *huma.Param) bool {
		return param.In == "query" && param.Name == name
	})
}

func RawBody(ctx context.Context) []byte {
	return ctx.Value(rawBodyKey{}).([]byte)
}

type BodyCheck struct {
	check func(huma.Context, func(huma.Context))
}

func JSONRequest[T any](
	invalidBody func(*http.Request, error) httpx.Problem,
	invalidKey func(*http.Request) httpx.Problem,
) BodyCheck {
	return BodyCheck{
		check: func(ctx huma.Context, next func(huma.Context)) {
			r, w := humachi.Unwrap(ctx)

			if invalidKey != nil && !httpx.ValidIdempotencyKey(r.Header.Get(httpx.HeaderIdempotencyKey)) {
				httpx.WriteProblem(w, invalidKey(r))

				return
			}

			var body T
			raw, err := httpx.DecodeJSONBytes(
				w,
				r,
				&body,
			)

			if err != nil {
				httpx.WriteProblem(w, invalidBody(r, err))

				return
			}

			r.Body = io.NopCloser(bytes.NewReader(raw))

			r.Header.Set(httpx.HeaderContentType, httpx.MediaTypeJSON)
			next(huma.WithValue(
				ctx,
				rawBodyKey{},
				raw,
			))
		},
	}
}

type nativeResponse struct {
	Body func(huma.Context)
}

// HTTP adapts handlers that need direct access to the HTTP response writer.
func HTTP[I any](handler func(
	http.ResponseWriter,
	*http.Request,
	*I,
)) func(context.Context, *I) (*nativeResponse, error) {
	return func(ctx context.Context, input *I) (*nativeResponse, error) {
		return &nativeResponse{
			Body: func(ctx huma.Context) {
				r, w := humachi.Unwrap(ctx)
				handler(
					w,
					r,
					input,
				)
			},
		}, nil
	}
}

func Native(handler http.HandlerFunc) func(context.Context, *struct{}) (*nativeResponse, error) {
	return HTTP(func(
		w http.ResponseWriter,
		r *http.Request,
		_ *struct{},
	) {
		handler(w, r)
	})
}
