# Patches foundry-sso: each Authentik identity may only join as the Foundry user(s)
# it is mapped to, and the join redirect no longer forces a phone/desktop mode.
# See patch.sed. Revert to ghcr.io/drakknar/foundry-sso once upstream offers the same.
FROM ghcr.io/drakknar/foundry-sso:13@sha256:a98ebcdfd999f99d5c39f1a15f33ae511615478f98686603ae570d15d563962a

COPY patch.sed /tmp/patch.sed
RUN sed -i -f /tmp/patch.sed /app/server.js \
 && grep -qF "USER_MAP, inWorld" /app/server.js \
 && grep -qF "const names = inWorld(USER_MAP, world)" /app/server.js \
 && ! grep -qF 'searchParams.set("phone"' /app/server.js
