package application

import (
	"context"
	"errors"

	"github.com/lemuel-manske/castellani/services/coordinator/domain"
)

func (a *Application) AccountDeadLetter(
	ctx context.Context,
	deadLetter domain.DeadLetter,
) error {
	recorded, err := a.deadLetters.Record(ctx, deadLetter)

	if err != nil {
		return err
	}

	if recorded.Status == domain.DeadLetterReconciled {
		return nil
	}

	if deadLetter.ArchiveID == "" {
		return nil
	}

	archive, err := a.repository.Find(ctx, deadLetter.ArchiveID)

	if errors.Is(err, ErrArchiveNotFound) {
		return nil
	}

	if err != nil {
		return err
	}

	effect, recoverable := recoveryEffect(archive)

	if !recoverable {
		return nil
	}

	err = a.repository.ScheduleRecovery(
		ctx,
		archive,
		effect,
	)

	if errors.Is(err, ErrRevisionConflict) {
		return nil
	}

	if err != nil {
		return err
	}

	return a.deadLetters.Resolve(ctx, recorded.MessageID)
}
