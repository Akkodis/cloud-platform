# 5GMETA Cloud Platform — developer convenience targets.
# Requires: python3, helm v3, and (for the image target) docker.

CHART      := deploy/helm/cloud-platform-chart
CI_VALUES  := deploy/helm/ci-values.yaml
APISERVER  := src/apiserver/src
IMAGE      ?= cloud-platform-apiserver:dev
PYTHON     ?= python3

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

.PHONY: dev-deps
dev-deps: ## Install API server runtime + dev dependencies
	$(PYTHON) -m pip install -r $(APISERVER)/requirements-dev.txt

.PHONY: lint
lint: ## Lint the API server (syntax errors / undefined names)
	cd $(APISERVER) && ruff check --select E9,F63,F7,F82 .

.PHONY: test
test: ## Run the offline API server unit tests
	cd $(APISERVER) && $(PYTHON) -m pytest -q

.PHONY: run
run: ## Run the API server locally (needs DB env vars for real requests)
	cd $(APISERVER) && $(PYTHON) -m openapi_server

.PHONY: helm-deps
helm-deps: ## Download/refresh Helm chart dependencies
	helm dependency update $(CHART)

.PHONY: helm-lint
helm-lint: ## Lint the Helm chart with CI dummy values
	helm lint $(CHART) -f $(CI_VALUES)

.PHONY: helm-template
helm-template: ## Render the chart (default values) to stdout
	helm template cloud-platform $(CHART) -f $(CI_VALUES) --namespace cloud-platform

.PHONY: helm-template-istio
helm-template-istio: ## Render the chart with Istio / Gateway API enabled
	helm template cloud-platform $(CHART) -f $(CI_VALUES) --namespace cloud-platform --set istio.enabled=true

.PHONY: docker-build
docker-build: ## Build the API server container image
	docker build -t $(IMAGE) $(APISERVER)

.PHONY: ci
ci: lint test helm-lint helm-template helm-template-istio ## Run the local CI checks (no docker)
