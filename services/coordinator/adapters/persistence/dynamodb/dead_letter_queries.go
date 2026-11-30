package dynamodb

import (
	"context"
	"fmt"
	"strconv"
	"time"

	"github.com/aws/aws-sdk-go-v2/aws"
	"github.com/aws/aws-sdk-go-v2/service/dynamodb"
	"github.com/aws/aws-sdk-go-v2/service/dynamodb/types"
	"github.com/lemuel-manske/castellani/services/coordinator/domain"
	"github.com/lemuel-manske/castellani/services/coordinator/topology"
)

func getDeadLetter(
	ctx context.Context,
	client *dynamodb.Client,
	messageID string,
) (map[string]types.AttributeValue, bool, error) {
	response, err := client.GetItem(ctx, &dynamodb.GetItemInput{
		TableName:      aws.String(topology.DeadLettersTable),
		ConsistentRead: aws.Bool(true),
		Key: map[string]types.AttributeValue{
			"messageId": &types.AttributeValueMemberS{
				Value: messageID,
			},
		},
	})

	if err != nil {
		return nil, false, fmt.Errorf("read dead letter: %w", err)
	}

	if len(response.Item) == 0 {
		return nil, false, nil
	}

	return response.Item, true, nil
}

func putDeadLetter(
	ctx context.Context,
	client *dynamodb.Client,
	deadLetter domain.DeadLetter,
) error {
	item := map[string]types.AttributeValue{
		"messageId": &types.AttributeValueMemberS{
			Value: deadLetter.MessageID,
		},
		"type": &types.AttributeValueMemberS{
			Value: deadLetter.Type,
		},
		"reasonCode": &types.AttributeValueMemberS{
			Value: deadLetter.ReasonCode,
		},
		"recordedAt": &types.AttributeValueMemberN{
			Value: strconv.FormatInt(deadLetter.RecordedAt.Unix(), 10),
		},
		"status": &types.AttributeValueMemberS{
			Value: deadLetter.Status,
		},
	}

	if deadLetter.ArchiveID != "" {
		item["archiveId"] = &types.AttributeValueMemberS{
			Value: deadLetter.ArchiveID,
		}
	}

	_, err := client.PutItem(ctx, &dynamodb.PutItemInput{
		TableName:           aws.String(topology.DeadLettersTable),
		ConditionExpression: aws.String("attribute_not_exists(messageId)"),
		Item:                item,
	})

	return err
}

func resolveDeadLetter(
	ctx context.Context,
	client *dynamodb.Client,
	messageID string,
) error {
	_, err := client.UpdateItem(ctx, &dynamodb.UpdateItemInput{
		TableName: aws.String(topology.DeadLettersTable),
		Key: map[string]types.AttributeValue{
			"messageId": &types.AttributeValueMemberS{
				Value: messageID,
			},
		},
		ConditionExpression: aws.String("#status = :pending"),
		UpdateExpression:    aws.String("SET #status = :reconciled, reconciledAt = :now"),
		ExpressionAttributeNames: map[string]string{
			"#status": "status",
		},
		ExpressionAttributeValues: map[string]types.AttributeValue{
			":pending": &types.AttributeValueMemberS{
				Value: domain.DeadLetterPending,
			},
			":reconciled": &types.AttributeValueMemberS{
				Value: domain.DeadLetterReconciled,
			},
			":now": &types.AttributeValueMemberN{
				Value: strconv.FormatInt(time.Now().UTC().Unix(), 10),
			},
		},
	})

	return err
}
