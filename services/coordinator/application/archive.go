package application

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"

	"github.com/lemuel-manske/castellani/services/coordinator/domain"
)

func (a *Application) SubmitArchive(
	ctx context.Context,
	key string,
	submission domain.Submission,
) (AcceptedArchive, error) {
	if err := submission.Validate(); err != nil {
		return AcceptedArchive{}, SubmissionValidationError{
			cause: err,
		}
	}

	fingerprint, err := submission.Fingerprint()

	if err != nil {
		return AcceptedArchive{}, err
	}

	admission := Admission{
		Key:         key,
		Fingerprint: fingerprint,
		Submission:  submission,
	}

	accepted, err := a.repository.Admit(ctx, admission)

	if errors.Is(err, ErrIdempotencyConflict) {
		return AcceptedArchive{}, ErrIdempotencyConflict
	}

	return AcceptedArchive{
		ArchiveID: accepted.ArchiveID,
	}, err
}

func (a *Application) AbortArchive(ctx context.Context, id string) error {
	archive, err := a.repository.Find(ctx, id)

	if errors.Is(err, ErrArchiveNotFound) {
		return ErrArchiveNotFound
	}

	if err != nil {
		return err
	}

	if archive.Decision == domain.DecisionCompensate {
		return nil
	}

	if archive.Decision != domain.DecisionNone {
		return ErrArchiveNotAbortable
	}

	digest := sha256.Sum256([]byte("archive-abort:" + id))

	return a.HandleEvent(ctx, domain.Event{
		MessageID: hex.EncodeToString(digest[:]),
		ArchiveID: id,
		Type:      domain.EventArchiveAbortRequested,
	})
}

func (a *Application) GetArchive(ctx context.Context, id string) (domain.Archive, error) {
	archive, err := a.repository.Find(ctx, id)

	if errors.Is(err, ErrArchiveNotFound) {
		return domain.Archive{}, ErrArchiveNotFound
	}

	return archive, err
}
