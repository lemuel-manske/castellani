// Package common define... Well, commons.
package common

const (
	ArchiveAuthContinuePath = "/archives/{archiveId}/auth/continue"
	ArchiveAuthPath         = "/archives/{archiveId}/auth"
	ArchivePath             = "/archives/{archiveId}"
	ArchivesPath            = "/archives"
	HealthLivePath          = "/health/live"
	HealthReadyPath         = "/health/ready"
	PagesPath               = "/archives/{archiveId}/pages"
	SearchPath              = "/search"
	SessionPath             = "/sessions/{sessionId}"
	SessionBrowserPath      = "/sessions/{sessionId}/browser"
	SessionVNCPath          = "/sessions/{sessionId}/vnc/{path:path}"
	SessionsPath            = "/sessions"
	SnapshotPath            = "/archives/{archiveId}/snapshots/{snapshotId}"
	WACZPath                = "/archives/{archiveId}/wacz"

	ArchiveAuthPathSuffix     = "/auth"
	ArchiveAuthContinueSuffix = "/auth/continue"
	ArchivePathPrefix         = "/archives/"
	SessionPathPrefix         = "/sessions/"

	SnapshotPathSegment = "/snapshots/"

	PagesPathSuffix = "/pages"
	WACZPathSuffix  = "/wacz"

	ArchiveIDParameter  = "archiveId"
	SessionIDParameter  = "sessionId"
	SnapshotIDParameter = "snapshotId"
)
