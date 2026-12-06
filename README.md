# The 5GMETA Cloud Platform

[![CI](https://github.com/Akkodis/cloud-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/Akkodis/cloud-platform/actions/workflows/ci.yml)
[![License: EUPL-1.2](https://img.shields.io/badge/License-EUPL--1.2-blue.svg)](LICENSE)
[![Kubernetes](https://img.shields.io/badge/Kubernetes-326CE5?logo=kubernetes&logoColor=white)](https://kubernetes.io/)
[![Helm v3](https://img.shields.io/badge/Helm-v3-0F1689?logo=helm&logoColor=white)](https://helm.sh/)
[![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![ArgoCD](https://img.shields.io/badge/ArgoCD-EF7B4D?logo=argo&logoColor=white)](https://argo-cd.readthedocs.io/)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/Akkodis/cloud-platform/pulls)

Deployment files and source for the [5GMETA](https://cordis.europa.eu/project/id/957360) Cloud Platform: a Helm chart that installs the platform's cloud modules on Kubernetes, an ArgoCD application for GitOps, and the Python API server that backs the cloud instance / discovery / dataflow APIs.

## Table of contents

- [Introduction](#introduction)
- [Repository layout](#repository-layout)
- [Prerequisites](#prerequisites)
- [Kubernetes clusters](#kubernetes-clusters)
- [Deployment](#deployment)
  - [GitOps using ArgoCD](#gitops-using-argocd)
  - [Manual deployment](#manual-deployment-of-the-cloud-platform)
  - [Post-install configuration](#cloud-platform-post-install-configuration)
- [Optional: Istio / Gateway API](#optional-istio--gateway-api)
- [Cloud Platform on EKS](#cloud-platform-eks)
- [Development](#development)
- [Uninstalling](#uninstalling-the-cloud-platform)
- [Credits](#credits)
- [License](#license)

## Introduction

This repository contains the deployment files of the 5GMETA Cloud Platform. Deploying the current version is done in three steps:

1. Provision a Kubernetes cluster.
2. Deploy the Cloud Platform manually or via ArgoCD.
3. Apply the post-installation configuration.

The Helm chart installs the following components:

1. The Prometheus Operator (kube-prometheus-stack)
2. MariaDB (operator + cluster) and the platform databases
3. A modified version of the Confluent Apache Kafka chart
4. The 5GMETA Cloud Platform modules (API server, dashboard, APISIX gateway, Keycloak, FerretDB, Kafka UI, CloudNativePG)

## Repository layout

```
cloud-platform/
├── deploy/
│   ├── argocd/                     # ArgoCD Application for GitOps deployment
│   └── helm/
│       ├── cloud-platform-chart/   # Umbrella Helm chart (values, templates, CRDs)
│       │   └── charts/             # Vendored subcharts (apiserver, dashboard, kafka, …)
│       └── ci-values.yaml          # Dummy credentials used by CI lint/template only
├── docs/                           # Architecture diagrams and deployment guides (EKS)
├── onboarding/                     # Example MEC onboarding manifests
├── src/apiserver/                  # Python (Connexion/Flask) API server + Dockerfile
├── .github/workflows/ci.yml        # CI: API server tests, Helm lint/template, image build
└── Makefile                        # Developer convenience targets
```

## Prerequisites

The following requirements must be satisfied to deploy the platform:

- A Kubernetes cluster with a configured PersistentVolume and dynamic provisioner, e.g. Minikube.
- A default StorageClass (required when installing the cloud modules).
- [kubectl](https://kubernetes.io/docs/tasks/tools/#kubectl)
- [Helm v3](https://helm.sh/docs/intro/install/)
- Optional: [Docker](https://www.docker.com/get-started/) as a provider for Minikube. Other providers can be selected, e.g. Podman, VirtualBox, etc.
- Optional: [Terraform](https://developer.hashicorp.com/terraform/install?product_intent=terraform) to deploy on Amazon EKS.
- Optional: [Kubespray](https://github.com/kubernetes-sigs/kubespray) to create a single-node K8s test cluster.
- Optional: [MetalLB](https://metallb.universe.tf/) installed on the cluster. Tested on a multi-node cluster using BGP advertisement with Calico.
- Optional: [ArgoCD](https://argo-cd.readthedocs.io/) installed on the cluster.
- Optional: [Istio](https://istio.io/) for Gateway API support — see [Optional: Istio / Gateway API](#optional-istio--gateway-api).

### Kubernetes clusters

The Cloud Platform has been tested on:

- A Minikube cluster (CPUs=6, Memory=16g, Disk-Size=200g) for local development and test.
- A multi-node cluster deployed using Kubespray.
- A single-node cluster deployed on an Azure VM using Kubespray.

#### Development environments

##### Option 1: Cloud Platform on Minikube <a name="cloud-platform-minikube"></a>

Minikube provides a Kubernetes cluster for a local development environment:

```bash
minikube start --cpus=6 --memory=16g --disk-size=200g
```

After successfully starting Minikube, enable the ingress-nginx addon:

```bash
minikube addons enable ingress
```

When using Minikube it is possible to configure a local DNS server. If such a server is used, `5gmeta-platform.eu` can be used as the DNS name for the Minikube IP. It will then be necessary to change the configuration of the Helm chart accordingly.

##### Option 2: Kubernetes cluster on MS Azure using Kubespray

A single-node K8s cluster using [Kubespray](https://github.com/kubernetes-sigs/kubespray) on a [Microsoft Azure](https://azure.microsoft.com/en-us/) VM with 8 vCPU and 32 GB provides a development and test environment. Since the cluster has a single node, the Nginx Ingress controller service type was set to `NodePort`. A `LoadBalancer` can be used instead.

#### Production environments

The 5GMETA platform can be deployed in production using any:

- [Kubernetes production cluster](https://kubernetes.io/docs/setup/production-environment/)
- [Managed Kubernetes cluster](https://kubernetes.io/docs/setup/production-environment/turnkey-solutions/)

##### Production prerequisites

- A K8s cluster configured for production.
- A FQDN for the Cloud and MEC Platforms.
- TLS certificates for the MEC and Cloud services (can be obtained using cert-manager).
- An SMTP server.
- An ingress-nginx controller and Load Balancer. Services such as Apache Kafka can be configured behind a Load Balancer. This step depends on each cloud provider and may require adapting the Helm chart.
- Configuration of the cloud provider's Network Security Group to open the ports mentioned in the documentation.

## Deployment

### GitOps using ArgoCD

The Cloud Platform can be installed using an ArgoCD application. The application manifest is in [`deploy/argocd/cloud-platform.yaml`](deploy/argocd/cloud-platform.yaml).

For production, the Helm values must be changed using the ArgoCD UI (or a private values file / external secret manager). Never commit real credentials.

### Manual deployment of the Cloud Platform

#### Install the ingress-nginx controller

Before installing the Cloud Platform, the ingress-nginx controller must be present. If it is not installed on the cluster:

```bash
helm upgrade --install ingress-nginx ingress-nginx \
  --repo https://kubernetes.github.io/ingress-nginx \
  --namespace ingress-nginx --create-namespace
```

#### Install cert-manager

If cert-manager is not installed on the cluster:

```bash
helm install cert-manager oci://quay.io/jetstack/charts/cert-manager \
  --version v1.18.2 \
  --namespace cert-manager --create-namespace \
  --set crds.enabled=true
```

#### Deploy the Cloud Platform

Clone the repository:

```bash
git clone git@github.com:Akkodis/cloud-platform.git
cd cloud-platform
```

Edit the chart's values to set the hostname, usernames and passwords. The values file is at `deploy/helm/cloud-platform-chart/values.yaml`.

> **Security:** credential fields in `values.yaml` are intentionally empty and must be provided at install time via `--set`, a private values file, or an external secret manager. Never commit real secrets. The required fields are guarded by Helm `required` and will fail the install if left empty.

Then install:

```bash
helm dependency update deploy/helm/cloud-platform-chart
helm install cloud-platform deploy/helm/cloud-platform-chart \
  -n cloud-platform --create-namespace \
  --set global.mariadb.password=... \
  --set global.mariadb.rootpassword=... \
  --set global.broker.password=... \
  --set global.keycloak.postgresql.password=... \
  --set global.ferretdb.password=... \
  --set global.kafkaui.password=... \
  --set global.oauth2.apisix.secret=...
```

### Cloud Platform post-install configuration

#### APISIX

After a successful installation, if the APISIX pod crashes, edit the APISIX deployment and change the container command from:

```
["sh", "-c", "ln -s /apisix-config/apisix.yaml /usr/local/apisix/conf/apisix.yaml && /docker-entrypoint.sh docker-start"]
```

to:

```
["sh", "-c", "/docker-entrypoint.sh docker-start"]
```

#### Keycloak

Get the Keycloak temporary admin username and password:

```bash
kubectl -n cloud-platform get secrets keycloak-initial-admin -o jsonpath='{.data.username}' | base64 -d
kubectl -n cloud-platform get secrets keycloak-initial-admin -o jsonpath='{.data.password}' | base64 -d
```

Log in to the Keycloak admin console to:

1. Create a permanent admin user.
2. Add users to the `5GMETA` realm.
3. Make any other necessary Keycloak configuration.

#### MariaDB

Ensure that the databases have been automatically created and initialised.

## Optional: Istio / Gateway API

The chart can optionally install [Istio](https://istio.io/) and render [Gateway API](https://gateway-api.sigs.k8s.io/) resources (`Gateway` + `HTTPRoute`) that route traffic to the APISIX gateway. This is **opt-in** and disabled by default, so a plain install (e.g. on Minikube) stays lightweight and does not require the Gateway API CRDs.

Enable it with:

```bash
helm install cloud-platform deploy/helm/cloud-platform-chart \
  -n cloud-platform --create-namespace \
  --set istio.enabled=true \
  ... # credentials as above
```

When `istio.enabled=true`:

- The Istio `base` (CRDs, including Gateway API) and `istiod` (control plane) subcharts are installed.
- A `Gateway` named `cloud-platform-gw` is created in the `istio-ingress` namespace (configurable via `istio.gatewayNamespace`), and an `HTTPRoute` routes `global.cloudplatform.hostname` to the `apisix-gateway` service.

> The Istio chart repository publishes `base`, `istiod`, `gateway`, `cni` and `ztunnel` charts — there is no chart named `istio`. The chart uses `base` + `istiod`; `istiod` programs the Gateway API resources.

## Cloud Platform on EKS <a name="cloud-platform-eks"></a>

The [5GMETA](https://cordis.europa.eu/project/id/957360) Cloud Platform was tested during the project on an [Amazon Elastic Kubernetes Service (EKS)](https://aws.amazon.com/eks/) cluster, as illustrated by the architecture diagram below. The figure also displays the different services exposed by the Cloud Platform:

<p align="center">
<img src="./docs/images/Cloud%20Architecture.png" alt="Cloud Platform Architecture">
</p>

For more details on using EKS, see [Deployment details on EKS](./docs/deployment-options/eks.md).

## Development

The API server lives in [`src/apiserver`](src/apiserver). It is a [Connexion](https://connexion.readthedocs.io/) / Flask app served by uvicorn.

### Quick start

```bash
# From the repository root
make dev-deps          # install runtime + dev dependencies
make test              # run the offline unit tests (no database needed)
make lint              # ruff: syntax errors / undefined names
make run               # run the API server on :5000
```

Or manually:

```bash
cd src/apiserver/src
python -m pip install -r requirements-dev.txt
python -m pytest -q          # offline unit tests
python -m openapi_server     # serve on http://0.0.0.0:5000
```

- Runtime dependencies: `requirements.txt` (compatible ranges); exact resolved versions for reproducible builds/CI are in `requirements.lock`.
- A dependency-free liveness endpoint is exposed at `GET /api/v1/health` (returns `{"status": "ok"}`). It is used by the Docker `HEALTHCHECK` and the Kubernetes liveness/readiness probes.
- The offline unit tests cover input validation (SQL/ksqlDB injection hardening) and the controller refactor. The legacy generated controller stubs are integration tests that require a live database and are excluded from the default offline run (see `pytest.ini`).
- API usage examples (northbound/southbound curl calls) are in [`src/apiserver/DEV.md`](src/apiserver/DEV.md).

### Helm chart checks

```bash
make helm-deps           # helm dependency update
make helm-lint           # lint with CI dummy values
make helm-template       # render default values
make helm-template-istio # render with Istio / Gateway API enabled
```

### Container image

```bash
make docker-build        # builds cloud-platform-apiserver:dev
```

The image is based on `python:3.13-slim`, installs the pinned `requirements.lock`, runs as a non-root user, and includes a `HEALTHCHECK`.

### Continuous integration

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on every push to `main` and on pull requests:

- **API server** — ruff lint + offline unit tests on Python 3.13.
- **Helm** — `helm dependency update`, `helm lint`, and `helm template` in both default and Istio-enabled modes.
- **Docker** — builds the API server image (no push).

Run the same checks locally with `make ci`.

## Uninstalling the Cloud Platform

### Manually

```bash
helm -n cloud-platform uninstall cloud-platform
kubectl -n cloud-platform delete all --all
kubectl delete ns cloud-platform
```

## Credits

- Djibrilla Amadou Kountche

## Roadmap

1. Consolidate the relevant information from [platform-config](https://github.com/5gmeta/platform-config) into this README.
2. Re-draw the architecture diagrams.

## License

Licensed under the [European Union Public Licence v1.2 (EUPL-1.2)](LICENSE).
