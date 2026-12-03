.PHONY: up down

ifneq (,$(wildcard .env))
  include .env
  export
endif

up:
	docker-compose up -d

up-build:
	docker-compose up -d --build

down:
	docker-compose down
