package rabbitmq

import (
	"context"
	"errors"
	"fmt"
	"time"

	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/codes"
	"go.opentelemetry.io/otel/propagation"
	"go.opentelemetry.io/otel/trace"

	"github.com/lemuel-manske/castellani/services/coordinator/application"
	"github.com/lemuel-manske/castellani/services/coordinator/domain"
	"github.com/lemuel-manske/castellani/services/coordinator/topology"
	amqp "github.com/rabbitmq/amqp091-go"
)

const publishTimeout = 15 * time.Second

func (p *RabbitPublisher) Publish(ctx context.Context, message application.Message) error {
	ctx = propagation.TraceContext{}.Extract(ctx, propagation.MapCarrier{
		"traceparent": message.TraceParent,
		"tracestate":  message.TraceState,
	})

	publishing := amqp.Publishing{
		DeliveryMode: amqp.Persistent,
		ContentType:  "application/json",
		MessageId:    message.ID,
		Body:         message.Payload,
	}

	return p.publish(
		ctx,
		topology.EventsExchange,
		message.Type,
		publishing,
	)
}

func (p *RabbitPublisher) PublishRetry(
	ctx context.Context,
	event domain.Event,
	payload []byte,
	attempt int,
) error {
	publishing := amqp.Publishing{
		DeliveryMode: amqp.Persistent,
		ContentType:  "application/json",
		MessageId:    event.MessageID,
		Body:         payload,
		Headers: amqp.Table{
			HeaderAttempt: int32(attempt),
		},
	}

	return p.publish(
		ctx,
		topology.RetryExchange,
		event.Type,
		publishing,
	)
}

func (p *RabbitPublisher) publish(
	ctx context.Context,
	exchange, routingKey string,
	message amqp.Publishing,
) (result error) {
	ctx, span := otel.Tracer("castellani.rabbitmq").Start(
		ctx,
		"rabbitmq.publish",
		trace.WithSpanKind(trace.SpanKindProducer),
		trace.WithAttributes(
			attribute.String("messaging.system", "rabbitmq"),
			attribute.String("messaging.destination.name", exchange),
			attribute.String("messaging.message.id", message.MessageId),
		),
	)
	defer func() {
		if result != nil {
			span.SetStatus(codes.Error, "publish failed")
		}
		span.End()
	}()

	if message.Headers == nil {
		message.Headers = amqp.Table{}
	}
	carrier := traceCarrier(message.Headers)
	otel.GetTextMapPropagator().Inject(ctx, carrier)

	connection, err := amqp.Dial(p.url)

	if err != nil {
		return fmt.Errorf("connect RabbitMQ: %w", err)
	}
	defer connection.Close()

	channel, err := connection.Channel()

	if err != nil {
		return fmt.Errorf("open RabbitMQ channel: %w", err)
	}
	defer channel.Close()

	if err = channel.Confirm(false); err != nil {
		return fmt.Errorf("enable publisher confirms: %w", err)
	}

	confirms := channel.NotifyPublish(make(chan amqp.Confirmation, 1))
	returns := channel.NotifyReturn(make(chan amqp.Return, 1))

	deadline, cancel := context.WithTimeout(ctx, publishTimeout)
	defer cancel()

	err = channel.PublishWithContext(
		deadline,
		exchange,
		routingKey,
		true,
		false,
		message,
	)

	if err != nil {
		return fmt.Errorf("publish message: %w", err)
	}

	select {
	case returned := <-returns:
		return fmt.Errorf(
			"unroutable message %s: %s",
			message.MessageId,
			returned.ReplyText,
		)
	case confirm, ok := <-confirms:
		if !ok || !confirm.Ack {
			return errors.New("publisher did not confirm delivery")
		}

		select {
		case returned := <-returns:
			return fmt.Errorf(
				"unroutable message %s: %s",
				message.MessageId,
				returned.ReplyText,
			)
		default:
		}

		return nil
	case <-deadline.Done():
		return deadline.Err()
	}
}
