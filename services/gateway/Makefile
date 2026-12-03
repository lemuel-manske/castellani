.PHONY: install run fmt check test openapi check-openapi

install:
	go mod download


run:
	go run .


openapi:
	go generate ./api


check-openapi:
	go run ./cmd/openapi -check ../../contracts/openapi/api.yaml

check-build:
	go build ./...

check-vet:
	go vet ./...

check: check-build check-vet check-openapi


fmt:
	$(MAKE) -C ../../codemods/go apply TARGET=../../services/gateway


test:
	go test -v ./...
