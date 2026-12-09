package rabbitmq

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"slices"

	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/codes"
	"go.opentelemetry.io/otel/trace"

	"github.com/lemuel-manske/castellani/services/coordinator/contracts"
	"github.com/lemuel-manske/castellani/services/coordinator/domain"
	"github.com/lemuel-manske/castellani/services/coordinator/topology"
	amqp "github.com/rabbitmq/amqp091-go"
)

const (
	maxDeliveryAttempts = 5
	prefetchCount       = 8
)

func (c *RabbitConsumer) Consume(
	ctx context.Context,
	handle func(context.Context, domain.Event) error,
) error {
	conn, err := amqp.Dial(c.url)

	if err != nil {
		return fmt.Errorf("connect to RabbitMQ: %w", err)
	}
	defer conn.Close()

	channel, err := conn.Channel()

	if err != nil {
		return fmt.Errorf("open consumer channel: %w", err)
	}
	defer channel.Close()

	if err = channel.Qos(
		prefetchCount,
		0,
		false,
	); err != nil {
		return fmt.Errorf("set consumer prefetch: %w", err)
	}

	deliveries, err := channel.Consume(
		topology.CoordinatorQueue,
		"",
		false,
		false,
		false,
		false,
		nil,
	)

	if err != nil {
		return fmt.Errorf("consume coordinator queue: %w", err)
	}

	for {
		select {
		case <-ctx.Done():
			return nil
		case delivery, ok := <-deliveries:
			if !ok {
				return errors.New("coordinator consumer delivery stream closed")
			}

			if err := c.handleDelivery(
				ctx,
				delivery,
				handle,
			); err != nil {
				return err
			}
		}
	}
}

func (c *RabbitConsumer) handleDelivery(
	ctx context.Context,
	delivery amqp.Delivery,
	handle func(context.Context, domain.Event) error,
) (result error) {
	ctx = otel.GetTextMapPropagator().Extract(ctx, traceCarrier(delivery.Headers))
	ctx, span := otel.Tracer("castellani.rabbitmq").Start(
		ctx,
		"rabbitmq.process",
		trace.WithSpanKind(trace.SpanKindConsumer),
		trace.WithAttributes(
			attribute.String("messaging.system", "rabbitmq"),
			attribute.String("messaging.destination.name", topology.CoordinatorQueue),
			attribute.String("messaging.message.id", delivery.MessageId),
		),
	)
	defer func() {
		if result != nil {
			span.SetStatus(codes.Error, "processing failed")
		}
		span.End()
	}()

	event, decodeErr := eventFromMessage(delivery.Body)

	if decodeErr != nil {
		reasonCode := ReasonDecodeFailed

		if errors.Is(decodeErr, domain.ErrInvalidEvent) {
			reasonCode = ReasonInvalidEvent
		}

		return c.accountAndRouteDeadLetter(
			ctx,
			delivery,
			deadLetterFromDelivery(delivery, reasonCode),
		)
	}

	err := handle(ctx, event)

	if errors.Is(err, domain.ErrInvalidEvent) {
		return c.accountAndRouteDeadLetter(
			ctx,
			delivery,
			deadLetterFromEvent(event, ReasonInvalidEvent),
		)
	}

	if err == nil {
		return delivery.Ack(false)
	}

	attempts := messageAttempts(delivery.Headers)

	if attempts >= maxDeliveryAttempts {
		return c.accountAndRouteDeadLetter(
			ctx,
			delivery,
			deadLetterFromEvent(event, ReasonDeliveryAttemptsSpent),
		)
	}

	if retryErr := c.publisher.PublishRetry(
		ctx,
		event,
		delivery.Body,
		attempts+1,
	); retryErr != nil {
		return fmt.Errorf("schedule retry: %w", retryErr)
	}

	return delivery.Ack(false)
}

func (c *RabbitConsumer) accountAndRouteDeadLetter(
	ctx context.Context,
	delivery amqp.Delivery,
	deadLetter domain.DeadLetter,
) error {
	if err := c.accounting.AccountDeadLetter(ctx, deadLetter); err != nil {
		return fmt.Errorf("account dead letter: %w", err)
	}

	return delivery.Nack(false, false)
}

func eventFromMessage(data []byte) (domain.Event, error) {
	messageType, err := contracts.Validate(data)

	if err != nil {
		return domain.Event{}, fmt.Errorf("validate event: %w", err)
	}

	if !slices.Contains(EventTypes, messageType) {
		return domain.Event{}, fmt.Errorf("unsupported event type %q", messageType)
	}

	var wire InboundEnvelope

	if err := json.Unmarshal(data, &wire); err != nil {
		return domain.Event{}, fmt.Errorf("decode event: %w", err)
	}

	if wire.CorrelationID != wire.Payload.ArchiveID {
		return domain.Event{}, domain.ErrInvalidEvent
	}

	return domain.Event{
		MessageID:       wire.MessageID,
		ArchiveID:       wire.Payload.ArchiveID,
		Type:            messageType,
		ManifestDigest:  wire.Payload.ManifestDigest,
		PackageDigest:   wire.Payload.PackageDigest,
		DecisionVersion: wire.Payload.DecisionVersion,
		SeedSucceeded:   wire.Payload.SeedSucceeded,
		Captured:        wire.Payload.Captured,
		Failed:          wire.Payload.Failed,
		Indexed:         wire.Payload.Indexed,
		Expected:        wire.Payload.Expected,
		FailureReasons:  wire.Payload.FailureReasons,
	}, nil
}

func messageAttempts(headers amqp.Table) int {
	switch value := headers[HeaderAttempt].(type) {
	case int32:
		return int(value)
	case int64:
		return int(value)
	case int:
		return value
	default:
		return 0
	}
}
