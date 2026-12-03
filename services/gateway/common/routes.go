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

	SessionBrowserPath = "/sessions/{sessionId}/browser"
	SessionPath        = "/sessions/{sessionId}"
	SessionVNCPath     = "/sessions/{sessionId}/vnc/{path:path}"
	SessionsPath       = "/sessions"

	SnapshotPathSegment = "/snapshots/"
	ReplayPathSegment   = "/replay"

	ArchivePathPrefix = "/archives/"
	SessionPathPrefix = "/sessions/"

	ArchiveAbortSuffix        = "/abort"
	ArchiveAuthContinueSuffix = "/auth/continue"
	ArchiveAuthPathSuffix     = "/auth"
	PagesPathSuffix           = "/pages"
	WACZPathSuffix            = "/wacz"

	ArchiveIDParameter  = "archiveId"
	SessionIDParameter  = "sessionId"
	SnapshotIDParameter = "snapshotId"
)
