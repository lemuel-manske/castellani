// Package capture implements the Capture service client (capture perspective).
package capture

import (
	"bytes"
	"context"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strconv"
	"time"

	"github.com/lemuel-manske/castellani/libs/httpx"
	"github.com/lemuel-manske/castellani/services/gateway/common"
)

const (
	maxJSONBytes         = 1 << 20
	defaultStreamTimeout = 30 * time.Minute
)

type Client struct {
	origin           url.URL
	http, stream     *http.Client
	browserAuthToken string
}

func (c *Client) SetBrowserAuthToken(token string) {
	c.browserAuthToken = token
}

func NewClient(origin url.URL, httpTimeout, streamTimeout time.Duration) *Client {
	transport := &http.Transport{
		Proxy:                 http.ProxyFromEnvironment,
		ResponseHeaderTimeout: httpTimeout,
		IdleConnTimeout:       90 * time.Second,
		MaxIdleConnsPerHost:   16,
	}

	noRedirect := func(*http.Request, []*http.Request) error {
		return http.ErrUseLastResponse
	}

	if streamTimeout <= 0 {
		streamTimeout = defaultStreamTimeout
	}

	return &Client{
		origin: origin,
		http: &http.Client{
			Timeout:       httpTimeout,
			CheckRedirect: noRedirect,
			Transport:     transport,
		},
		stream: &http.Client{
			Timeout:       streamTimeout,
			CheckRedirect: noRedirect,
			Transport:     transport,
		},
	}
}

func (c *Client) ListPages(
	ctx context.Context,
	archiveID string,
	page Pagination,
) ([]byte, error) {
	query := url.Values{}

	if page.Limit != nil {
		query.Set("limit", strconv.Itoa(*page.Limit))
	}

	if page.Cursor != "" {
		query.Set("cursor", page.Cursor)
	}

	target := c.origin

	target.Path = common.ArchivePathPrefix + url.PathEscape(archiveID) + common.PagesPathSuffix
	target.RawQuery = query.Encode()

	request, err := http.NewRequestWithContext(
		ctx,
		http.MethodGet,
		target.String(),
		nil,
	)

	if err != nil {
		return nil, err
	}

	return c.execute(request, http.StatusOK)
}

func (c *Client) GetAuthWait(
	ctx context.Context,
	archiveID string,
) (AuthWait, error) {
	target := c.origin

	target.Path = common.ArchivePathPrefix +
		url.PathEscape(archiveID) +
		common.ArchiveAuthPathSuffix

	request, err := http.NewRequestWithContext(
		ctx,
		http.MethodGet,
		target.String(),
		nil,
	)

	if err != nil {
		return AuthWait{}, err
	}

	data, err := c.execute(request, http.StatusOK)

	if err != nil {
		return AuthWait{}, err
	}

	var result AuthWait

	if err := json.Unmarshal(data, &result); err != nil {
		return AuthWait{}, ErrInvalidResponse
	}

	return result, nil
}

func (c *Client) ContinueAuthWait(ctx context.Context, archiveID string) error {
	target := c.origin

	target.Path = common.ArchivePathPrefix +
		url.PathEscape(archiveID) +
		common.ArchiveAuthContinueSuffix

	request, err := http.NewRequestWithContext(
		ctx,
		http.MethodPost,
		target.String(),
		nil,
	)

	if err != nil {
		return err
	}

	response, err := c.http.Do(request)

	if err != nil {
		return fmt.Errorf(
			"%w: capture request: %v",
			ErrUnavailable,
			err,
		)
	}

	defer response.Body.Close()

	data, err := io.ReadAll(io.LimitReader(response.Body, maxJSONBytes+1))

	if err != nil {
		return fmt.Errorf(
			"%w: read capture: %v",
			ErrUnavailable,
			err,
		)
	}

	if response.StatusCode != http.StatusNoContent {
		return genericFailure(data)
	}

	return nil
}

func (c *Client) GetSnapshot(ctx context.Context, archiveID, snapshotID string) (Snapshot, error) {
	target := c.origin

	target.Path = common.ArchivePathPrefix +
		url.PathEscape(archiveID) +
		common.SnapshotPathSegment +
		url.PathEscape(snapshotID)

	request, err := http.NewRequestWithContext(
		ctx,
		http.MethodGet,
		target.String(),
		nil,
	)

	if err != nil {
		return Snapshot{}, err
	}

	data, err := c.execute(request, http.StatusOK)

	if err != nil {
		return Snapshot{}, err
	}

	var result Snapshot

	if err := json.Unmarshal(data, &result); err != nil {
		return Snapshot{}, ErrInvalidResponse
	}

	return result, nil
}

func (c *Client) GetWACZ(
	ctx context.Context,
	id string,
	options WACZOptions,
) (WACZ, error) {
	method := http.MethodGet

	if options.MetadataOnly {
		method = http.MethodHead
	}

	target := c.origin
	target.Path = common.ArchivePathPrefix + url.PathEscape(id) + common.WACZPathSuffix

	request, err := http.NewRequestWithContext(
		ctx,
		method,
		target.String(),
		nil,
	)

	if err != nil {
		return WACZ{}, err
	}

	if options.Range != "" {
		request.Header.Set("Range", options.Range)
	}

	if options.IfRange != "" {
		request.Header.Set("If-Range", options.IfRange)
	}

	response, err := c.stream.Do(request)

	if err != nil {
		return WACZ{}, fmt.Errorf(
			"%w: capture WACZ: %v",
			ErrUnavailable,
			err,
		)
	}

	if response.StatusCode >= http.StatusBadRequest {
		defer response.Body.Close()

		data, readErr := io.ReadAll(io.LimitReader(response.Body, maxJSONBytes+1))

		if readErr != nil || len(data) > maxJSONBytes {
			return WACZ{}, ErrInvalidResponse
		}

		var problem httpx.Problem

		if err := json.Unmarshal(data, &problem); err != nil {
			return WACZ{}, ErrInvalidResponse
		}

		return WACZ{}, &Failure{
			Status:       response.StatusCode,
			Type:         problem.Type,
			Title:        problem.Title,
			Detail:       problem.Detail,
			ContentRange: response.Header.Get("Content-Range"),
		}
	}

	success := response.StatusCode == http.StatusOK ||
		response.StatusCode == http.StatusPartialContent

	if !success || response.Header.Get(httpx.HeaderContentType) != httpx.WACZMediaType {
		response.Body.Close()

		return WACZ{}, ErrInvalidResponse
	}

	return WACZ{
		Body:          response.Body,
		Partial:       response.StatusCode == http.StatusPartialContent,
		AcceptRanges:  response.Header.Get("Accept-Ranges"),
		ContentRange:  response.Header.Get("Content-Range"),
		ETag:          response.Header.Get("ETag"),
		LastModified:  response.Header.Get("Last-Modified"),
		ContentLength: response.Header.Get("Content-Length"),
	}, nil
}

func (c *Client) StageBrowserAuth(
	ctx context.Context,
	key, seedURL string,
	cookies any,
) (string, error) {
	input := struct {
		IdempotencyKey string `json:"idempotencyKey"`
		SeedURL        string `json:"seedUrl"`
		Cookies        any    `json:"cookies"`
	}{key, seedURL, cookies}

	response, err := c.browserAuth(
		ctx,
		http.MethodPost,
		"/internal/browser-auth/imports",
		input,
	)

	if err != nil {
		return "", err
	}

	defer response.Body.Close()

	if response.StatusCode != http.StatusOK {
		return "", browserAuthFailure(response.StatusCode)
	}

	var result struct {
		AuthImportID string `json:"authImportId"`
	}

	if err := json.NewDecoder(io.LimitReader(response.Body, 1024)).Decode(&result); err != nil {
		return "", ErrInvalidResponse
	}

	decoded, err := hex.DecodeString(result.AuthImportID)

	if err != nil || len(decoded) != 32 {
		return "", ErrInvalidResponse
	}

	return result.AuthImportID, nil
}

func (c *Client) RefreshBrowserAuth(
	ctx context.Context,
	archiveID string,
	refresh any,
) error {
	response, err := c.browserAuth(
		ctx,
		http.MethodPut,
		"/internal/browser-auth/"+archiveID,
		refresh,
	)

	if err != nil {
		return err
	}

	defer response.Body.Close()

	if response.StatusCode != http.StatusNoContent {
		return browserAuthFailure(response.StatusCode)
	}

	return nil
}

func (c *Client) execute(request *http.Request, success int) (json.RawMessage, error) {
	response, err := c.http.Do(request)

	if err != nil {
		return nil, fmt.Errorf(
			"%w: capture request: %v",
			ErrUnavailable,
			err,
		)
	}

	defer response.Body.Close()

	data, err := io.ReadAll(io.LimitReader(response.Body, maxJSONBytes+1))

	if err != nil {
		return nil, fmt.Errorf(
			"%w: read capture: %v",
			ErrUnavailable,
			err,
		)
	}

	if len(data) > maxJSONBytes {
		return nil, ErrInvalidResponse
	}

	if response.StatusCode != success {
		return nil, genericFailure(data)
	}

	if !json.Valid(data) || bytes.Equal(bytes.TrimSpace(data), []byte("null")) {
		return nil, ErrInvalidResponse
	}

	return data, nil
}

func (c *Client) browserAuth(
	ctx context.Context,
	method, path string,
	payload any,
) (*http.Response, error) {
	body, err := json.Marshal(payload)

	if err != nil {
		return nil, ErrInvalidResponse
	}

	target := c.origin
	target.Path = path

	request, err := http.NewRequestWithContext(
		ctx,
		method,
		target.String(),
		bytes.NewReader(body),
	)

	if err != nil {
		return nil, ErrUnavailable
	}

	request.Header.Set("Content-Type", "application/json")
	request.Header.Set("Authorization", "Bearer "+c.browserAuthToken)

	response, err := c.http.Do(request)

	if err != nil {
		return nil, ErrUnavailable
	}

	return response, nil
}

func browserAuthFailure(status int) error {
	switch status {
	case http.StatusBadRequest, http.StatusRequestEntityTooLarge:
		return &Failure{
			Status: status,
			Title:  "Invalid Browser Session",
			Detail: "The supplied cookies could not be imported.",
		}
	case http.StatusConflict:
		return &Failure{
			Status: status,
			Title:  "Authentication Conflict",
			Detail: "The archive is closed or the authentication generation has changed.",
		}
	default:
		return ErrUnavailable
	}
}

func genericFailure(data []byte) error {
	var problem httpx.Problem

	if err := json.Unmarshal(data, &problem); err != nil {
		return ErrInvalidResponse
	}

	return &Failure{
		Status: problem.Status,
		Type:   problem.Type,
		Title:  problem.Title,
		Detail: problem.Detail,
	}
}
