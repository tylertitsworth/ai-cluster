# Devtools sandbox image: python 3.13 slim base with git, curl, jq,
# helm and kubectl baked in. Runtime apt bootstrap does not work inside
# the gVisor sandbox (no CA store for https apt, egress gateway denies
# http apt, apt privilege-drop fails under gVisor), so the tools are
# installed at build time instead.
FROM docker.io/library/python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

ARG HELM_VERSION=3.22.2
ARG KUBECTL_VERSION=1.32.2
ARG TARGETARCH

RUN apt-get update \
  && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    git \
    jq \
    tar \
  && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    arch="$TARGETARCH"; \
    if [ "$arch" = "arm64" ]; then helm_arch="arm64"; kubectl_arch="arm64"; \
    else helm_arch="amd64"; kubectl_arch="amd64"; fi; \
    curl -fsSL "https://get.helm.sh/helm-v${HELM_VERSION}-linux-${helm_arch}.tar.gz" -o /tmp/helm.tgz; \
    curl -fsSL "https://get.helm.sh/helm-v${HELM_VERSION}-linux-${helm_arch}.tar.gz.sha256sum" -o /tmp/helm.sha256sum; \
    cd /tmp; \
    echo "$(cat helm.sha256sum)  helm.tgz" | sha256sum -c -; \
    tar xzf helm.tgz; \
    install -m 0755 "linux-${helm_arch}/helm" /usr/local/bin/helm; \
    rm -rf /tmp/helm.tgz /tmp/helm.sha256sum "linux-${helm_arch}"; \
    curl -fsSL "https://dl.k8s.io/release/v${KUBECTL_VERSION}/bin/linux/${kubectl_arch}/kubectl" -o /usr/local/bin/kubectl; \
    curl -fsSL "https://dl.k8s.io/release/v${KUBECTL_VERSION}/bin/linux/${kubectl_arch}/kubectl.sha256" -o /tmp/kubectl.sha256; \
    echo "$(cat /tmp/kubectl.sha256)  /usr/local/bin/kubectl" | sha256sum -c -; \
    chmod 0755 /usr/local/bin/kubectl; \
    rm -f /tmp/kubectl.sha256

RUN pip install --no-cache-dir yamllint check-jsonschema
