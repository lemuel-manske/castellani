package archiveapi

import (
	"net/http"

	"github.com/go-chi/chi/v5"
	"github.com/lemuel-manske/castellani/libs/httpx"
	"github.com/lemuel-manske/castellani/services/gateway/api/params"
	"github.com/lemuel-manske/castellani/services/gateway/api/response"
	"github.com/lemuel-manske/castellani/services/gateway/application"
	"github.com/lemuel-manske/castellani/services/gateway/common"
)

type MetadataHandler struct {
	app application.Application
}

func NewMetadataHandler(app application.Application) MetadataHandler {
	return MetadataHandler{
		app: app,
	}
}

func (h MetadataHandler) GetAuthWait(w http.ResponseWriter, r *http.Request) {
	id := chi.URLParam(r, common.ArchiveIDParameter)

	if !httpx.ValidPathSegment(id) {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-archive-id",
			"Invalid Archive ID",
			"Invalid archive ID.",
		))

		return
	}

	result, err := h.app.GetAuthWait(r.Context(), id)

	if err != nil {
		response.WriteDependencyError(
			w,
			r,
			err,
			"Capture",
			"Capture could not report the authentication wait.",
		)

		return
	}

	httpx.JSON(
		w,
		http.StatusOK,
		result,
	)
}

func (h MetadataHandler) ContinueAuthWait(w http.ResponseWriter, r *http.Request) {
	id := chi.URLParam(r, common.ArchiveIDParameter)

	if !httpx.ValidPathSegment(id) {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-archive-id",
			"Invalid Archive ID",
			"Invalid archive ID.",
		))

		return
	}

	if err := h.app.ContinueAuthWait(r.Context(), id); err != nil {
		response.WriteDependencyError(
			w,
			r,
			err,
			"Capture",
			"Capture could not close the authentication wait.",
		)

		return
	}

	w.WriteHeader(http.StatusNoContent)
}

func (h MetadataHandler) Pages(w http.ResponseWriter, r *http.Request) {
	id := chi.URLParam(r, common.ArchiveIDParameter)

	if !httpx.ValidPathSegment(id) {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-archive-id",
			"Invalid Archive ID",
			"Invalid archive ID.",
		))

		return
	}

	if err := h.app.RequirePublishedArchive(r.Context(), id); err != nil {
		if response.WritePublicationError(
			w,
			r,
			err,
		) {
			return
		}

		response.WriteDependencyError(
			w,
			r,
			err,
			"Coordinator",
			"Coordinator returned invalid archive status.",
		)

		return
	}

	pagination, err := params.Pagination(r.URL.Query())

	if err != nil {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-pagination",
			"Invalid Pagination",
			err.Error(),
		))

		return
	}

	result, err := h.app.ListPages(
		r.Context(),
		id,
		pagination,
	)

	if err != nil {
		response.WriteDependencyError(
			w,
			r,
			err,
			"Capture",
			"Capture returned invalid page metadata.",
		)

		return
	}

	httpx.JSON(
		w,
		http.StatusOK,
		result,
	)
}

func (h MetadataHandler) Snapshot(w http.ResponseWriter, r *http.Request) {
	archiveID := chi.URLParam(r, common.ArchiveIDParameter)
	snapshotID := chi.URLParam(r, common.SnapshotIDParameter)

	if !httpx.ValidPathSegment(archiveID) || !httpx.ValidPathSegment(snapshotID) {
		httpx.WriteProblem(w, httpx.NewProblem(
			r,
			http.StatusBadRequest,
			"invalid-snapshot-id",
			"Invalid Snapshot ID",
			"Invalid archive or snapshot ID.",
		))

		return
	}

	if err := h.app.RequirePublishedArchive(r.Context(), archiveID); err != nil {
		if response.WritePublicationError(
			w,
			r,
			err,
		) {
			return
		}

		response.WriteDependencyError(
			w,
			r,
			err,
			"Coordinator",
			"Coordinator returned invalid archive status.",
		)

		return
	}

	result, err := h.app.GetSnapshot(
		r.Context(),
		archiveID,
		snapshotID,
	)

	if err != nil {
		response.WriteDependencyError(
			w,
			r,
			err,
			"Capture",
			"Capture returned invalid snapshot metadata.",
		)

		return
	}

	httpx.JSON(
		w,
		http.StatusOK,
		result,
	)
}
