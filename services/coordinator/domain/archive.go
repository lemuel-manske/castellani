// Package domain defines the core boundaries of the Coordinator service.
package domain

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"sort"
	"time"

	"github.com/lemuel-manske/castellani/libs/httpx"
)

const (
	StatusAccepted            = "ACCEPTED"
	StatusCompensating        = "COMPENSATING"
	StatusCompleted           = "COMPLETED"
	StatusCompletedWithErrors = "COMPLETED_WITH_ERRORS"
	StatusFailed              = "FAILED"
	StatusFinalizing          = "FINALIZING"
	StatusRunning             = "RUNNING"

	DecisionNone = "NONE"

	ReplayNotReady = "NOT_READY"
	ReplayReady    = "READY"

	SearchIndexing = "INDEXING"
	SearchPending  = "PENDING"
	SearchReady    = "READY"

	NormalizerVersionV1 = "v1"
)

type Submission struct {
	SeedURL           string
	CollectionID      string
	MaxDepth          *int
	MaxPages          *int
	AllowedOrigins    []string
	AuthGeneration    *int
	AuthImportID      string
	NormalizerVersion *string
}

type ValidationError struct {
	Field   string
	Message string
}

type CaptureProgress struct {
	Captured int
	Failed   int
	Pending  int
}

type ReplayProgress struct {
	Status string
}

type SearchProgress struct {
	Status         string
	Indexed        int
	Expected       int
	FailureReasons []string
}

type Archive struct {
	ID                     string
	Status                 string
	Capture                CaptureProgress
	Replay                 ReplayProgress
	Search                 SearchProgress
	Revision               int
	UpdatedAt              time.Time
	Decision               string
	DecisionVersion        int
	CrawlTerminal          bool
	SeedSucceeded          bool
	ManifestDigest         string
	PreparedManifestDigest string
	PackageDigest          string
	CaptureCompensated     bool
	SearchCompensated      bool
}

func (e ValidationError) Error() string {
	return e.Field + " " + e.Message
}

func (s Submission) Validate() error {
	if !httpx.ValidHTTPURL(s.SeedURL) {
		return ValidationError{
			Field:   "seedUrl",
			Message: "must be an absolute HTTP(S) URL without credentials or fragment",
		}
	}

	if s.MaxDepth == nil || *s.MaxDepth < 0 {
		return ValidationError{
			Field:   "maxDepth",
			Message: "must be a nonnegative integer",
		}
	}

	if s.MaxPages == nil || *s.MaxPages < 1 {
		return ValidationError{
			Field:   "maxPages",
			Message: "must be a positive integer",
		}
	}

	if s.AuthGeneration != nil && *s.AuthGeneration < 1 {
		return ValidationError{
			Field:   "authGeneration",
			Message: "must be a positive integer",
		}
	}

	if s.AuthImportID != "" {
		decoded, err := hex.DecodeString(s.AuthImportID)

		validSHA256 := err == nil && len(decoded) == sha256.Size

		if validSHA256 || s.AuthGeneration != nil || len(s.AllowedOrigins) != 0 {
			return ValidationError{
				Field:   "authImportId",
				Message: "invalid single-origin authentication import",
			}
		}
	}

	if s.NormalizerVersion != nil && *s.NormalizerVersion != NormalizerVersionV1 {
		return ValidationError{
			Field:   "normalizerVersion",
			Message: "must be a supported normalizer version",
		}
	}

	seen := make(map[string]struct{}, len(s.AllowedOrigins))

	for _, origin := range s.AllowedOrigins {
		if !httpx.ValidHTTPURL(origin) {
			return ValidationError{
				Field:   "allowedOrigins",
				Message: "entries must be absolute HTTP(S) URLs without credentials or fragment",
			}
		}

		if _, exists := seen[origin]; exists {
			return ValidationError{
				Field:   "allowedOrigins",
				Message: "entries must be unique",
			}
		}

		seen[origin] = struct{}{}
	}

	return nil
}

func (s Submission) Fingerprint() (string, error) {
	if s.MaxDepth == nil || s.MaxPages == nil {
		return "", errors.New("cannot fingerprint an invalid submission")
	}

	origins := append([]string(nil), s.AllowedOrigins...)

	sort.Strings(origins)

	payload := struct {
		SeedURL           string   `json:"seedUrl"`
		CollectionID      string   `json:"collectionId,omitempty"`
		MaxDepth          int      `json:"maxDepth"`
		MaxPages          int      `json:"maxPages"`
		AllowedOrigins    []string `json:"allowedOrigins,omitempty"`
		AuthGeneration    *int     `json:"authGeneration,omitempty"`
		AuthImportID      string   `json:"authImportId,omitempty"`
		NormalizerVersion *string  `json:"normalizerVersion,omitempty"`
	}{
		SeedURL:           s.SeedURL,
		CollectionID:      s.CollectionID,
		MaxDepth:          *s.MaxDepth,
		MaxPages:          *s.MaxPages,
		AllowedOrigins:    origins,
		AuthGeneration:    s.AuthGeneration,
		AuthImportID:      s.AuthImportID,
		NormalizerVersion: s.NormalizerVersion,
	}

	data, err := json.Marshal(payload)

	if err != nil {
		return "", err
	}

	digest := sha256.Sum256(data)

	return hex.EncodeToString(digest[:]), nil
}
