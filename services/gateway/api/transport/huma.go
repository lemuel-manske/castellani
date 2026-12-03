// Package transport defines the huma adapters for HTTP transport.
package transport

import (
	"bytes"
	"context"
	"io"
	"net/http"
	"net/url"
	"strconv"

	"github.com/danielgtaylor/huma/v2"
	"github.com/danielgtaylor/huma/v2/adapters/humachi"
	"github.com/go-chi/chi/v5"
	"github.com/lemuel-manske/castellani/libs/httpx"
)

const ProblemRef = "#/components/responses/Problem"

type IdempotencyKey string

func (IdempotencyKey) Schema(huma.Registry) *huma.Schema {
	minimum, maximum := httpx.MinIdempotencyKeyLength, httpx.MaxIdempotencyKeyLength

	return &huma.Schema{
		Type:      "string",
		MinLength: &minimum,
		MaxLength: &maximum,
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

func BindRequest(ctx huma.Context, next func(huma.Context)) {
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

func QueryParameters(ctx context.Context) []*huma.Param {
	return ctx.Value(requestKey{}).(requestContext).Operation().Parameters
}

func RawBody(ctx context.Context) []byte {
	return ctx.Value(rawBodyKey{}).([]byte)
}

func JSONRequest[T any](
	invalidBody func(*http.Request, error) httpx.Problem,
	invalidKey func(*http.Request) httpx.Problem,
) func(huma.Context, func(huma.Context)) {
	return func(ctx huma.Context, next func(huma.Context)) {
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
	}
}

func Operation(
	op huma.Operation,
	status int,
	description string,
	problems ...int,
) huma.Operation {
	op.DefaultStatus = status
	op.Responses = map[string]*huma.Response{
		strconv.Itoa(status): {
			Description: description,
		},
	}

	for _, problem := range problems {
		op.Responses[strconv.Itoa(problem)] = &huma.Response{
			Ref: ProblemRef,
		}
	}

	op.SkipValidateParams = true
	op.SkipValidateBody = true

	return op
}
