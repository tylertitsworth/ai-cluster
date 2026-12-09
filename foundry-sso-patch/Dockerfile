# Restricts foundry-sso's join page to the Foundry user each Authentik identity is
# mapped to; see joinable.sed. Revert to ghcr.io/drakknar/foundry-sso once upstream
# offers the same rule.
FROM ghcr.io/drakknar/foundry-sso:13@sha256:a98ebcdfd999f99d5c39f1a15f33ae511615478f98686603ae570d15d563962a

COPY joinable.sed /tmp/joinable.sed
RUN sed -i -f /tmp/joinable.sed /app/server.js \
 && grep -qF "const me = playerOf(users, ak, world)" /app/server.js
