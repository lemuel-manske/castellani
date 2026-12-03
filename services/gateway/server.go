package main

import (
	"context"
	"crypto/subtle"
	"errors"
	"fmt"
	"log/slog"
	"net"
	"net/http"
	"net/url"
	"strings"
	"sync/atomic"
	"time"

	"github.com/lemuel-manske/castellani/services/gateway/api"
	replayapi "github.com/lemuel-manske/castellani/services/gateway/api/replay"
	"github.com/lemuel-manske/castellani/services/gateway/assembly"
	"github.com/lemuel-manske/castellani/services/gateway/clients/capture"
	"github.com/lemuel-manske/castellani/services/gateway/clients/coordinator"
	"github.com/lemuel-manske/castellani/services/gateway/clients/search"
	"github.com/lemuel-manske/castellani/services/gateway/common"
)

const (
	serverReadHeaderTimeout = 5 * time.Second
	serverReadTimeout       = 15 * time.Second
	serverIdleTimeout       = 60 * time.Second
	serverMaxHeaderBytes    = 32 << 10
)

type GatewayServer struct {
	http  *http.Server
	ready atomic.Bool

	shutdownTimeout time.Duration
}

func NewGatewayServer(cfg Config, logger *slog.Logger) *GatewayServer {
	coordinatorURL, err := url.Parse(cfg.coordinatorURL)

	if err != nil {
		logger.Error(
			"invalid coordinator URL",
			"url",
			cfg.coordinatorURL,
			"error",
			err,
		)
	}

	captureURL, err := url.Parse(cfg.captureURL)

	if err != nil {
		logger.Error(
			"invalid capture URL",
			"url",
			cfg.captureURL,
			"error",
			err,
		)
	}

	searchURL, err := url.Parse(cfg.searchURL)

	if err != nil {
		logger.Error(
			"invalid search URL",
			"url",
			cfg.searchURL,
			"error",
			err,
		)
	}

	coordinatorClient := coordinator.NewClient(*coordinatorURL, cfg.upstreamTimeout)
	captureClient := capture.NewClient(
		*captureURL,
		cfg.upstreamTimeout,
		cfg.streamTimeout,
	)
	searchClient := search.NewClient(*searchURL, cfg.upstreamTimeout)

	app := assembly.NewApplication(
		coordinatorClient,
		captureClient,
		searchClient,
	)

	gateway := &GatewayServer{
		shutdownTimeout: cfg.shutdownTimeout,
	}

	if cfg.privatePassword != "" {
		captureClient.SetBrowserAuthToken(cfg.privatePassword)
		app = app.EnableBrowserAuth()
	}

	var privateReplay *replayapi.PrivateReplay

	if cfg.replayOrigin != nil && cfg.privatePassword != "" {
		privateReplay = replayapi.NewPrivateReplay(*cfg.replayOrigin, cfg.privatePassword)
	}

	router := api.NewRouter(
		gateway.ready.Load,
		app,
		logger,
		privateReplay,
	)

	gateway.http = &http.Server{
		Handler: privateGateway(
			router,
			cfg.privatePassword,
			privateReplay,
		),
		ReadHeaderTimeout: serverReadHeaderTimeout,
		ReadTimeout:       serverReadTimeout,
		IdleTimeout:       serverIdleTimeout,
		MaxHeaderBytes:    serverMaxHeaderBytes,
	}

	return gateway
}

func privateGateway(
	next http.Handler,
	password string,
	replay *replayapi.PrivateReplay,
) http.Handler {
	if password == "" {
		return next
	}

	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if replay.MatchHost(r.Host) {
			replay.Serve(
				next,
				w,
				r,
			)

			return
		}

		switch r.URL.Path {
		case common.HealthLivePath, common.HealthReadyPath:
			next.ServeHTTP(w, r)

			return
		}

		user, supplied, ok := r.BasicAuth()

		if !ok || user != "castellani" || subtle.ConstantTimeCompare([]byte(supplied), []byte(password)) != 1 {
			w.Header().Set("WWW-Authenticate", `Basic realm="Castellani"`)
			http.Error(
				w,
				"Authentication required.",
				http.StatusUnauthorized,
			)

			return
		}

		w.Header().Set("Cache-Control", "private, no-store")
		w.Header().Set("X-Frame-Options", "DENY")

		if !privateWriteOriginAllowed(r) {
			http.Error(
				w,
				"Cross-origin write is not allowed.",
				http.StatusForbidden,
			)

			return
		}

		if r.URL.Path == common.ReplayPath || strings.HasPrefix(r.URL.Path, common.ReplayPath+"/") {
			http.NotFound(w, r)

			return
		}

		if replay == nil && strings.HasSuffix(r.URL.Path, common.ReplayPathSegment) {
			http.Error(
				w,
				"Private replay requires GATEWAY_REPLAY_ORIGIN.",
				http.StatusServiceUnavailable,
			)

			return
		}

		next.ServeHTTP(w, r)
	})
}

func privateWriteOriginAllowed(r *http.Request) bool {
	if r.Method == http.MethodGet || r.Method == http.MethodHead || r.Method == http.MethodOptions {
		return true
	}

	rawOrigin := r.Header.Get("Origin")

	if rawOrigin == "" {
		return r.Header.Get("Sec-Fetch-Site") != "cross-site"
	}

	origin, err := url.Parse(rawOrigin)

	if err != nil || origin.Host == "" {
		return false
	}

	return origin.Scheme == "chrome-extension" || strings.EqualFold(origin.Host, r.Host)
}

func (g *GatewayServer) Serve(ctx context.Context, listener net.Listener) error {
	defer listener.Close()

	stopped := make(chan error, 1)
	g.ready.Store(true)
	defer g.ready.Store(false)

	go func() { stopped <- g.http.Serve(listener) }()

	select {
	case err := <-stopped:
		return fmt.Errorf("HTTP listener stopped unexpectedly: %w", err)
	case <-ctx.Done():
		g.ready.Store(false)
	}

	shutdownCtx, cancel := context.WithTimeout(context.Background(), g.shutdownTimeout)
	defer cancel()

	shutdownErr := g.http.Shutdown(shutdownCtx)

	if shutdownErr != nil {
		shutdownErr = errors.Join(shutdownErr, g.http.Close())
	}

	serveErr := <-stopped

	if !errors.Is(serveErr, http.ErrServerClosed) {
		return errors.Join(shutdownErr, fmt.Errorf("serve HTTP: %w", serveErr))
	}

	return shutdownErr
}
