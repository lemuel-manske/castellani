//go:build integration

package main

import (
	"encoding/json"
	"testing"
	"time"

	coordinatordb "github.com/lemuel-manske/castellani/services/coordinator/adapters/persistence/dynamodb"
	"github.com/lemuel-manske/castellani/services/coordinator/application"
	"github.com/lemuel-manske/castellani/services/coordinator/contracts"
	"github.com/lemuel-manske/castellani/services/coordinator/domain"
	"github.com/lemuel-manske/castellani/services/coordinator/internal/testutil"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

type reconciliationFixture struct {
	app    *application.Application
	outbox *coordinatordb.DynamoOutboxRepository
}

type decisionMessages struct {
	publications  []contracts.ArchivePublicationDecidedEnvelope
	compensations []contracts.ArchiveCompensationDecidedEnvelope
}

func newReconciliationFixture(t *testing.T) *reconciliationFixture {
	t.Helper()

	infrastructure := testutil.NewInfrastructure(t)
	repository := coordinatordb.NewDynamoArchiveRepository(infrastructure.DynamoDB)

	return &reconciliationFixture{
		app:    application.NewApplication(repository),
		outbox: coordinatordb.NewDynamoOutboxRepository(infrastructure.DynamoDB),
	}
}

func (f *reconciliationFixture) admit(t *testing.T) string {
	t.Helper()

	accepted, err := f.app.SubmitArchive(
		t.Context(),
		"reconciliation-key",
		domain.Submission{SeedURL: "https://example.org/"},
	)

	require.NoError(t, err)

	return accepted.ArchiveID
}

func (f *reconciliationFixture) handle(t *testing.T, messageID string, event domain.Event) {
	t.Helper()

	event.MessageID = messageID

	require.NoError(t, f.app.HandleEvent(t.Context(), event))
}

func (f *reconciliationFixture) archive(t *testing.T, archiveID string) domain.Archive {
	t.Helper()

	archive, err := f.app.GetArchive(t.Context(), archiveID)

	require.NoError(t, err)

	return archive
}

func (f *reconciliationFixture) drainOutbox(t *testing.T) []application.Message {
	t.Helper()

	messages := make([]application.Message, 0)

	for {
		message, found, err := f.outbox.Claim(t.Context(), time.Minute)

		require.NoError(t, err)

		if !found {
			return messages
		}

		messages = append(messages, message)

		require.NoError(t, f.outbox.Confirm(t.Context(), message))
	}
}

func parseDecisions(t *testing.T, messages []application.Message) decisionMessages {
	t.Helper()

	decisions := decisionMessages{}

	for _, message := range messages {
		switch message.Type {
		case domain.CommandPublicationDecided:
			var envelope contracts.ArchivePublicationDecidedEnvelope

			require.NoError(t, json.Unmarshal(message.Payload, &envelope))

			decisions.publications = append(decisions.publications, envelope)

		case domain.CommandCompensationDecided:
			var envelope contracts.ArchiveCompensationDecidedEnvelope

			require.NoError(t, json.Unmarshal(message.Payload, &envelope))

			decisions.compensations = append(decisions.compensations, envelope)
		}
	}

	return decisions
}

func TestCoordinator_DecisionReconciliation_ConvergesOnOnePublicationDecision(t *testing.T) {
	cases := []struct {
		name   string
		first  domain.Event
		second domain.Event
	}{
		{
			name: "prepared then completed",
			first: domain.Event{
				Type:           domain.EventArchivePrepared,
				ManifestDigest: "manifest-1",
				PackageDigest:  "package-1",
			},
			second: domain.Event{
				Type:           domain.EventCrawlCompleted,
				ManifestDigest: "manifest-1",
				SeedSucceeded:  true,
				Captured:       3,
			},
		},
		{
			name: "completed then prepared",
			first: domain.Event{
				Type:           domain.EventCrawlCompleted,
				ManifestDigest: "manifest-1",
				SeedSucceeded:  true,
				Captured:       3,
			},
			second: domain.Event{
				Type:           domain.EventArchivePrepared,
				ManifestDigest: "manifest-1",
				PackageDigest:  "package-1",
			},
		},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			fixture := newReconciliationFixture(t)
			archiveID := fixture.admit(t)

			fixture.handle(t, "msg-1", tc.first)
			fixture.handle(t, "msg-2", tc.second)

			archive := fixture.archive(t, archiveID)

			assert.Equal(t, domain.DecisionPublish, archive.Decision)
			assert.Equal(t, 1, archive.DecisionVersion)
			assert.Equal(t, domain.StatusFinalizing, archive.Status)
			assert.Equal(t, "manifest-1", archive.ManifestDigest)
			assert.Equal(t, "package-1", archive.PackageDigest)

			decisions := parseDecisions(t, fixture.drainOutbox(t))

			require.Len(t, decisions.publications, 1)
			assert.Equal(t, archiveID, decisions.publications[0].Payload.ArchiveID)
			assert.Equal(t, 1, decisions.publications[0].Payload.DecisionVersion)
			assert.Equal(t, "package-1", decisions.publications[0].Payload.PackageDigest)
			assert.Empty(t, decisions.compensations)

			fixture.handle(t, "msg-1", tc.first)
			fixture.handle(t, "msg-2", tc.second)

			decisions = parseDecisions(t, fixture.drainOutbox(t))

			assert.Empty(t, decisions.publications)
			assert.Empty(t, decisions.compensations)
		})
	}
}

func TestCoordinator_ManifestMismatch_CompensatesBeforePublication(t *testing.T) {
	cases := []struct {
		name   string
		first  domain.Event
		second domain.Event
	}{
		{
			name: "prepared manifest differs from completed crawl",
			first: domain.Event{
				Type:           domain.EventCrawlCompleted,
				ManifestDigest: "manifest-1",
				SeedSucceeded:  true,
				Captured:       3,
			},
			second: domain.Event{
				Type:           domain.EventArchivePrepared,
				ManifestDigest: "manifest-2",
				PackageDigest:  "package-1",
			},
		},
		{
			name: "completed manifest differs from prepared package",
			first: domain.Event{
				Type:           domain.EventArchivePrepared,
				ManifestDigest: "manifest-1",
				PackageDigest:  "package-1",
			},
			second: domain.Event{
				Type:           domain.EventCrawlCompleted,
				ManifestDigest: "manifest-2",
				SeedSucceeded:  true,
				Captured:       3,
			},
		},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			fixture := newReconciliationFixture(t)
			archiveID := fixture.admit(t)

			fixture.handle(t, "msg-1", tc.first)
			fixture.handle(t, "msg-2", tc.second)

			archive := fixture.archive(t, archiveID)

			assert.Equal(t, domain.DecisionCompensate, archive.Decision)
			assert.Equal(t, 1, archive.DecisionVersion)
			assert.Equal(t, domain.StatusCompensating, archive.Status)

			decisions := parseDecisions(t, fixture.drainOutbox(t))

			require.Len(t, decisions.compensations, 1)
			assert.Equal(t, archiveID, decisions.compensations[0].Payload.ArchiveID)
			assert.Equal(t, 1, decisions.compensations[0].Payload.DecisionVersion)
			assert.Equal(t, "manifest-mismatch", decisions.compensations[0].Payload.ReasonCode)
			assert.Empty(t, decisions.publications)
		})
	}
}

func TestCoordinator_StalledDecisionRecovery_ReschedulesTheDecision(t *testing.T) {
	t.Run("publication", func(t *testing.T) {
		fixture := newReconciliationFixture(t)
		fixture.admit(t)

		fixture.handle(t, "msg-1", domain.Event{
			Type:           domain.EventCrawlCompleted,
			ManifestDigest: "manifest-1",
			SeedSucceeded:  true,
		})
		fixture.handle(t, "msg-2", domain.Event{
			Type:           domain.EventArchivePrepared,
			ManifestDigest: "manifest-1",
			PackageDigest:  "package-1",
		})

		fixture.drainOutbox(t)

		reconciled, err := fixture.app.ReconcileStalled(t.Context(), time.Microsecond)

		require.NoError(t, err)
		assert.Equal(t, 1, reconciled)

		decisions := parseDecisions(t, fixture.drainOutbox(t))

		require.Len(t, decisions.publications, 1)
		assert.Equal(t, 1, decisions.publications[0].Payload.DecisionVersion)
		assert.Equal(t, "package-1", decisions.publications[0].Payload.PackageDigest)
	})

	t.Run("compensation", func(t *testing.T) {
		fixture := newReconciliationFixture(t)
		fixture.admit(t)

		fixture.handle(t, "msg-1", domain.Event{
			Type:           domain.EventCrawlCompleted,
			ManifestDigest: "manifest-1",
			SeedSucceeded:  false,
		})

		fixture.drainOutbox(t)

		reconciled, err := fixture.app.ReconcileStalled(t.Context(), time.Microsecond)

		require.NoError(t, err)
		assert.Equal(t, 1, reconciled)

		decisions := parseDecisions(t, fixture.drainOutbox(t))

		require.Len(t, decisions.compensations, 1)
		assert.Equal(t, 1, decisions.compensations[0].Payload.DecisionVersion)
		assert.Equal(t, "reconciliation", decisions.compensations[0].Payload.ReasonCode)
	})
}
