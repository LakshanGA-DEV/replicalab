# Sandbox image. It holds an interpreter, pinned libraries and one script, nothing else.
#   docker build -t replicalab/runner-sklearn:1.2.0 backend/runner
#   docker build -t replicalab/runner-torch:1.2.0 --build-arg REQUIREMENTS=requirements-torch.txt \
#     --build-arg EXTRA_INDEX=https://download.pytorch.org/whl/cpu backend/runner
ARG BASE_IMAGE=python:3.12-slim-bookworm
FROM ${BASE_IMAGE}
ARG REQUIREMENTS=requirements.txt
ARG EXTRA_INDEX=
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
COPY requirements*.txt /opt/runner/
RUN python3 -m pip install ${EXTRA_INDEX:+--extra-index-url ${EXTRA_INDEX}} \
      -r /opt/runner/${REQUIREMENTS} && mkdir -p /work/input /work/output
COPY replicalab_runner.py /opt/runner/replicalab_runner.py
USER 65534:65534
WORKDIR /work
ENTRYPOINT ["python3", "-B", "/opt/runner/replicalab_runner.py"]
