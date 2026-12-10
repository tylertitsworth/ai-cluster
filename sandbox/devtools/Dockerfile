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
    if [ "$TARGETARCH" = "arm64" ]; then \
      helm_arch="arm64"; kubectl_arch="arm64"; \
      helm_sha256="1206981b10ab2ec836a94c9b9041712baf465d58bf89841d57366d4e04c80e7d"; \
      kubectl_sha256="7381bea99c83c264100f324c2ca6e7e13738a73b8928477ac805991440a065cd"; \
    else \
      helm_arch="amd64"; kubectl_arch="amd64"; \
      helm_sha256="ceb5ab7ba9f8e973a79c23fe68b5932dbf4f943cb2de0679aaf54e68794a9ffd"; \
      kubectl_sha256="4f6a959dcc5b702135f8354cc7109b542a2933c46b808b248a214c1f69f817ea"; \
    fi; \
    curl -fsSL "https://get.helm.sh/helm-v${HELM_VERSION}-linux-${helm_arch}.tar.gz" -o /tmp/helm.tgz; \
    echo "${helm_sha256}  /tmp/helm.tgz" | sha256sum -c -; \
    cd /tmp; \
    tar xzf helm.tgz; \
    install -m 0755 "linux-${helm_arch}/helm" /usr/local/bin/helm; \
    rm -rf /tmp/helm.tgz "linux-${helm_arch}"; \
    curl -fsSL "https://dl.k8s.io/release/v${KUBECTL_VERSION}/bin/linux/${kubectl_arch}/kubectl" -o /usr/local/bin/kubectl; \
    echo "${kubectl_sha256}  /usr/local/bin/kubectl" | sha256sum -c -; \
    chmod 0755 /usr/local/bin/kubectl

RUN pip install --no-cache-dir yamllint check-jsonschema
