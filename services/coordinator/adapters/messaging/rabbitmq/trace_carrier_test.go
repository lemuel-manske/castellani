package rabbitmq

import (
	"context"
	"testing"

	amqp "github.com/rabbitmq/amqp091-go"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"go.opentelemetry.io/otel/propagation"
	"go.opentelemetry.io/otel/trace"
)

func TestTraceHeaders_PreserveContextAndRetryMetadata(t *testing.T) {
	traceID, err := trace.TraceIDFromHex("0123456789abcdef0123456789abcdef")
	require.NoError(t, err)

	spanID, err := trace.SpanIDFromHex("0123456789abcdef")
	require.NoError(t, err)

	source := trace.NewSpanContext(trace.SpanContextConfig{
		TraceID:    traceID,
		SpanID:     spanID,
		TraceFlags: trace.FlagsSampled,
	})
	headers := amqp.Table{HeaderAttempt: int32(2)}

	propagator := propagation.TraceContext{}
	propagator.Inject(trace.ContextWithSpanContext(context.Background(), source), traceCarrier(headers))
	received := trace.SpanContextFromContext(propagator.Extract(context.Background(), traceCarrier(headers)))

	assert.Equal(t, traceID, received.TraceID())
	assert.Equal(t, spanID, received.SpanID())
	assert.Equal(t, int32(2), headers[HeaderAttempt])
}
