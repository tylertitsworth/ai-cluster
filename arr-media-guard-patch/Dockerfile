# Temporary EPERM workaround for arr-media-guard, see sitecustomize.py.
# Remove this image and point the chart back at ghcr.io/samwiseg0/arr-media-guard
# once upstream forgives PermissionError itself.
FROM ghcr.io/samwiseg0/arr-media-guard:latest@sha256:af655e1621ac58d45edac66bf495a30a33fbacb135f5d10e0aee2c134528af24

COPY sitecustomize.py /opt/amg-patch/sitecustomize.py
ENV PYTHONPATH=/opt/amg-patch
