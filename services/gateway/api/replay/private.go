package replayapi

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"

	"github.com/lemuel-manske/castellani/services/gateway/common"
)

const (
	replayGrantParameter = "replayGrant"
	replayGrantLifetime  = 30 * time.Minute
)

// PrivateReplay grants a separate origin temporary read access to a published WACZ.
type PrivateReplay struct {
	origin url.URL
	key    []byte
}

func NewPrivateReplay(origin url.URL, password string) *PrivateReplay {
	key := hmac.New(sha256.New, []byte(password))
	key.Write([]byte("castellani/private-replay"))

	return &PrivateReplay{
		origin: origin,
		key:    key.Sum(nil),
	}
}

func (p *PrivateReplay) MatchHost(host string) bool {
	return p != nil && strings.EqualFold(host, p.origin.Host)
}

func (p *PrivateReplay) pageURL(archiveID, pageURL, capturedAt string) string {
	deadline := strconv.FormatInt(time.Now().Add(replayGrantLifetime).Unix(), 10)
	grant := deadline + "." + p.signature(archiveID, deadline)
	source := &url.URL{
		Path: common.ArchivePathPrefix + archiveID + common.WACZPathSuffix,
	}
	source.RawQuery = url.Values{
		replayGrantParameter: {grant},
	}.Encode()

	return p.origin.ResolveReference(replayPageURL(
		source.String(),
		pageURL,
		capturedAt,
	)).String()
}

func (p *PrivateReplay) signature(archiveID, deadline string) string {
	mac := hmac.New(sha256.New, p.key)
	mac.Write([]byte(archiveID + "\x00" + deadline))

	return base64.RawURLEncoding.EncodeToString(mac.Sum(nil))
}

func (p *PrivateReplay) validSource(source string) bool {
	archiveID, grant, valid := parseReplaySource(source)

	if !valid {
		return false
	}

	deadline, signature, found := strings.Cut(grant, ".")
	expires, err := strconv.ParseInt(
		deadline,
		10,
		64,
	)

	return found && err == nil && expires > time.Now().Unix() &&
		hmac.Equal([]byte(signature), []byte(p.signature(archiveID, deadline)))
}

func (p *PrivateReplay) Serve(
	next http.Handler,
	w http.ResponseWriter,
	r *http.Request,
) {
	w.Header().Set("Referrer-Policy", "no-referrer")

	if r.Method != http.MethodGet && r.Method != http.MethodHead {
		http.NotFound(w, r)

		return
	}

	if strings.HasPrefix(r.URL.Path, common.ReplayPath+"/assets/") {
		next.ServeHTTP(w, r)

		return
	}

	w.Header().Set("Cache-Control", "private, no-store")
	source := r.URL.RequestURI()

	if r.URL.Path == common.ReplayPath {
		source = r.URL.Query().Get("source")
	}

	if !p.validSource(source) {
		http.NotFound(w, r)

		return
	}

	next.ServeHTTP(w, r)
}
