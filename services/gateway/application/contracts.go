package application

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
)

const (
	ArchiveStatusAccepted     = "ACCEPTED"
	ArchiveStatusCompensating = "COMPENSATING"
	ArchiveStatusFinalizing   = "FINALIZING"
	ArchiveStatusRunning      = "RUNNING"
	AuthWaitStatus            = "WAITING_FOR_AUTH"
)

type AuthWait struct {
	ArchiveID      string         `json:"archiveId"`
	Status         string         `json:"status" enum:"NONE,WAITING_FOR_AUTH"`
	AuthGeneration int            `json:"authGeneration" minimum:"0"`
	SeedURL        string         `json:"seedUrl"`
	Pages          []AuthWaitPage `json:"pages" nullable:"false"`
	Choices        []string       `json:"choices" enum:"RENEW,CONTINUE"`
}

type AuthWaitPage struct {
	URL        string `json:"url"`
	ReasonCode string `json:"reasonCode"`
}

type Pagination struct {
	Limit  *int
	Cursor string
}

type SearchQuery struct {
	Text         string
	CollectionID string
	ArchiveID    string
	SnapshotID   string
	CapturedFrom string
	CapturedTo   string
	Pagination   Pagination
}

type ArchiveRequest struct {
	SeedURL           string          `json:"seedUrl" format:"uri"`
	CollectionID      string          `json:"collectionId,omitempty"`
	MaxDepth          *int            `json:"maxDepth" minimum:"0" nullable:"false"`
	MaxPages          *int            `json:"maxPages" minimum:"1" nullable:"false"`
	AllowedOrigins    []string        `json:"allowedOrigins,omitempty" uniqueItems:"true" nullable:"false" doc:"Optional additional navigation origin URIs; the seed origin is permitted by default."`
	NormalizerVersion *string         `json:"normalizerVersion,omitempty" enum:"v1" default:"v1"`
	BrowserSession    *BrowserSession `json:"browserSession,omitempty" nullable:"false"`
}

type BrowserSession struct {
	Cookies []BrowserCookie `json:"cookies" minItems:"1" maxItems:"32" nullable:"false"`
}

type BrowserCookie struct {
	Name           string   `json:"name" maxLength:"4096"`
	Value          string   `json:"value" maxLength:"4096"`
	Domain         string   `json:"domain" minLength:"1" maxLength:"253"`
	Path           string   `json:"path" minLength:"1" maxLength:"1024"`
	Secure         bool     `json:"secure"`
	HTTPOnly       bool     `json:"httpOnly"`
	SameSite       string   `json:"sameSite" enum:"unspecified,no_restriction,lax,strict"`
	ExpirationDate *float64 `json:"expirationDate,omitempty"`
}

func (c *BrowserCookie) UnmarshalJSON(raw []byte) error {
	type cookie BrowserCookie

	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()

	return decoder.Decode((*cookie)(c))
}

type BrowserAuthRefresh struct {
	BrowserSession
	AuthGeneration *int `json:"authGeneration" minimum:"0" nullable:"false"`
}

type BrowserAuthCapture interface {
	StageBrowserAuth(
		context.Context,
		string,
		string,
		BrowserSession,
	) (string, error)

	RefreshBrowserAuth(
		context.Context,
		string,
		BrowserAuthRefresh,
	) error
}

type WACZOptions struct {
	MetadataOnly   bool
	Range, IfRange string
}

type WACZ struct {
	Body          io.ReadCloser
	Partial       bool
	AcceptRanges  string
	ContentRange  string
	ETag          string
	LastModified  string
	ContentLength string
}

type Pages struct {
	Items      []PageOutcome `json:"items" nullable:"false"`
	NextCursor *string       `json:"nextCursor,omitempty"`
}

type PageOutcome struct {
	_                struct{}  `additionalProperties:"true"`
	URL              string    `json:"url"`
	Status           string    `json:"status" enum:"PENDING,RUNNING,WAITING_FOR_AUTH,CAPTURED,FAILED"`
	SnapshotID       *string   `json:"snapshotId,omitempty"`
	ErrorCode        *string   `json:"errorCode,omitempty"`
	CapturedAt       *string   `json:"capturedAt,omitempty" format:"date-time"`
	OutcomeCode      *string   `json:"outcomeCode,omitempty" enum:"CAPTURED,AUTH_BLOCKED,UNSUPPORTED_CONTENT,PARTIAL_CAPTURE,CAPTURE_FAILED" doc:"Durable page outcome classification, independent of the task status."`
	MissingResources *[]string `json:"missingResources,omitempty" nullable:"false" doc:"Resource URLs that were blocked or missing during a partial capture."`
}

type Snapshot struct {
	ArchiveID   string `json:"archiveId"`
	SnapshotID  string `json:"snapshotId"`
	URL         string `json:"url"`
	FinalURL    string `json:"finalUrl,omitempty"`
	CapturedAt  string `json:"capturedAt" format:"date-time"`
	ContentType string `json:"contentType,omitempty"`
}

type SearchResults struct {
	Results    []SearchResult `json:"results" nullable:"false"`
	NextCursor *string        `json:"nextCursor,omitempty"`
}

type SearchResult struct {
	_            struct{} `additionalProperties:"true"`
	CollectionID *string  `json:"collectionId,omitempty"`
	ArchiveID    string   `json:"archiveId"`
	SnapshotID   string   `json:"snapshotId"`
	URL          string   `json:"url"`
	CapturedAt   string   `json:"capturedAt" format:"date-time"`
	Title        *string  `json:"title,omitempty"`
	Snippet      string   `json:"snippet" doc:"Plain text or escaped snippet; never trusted raw HTML."`
	Score        *float64 `json:"score,omitempty"`
}

type ArchiveAccepted struct {
	ArchiveID string `json:"archiveId"`
	Status    string `json:"status" enum:"ACCEPTED"`
	StatusURL string `json:"statusUrl"`
}

type ArchiveStatus struct {
	_         struct{} `additionalProperties:"true"`
	ArchiveID string   `json:"archiveId"`
	Status    string   `json:"status" enum:"ACCEPTED,RUNNING,WAITING_FOR_AUTH,FINALIZING,COMPENSATING,COMPLETED,COMPLETED_WITH_ERRORS,FAILED"`
	Decision  *string  `json:"decision,omitempty" enum:"NONE,PUBLISH,COMPENSATE"`
	Capture   *struct {
		Captured int `json:"captured" minimum:"0"`
		Failed   int `json:"failed" minimum:"0"`
		Pending  int `json:"pending" minimum:"0"`
	} `json:"capture,omitempty" required:"true" nullable:"false"`
	Replay struct {
		Status string `json:"status" enum:"NOT_READY,PREPARING,READY"`
	} `json:"replay"`
	Search *struct {
		Status         string    `json:"status" enum:"PENDING,INDEXING,READY,DEGRADED"`
		Indexed        *int      `json:"indexed,omitempty" minimum:"0"`
		Expected       *int      `json:"expected,omitempty" minimum:"0"`
		FailureReasons *[]string `json:"failureReasons,omitempty" uniqueItems:"true" nullable:"false" doc:"Distinct indexing reason codes, independent of capture failures and page error codes."`
	} `json:"search,omitempty" required:"true" nullable:"false"`
	AuthWait *AuthWait `json:"authWait,omitempty"`
}

type Capture interface {
	GetAuthWait(
		context.Context,
		string,
	) (AuthWait, error)

	ContinueAuthWait(
		context.Context,
		string,
	) error

	ListPages(
		context.Context,
		string,
		Pagination,
	) (Pages, error)

	GetSnapshot(
		context.Context,
		string,
		string,
	) (Snapshot, error)

	GetWACZ(
		context.Context,
		string,
		WACZOptions,
	) (WACZ, error)
}

type Search interface {
	Search(context.Context, SearchQuery) (SearchResults, error)
}

type Coordinator interface {
	CreateArchive(
		context.Context,
		string,
		[]byte,
	) (ArchiveAccepted, error)

	AbortArchive(context.Context, string) error

	GetArchive(context.Context, string) (ArchiveStatus, error)
}
