# the agent's test workloads; built from backend/ on first use
FROM python:3.12-alpine
RUN pip install --no-cache-dir psutil
COPY app/core/hpe_workload_generators.py workload/runner.py /work/
WORKDIR /work
ENTRYPOINT ["python", "-u", "runner.py"]
