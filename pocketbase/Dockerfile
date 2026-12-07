# PocketBase identity provider. Downloads the official release binary for the build
# platform (amd64 or arm64, so it also works on Apple Silicon).
FROM alpine:3.20

ARG PB_VERSION=0.40.6
ARG TARGETARCH

RUN apk add --no-cache ca-certificates unzip wget \
 && wget -q -O /tmp/pb.zip \
    "https://github.com/pocketbase/pocketbase/releases/download/v${PB_VERSION}/pocketbase_${PB_VERSION}_linux_${TARGETARCH:-amd64}.zip" \
 && unzip -q /tmp/pb.zip pocketbase -d /pb \
 && rm /tmp/pb.zip \
 && adduser -D -H pb \
 && mkdir -p /pb/pb_data \
 && chown -R pb:pb /pb

COPY --chown=pb:pb pb_migrations /pb/pb_migrations
COPY --chown=pb:pb --chmod=755 entrypoint.sh /pb/entrypoint.sh

USER pb
WORKDIR /pb
EXPOSE 8090

HEALTHCHECK --interval=5s --timeout=3s --retries=20 \
  CMD wget -q -O /dev/null http://127.0.0.1:8090/api/health || exit 1

ENTRYPOINT ["/pb/entrypoint.sh"]
