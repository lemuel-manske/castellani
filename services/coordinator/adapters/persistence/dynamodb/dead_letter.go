package dynamodb

import (
	"context"
	"errors"
	"fmt"
	"time"

	"github.com/aws/aws-sdk-go-v2/service/dynamodb"
	"github.com/aws/aws-sdk-go-v2/service/dynamodb/types"
	"github.com/lemuel-manske/castellani/services/coordinator/domain"
)

type DynamoDeadLetterRepository struct {
	client *dynamodb.Client
}

func NewDynamoDeadLetterRepository(client *dynamodb.Client) *DynamoDeadLetterRepository {
	return &DynamoDeadLetterRepository{
		client: client,
	}
}

func (r *DynamoDeadLetterRepository) Record(
	ctx context.Context,
	deadLetter domain.DeadLetter,
) (domain.DeadLetter, error) {
	if deadLetter.MessageID == "" {
		return domain.DeadLetter{}, errors.New("dead letter message id is required")
	}

	recorded := domain.DeadLetter{
		MessageID:  deadLetter.MessageID,
		Type:       deadLetter.Type,
		ArchiveID:  deadLetter.ArchiveID,
		ReasonCode: deadLetter.ReasonCode,
		RecordedAt: time.Now().UTC(),
		Status:     domain.DeadLetterPending,
	}

	err := putDeadLetter(
		ctx,
		r.client,
		recorded,
	)

	if err == nil {
		return recorded, nil
	}

	var failed *types.ConditionalCheckFailedException

	if !errors.As(err, &failed) {
		return domain.DeadLetter{}, fmt.Errorf("record dead letter: %w", err)
	}

	existing, found, err := r.Find(ctx, deadLetter.MessageID)

	if err != nil {
		return domain.DeadLetter{}, err
	}

	if !found {
		return domain.DeadLetter{}, errors.New("dead letter record disappeared")
	}

	return existing, nil
}

func (r *DynamoDeadLetterRepository) Find(
	ctx context.Context,
	messageID string,
) (domain.DeadLetter, bool, error) {
	item, found, err := getDeadLetter(
		ctx,
		r.client,
		messageID,
	)

	if err != nil {
		return domain.DeadLetter{}, false, err
	}

	if !found {
		return domain.DeadLetter{}, false, nil
	}

	deadLetter := domain.DeadLetter{
		MessageID:  messageID,
		Type:       stringValue(item["type"]),
		ArchiveID:  stringValue(item["archiveId"]),
		ReasonCode: stringValue(item["reasonCode"]),
		RecordedAt: time.Unix(
			int64(numberValue(item["recordedAt"])),
			0,
		).UTC(),
		Status: stringValue(item["status"]),
	}

	if reconciledAt := numberValue(item["reconciledAt"]); reconciledAt != 0 {
		deadLetter.ReconciledAt = time.Unix(int64(reconciledAt), 0).UTC()
	}

	return deadLetter, true, nil
}

func (r *DynamoDeadLetterRepository) Resolve(ctx context.Context, messageID string) error {
	err := resolveDeadLetter(
		ctx,
		r.client,
		messageID,
	)

	if err == nil {
		return nil
	}

	var failed *types.ConditionalCheckFailedException

	if !errors.As(err, &failed) {
		return fmt.Errorf("resolve dead letter: %w", err)
	}

	deadLetter, found, err := r.Find(ctx, messageID)

	if err != nil {
		return err
	}

	if found && deadLetter.Status == domain.DeadLetterReconciled {
		return nil
	}

	return errors.New("dead letter is not pending")
}
