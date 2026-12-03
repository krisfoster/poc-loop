# syntax=docker/dockerfile:1
# The build stage runs natively: it only downloads, checks and unpacks.
FROM --platform=$BUILDPLATFORM alpine:3.20@sha256:d9e853e87e55526f6b2917df91a2115c36dd7c696a35be12163d44e6e2a4b6bc AS build
ARG TARGETARCH
ARG BUILDARCH
ARG GITLEAKS_VERSION
ARG TYPOS_VERSION
# Published SHA-256 of each release asset (gitleaks_<v>_checksums.txt, and the GitHub release asset digests for typos).
ARG GITLEAKS_SHA256_arm64=e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080
ARG GITLEAKS_SHA256_amd64=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
ARG TYPOS_SHA256_arm64=836dc050ba38f728ec8ed35ecb6d47d2959a8a6a9f22003c2dac0e08e605f7e6
ARG TYPOS_SHA256_amd64=e9f7ad767336661a22b4977e929bdb8fef3d3d1ddb630e0cace651058e762681
RUN set -eu; apk add --no-cache curl >/dev/null; \
    case "$TARGETARCH" in \
      arm64) gl=arm64; ty=aarch64; gls=$GITLEAKS_SHA256_arm64; tys=$TYPOS_SHA256_arm64 ;; \
      amd64) gl=x64; ty=x86_64; gls=$GITLEAKS_SHA256_amd64; tys=$TYPOS_SHA256_amd64 ;; \
      *) echo "unsupported arch $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    curl -fsSLo gl.tgz "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_${gl}.tar.gz"; \
    curl -fsSLo ty.tgz "https://github.com/crate-ci/typos/releases/download/v${TYPOS_VERSION}/typos-v${TYPOS_VERSION}-${ty}-unknown-linux-musl.tar.gz"; \
    echo "$gls  gl.tgz" | sha256sum -c -; \
    echo "$tys  ty.tgz" | sha256sum -c -; \
    mkdir -p /out/usr/local/bin x; \
    tar -xzf gl.tgz -C x gitleaks; \
    tar -xzf ty.tgz -C x ./typos; \
    install -m 0755 x/gitleaks x/typos /out/usr/local/bin/; \
    # The checksums pin the content. The version check runs the binaries, so only when they are native: the Go
    # runtime in gitleaks crashes under QEMU.
    if [ "$TARGETARCH" = "$BUILDARCH" ]; then \
      /out/usr/local/bin/gitleaks version | grep -q "${GITLEAKS_VERSION}"; \
      /out/usr/local/bin/typos --version | grep -q "${TYPOS_VERSION}"; \
    fi

# The overlay: two static binaries, nothing else.
FROM scratch
COPY --from=build /out/ /
