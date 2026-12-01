package archive

const (
	awsRegion          = "us-east-1"
	awsAccessKeyID     = "test"
	awsSecretAccessKey = "test"

	coordinatorArchivesTable     = "coordinator_archives"
	coordinatorSubmissionsTable  = "coordinator_submissions"
	coordinatorOutboxTable       = "coordinator_outbox"
	coordinatorInboxTable        = "coordinator_inbox"
	coordinatorDeadLettersTable  = "coordinator_dead_letters"
	captureRunsTable             = "capture_runs"
	captureFrontierTable         = "capture_frontier"
	captureOutboxTable           = "capture_outbox"
	captureSnapshotsTable        = "capture_snapshots"
	captureDeadLettersTable      = "capture_dead_letters"
	captureSessionsTable         = "capture_sessions"
	searchIndexingLedgerTable    = "search_indexing_ledger"
	searchPublicationLedgerTable = "search_publication_ledger"
	searchOutboxTable            = "search_outbox"
	searchManifestLedgerTable    = "search_manifest_ledger"
	searchDeadLettersTable       = "search_dead_letters"

	archiveArtifactsBucket = "castellani-archive-artifacts"
	archiveManifestsBucket = "castellani-archive-manifests"
	searchIndexName        = "archive-pages-v1"
)
