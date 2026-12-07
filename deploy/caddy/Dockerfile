# Caddy with the rate-limit module (github.com/mholt/caddy-ratelimit), which the stock image lacks.
FROM caddy:2-builder AS builder
RUN xcaddy build --with github.com/mholt/caddy-ratelimit

FROM caddy:2
COPY --from=builder /usr/bin/caddy /usr/bin/caddy
