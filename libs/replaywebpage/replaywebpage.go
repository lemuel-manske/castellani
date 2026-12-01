// Package replaywebpage provides functions to render a replay webpage and serve its assets.
package replaywebpage

import (
	"bytes"
	"embed"
	"html/template"
	"io/fs"
	"net/http"
	"time"
)

//go:embed ui.js sw.js replay.html
var files embed.FS

var modTime = time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)

var pageTemplate = template.Must(template.ParseFS(files, "replay.html"))

const (
	usFile = "ui.js"
	swFile = "sw.js"
)

type Page struct {
	Source    string
	URL       string
	Timestamp string
}

func RenderPage(source, pageURL, timestamp string) ([]byte, error) {
	var buf bytes.Buffer

	err := pageTemplate.Execute(&buf, Page{
		Source:    source,
		URL:       pageURL,
		Timestamp: timestamp,
	})

	return buf.Bytes(), err
}

func ServeAsset(w http.ResponseWriter, r *http.Request, name string) {
	switch name {
	case usFile:
		serveFile(w, r, usFile, "application/javascript; charset=utf-8")
	case swFile:
		w.Header().Set("Service-Worker-Allowed", "/replay/")

		serveFile(w, r, swFile, "application/javascript; charset=utf-8")
	default:
		http.NotFound(w, r)
	}
}

func serveFile(w http.ResponseWriter, r *http.Request, name, contentType string) {
	data, err := fs.ReadFile(files, name)

	if err != nil {
		http.NotFound(w, r)

		return
	}

	w.Header().Set("Content-Type", contentType)
	w.Header().Set("Cache-Control", "public, max-age=3600, immutable")

	http.ServeContent(w, r, name, modTime, bytes.NewReader(data))
}
