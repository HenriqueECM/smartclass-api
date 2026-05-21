FROM _PYTHON_DOCKER_IMAGE_

ARG PYTHON_VERSION
ARG NEXUS_USERNAME
ARG NEXUS_PASSWORD


RUN apt-get update && apt-get install -y --no-install-recommends \
    poppler-utils \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/app

COPY . .

RUN pip config set global.trusted-host "nexus3.weg.net pypi.python.org pypi.org"; \

    pip config set global.index "https://$NEXUS_USERNAME:$NEXUS_PASSWORD@nexus3.weg.net/repository/Pygroup/pypi"; \
    pip config set global.index-url "https://$NEXUS_USERNAME:$NEXUS_PASSWORD@nexus3.weg.net/repository/Pygroup/simple";

RUN pip install --no-cache-dir -r requirements.txt

ENV TZ America/Sao_Paulo

CMD uvicorn app.main:app --host 0.0.0.0 --port 80 --log-level warning
