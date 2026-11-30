package rabbitmq

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"

	"github.com/lemuel-manske/castellani/services/coordinator/domain"
	amqp "github.com/rabbitmq/amqp091-go"
)

const (
	ReasonDecodeFailed          = "DECODE_FAILED"
	ReasonInvalidEvent          = "INVALID_EVENT"
	ReasonDeliveryAttemptsSpent = "DELIVERY_ATTEMPTS_EXHAUSTED"
)

type deadLetterEnvelope struct {
	MessageID string `json:"messageId"`
	Type      string `json:"type"`
	Payload   struct {
		ArchiveID string `json:"archiveId"`
	} `json:"payload"`
}

func deadLetterFromDelivery(
	delivery amqp.Delivery,
	reasonCode string,
) domain.DeadLetter {
	var wire deadLetterEnvelope

	_ = json.Unmarshal(delivery.Body, &wire)

	messageID := wire.MessageID

	if messageID == "" {
		messageID = delivery.MessageId
	}

	if messageID == "" {
		messageID = digestMessageID(delivery.Body)
	}

	messageType := wire.Type

	if messageType == "" {
		messageType = delivery.RoutingKey
	}

	return domain.DeadLetter{
		MessageID:  messageID,
		Type:       messageType,
		ArchiveID:  wire.Payload.ArchiveID,
		ReasonCode: reasonCode,
	}
}

func deadLetterFromEvent(event domain.Event, reasonCode string) domain.DeadLetter {
	return domain.DeadLetter{
		MessageID:  event.MessageID,
		Type:       event.Type,
		ArchiveID:  event.ArchiveID,
		ReasonCode: reasonCode,
	}
}

func digestMessageID(body []byte) string {
	digest := sha256.Sum256(body)

	return "dead-" + hex.EncodeToString(digest[:])
}
