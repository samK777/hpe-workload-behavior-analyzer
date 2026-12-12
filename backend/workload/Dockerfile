# the agent's test workloads; built on first use (app/services/containers.py)
FROM python:3.12-alpine
RUN pip install --no-cache-dir psutil
COPY hpe_workload_generators.py runner.py /work/
WORKDIR /work
ENTRYPOINT ["python", "-u", "runner.py"]
