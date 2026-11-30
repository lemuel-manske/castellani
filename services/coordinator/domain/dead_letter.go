package domain

import "time"

const (
	DeadLetterPending    = "PENDING"
	DeadLetterReconciled = "RECONCILED"
)

type DeadLetter struct {
	MessageID    string
	Type         string
	ArchiveID    string
	ReasonCode   string
	RecordedAt   time.Time
	Status       string
	ReconciledAt time.Time
}
