// Package common define... Well, commons.
package common

const (
	ArchiveAbortPath        = "/archives/{archiveId}/abort"
	ArchiveAuthContinuePath = "/archives/{archiveId}/auth/continue"
	ArchiveAuthPath         = "/archives/{archiveId}/auth"

	ArchivePath  = "/archives/{archiveId}"
	ArchivesPath = "/archives"

	PagesPath = "/archives/{archiveId}/pages"

	SnapshotPath       = "/archives/{archiveId}/snapshots/{snapshotId}"
	SnapshotReplayPath = "/archives/{archiveId}/snapshots/{snapshotId}/replay"

	WACZPath = "/archives/{archiveId}/wacz"

	HealthLivePath  = "/health/live"
	HealthReadyPath = "/health/ready"

	ReplayPath       = "/replay"
	ReplayAssetsPath = "/replay/assets/*"

	SearchPath = "/search"

	SnapshotPathSegment = "/snapshots/"
	ReplayPathSegment   = "/replay"

	ArchivePathPrefix = "/archives/"

	ArchiveAbortSuffix        = "/abort"
	ArchiveAuthContinueSuffix = "/auth/continue"
	ArchiveAuthPathSuffix     = "/auth"
	PagesPathSuffix           = "/pages"
	WACZPathSuffix            = "/wacz"

	ArchiveIDParameter  = "archiveId"
	SnapshotIDParameter = "snapshotId"
)
