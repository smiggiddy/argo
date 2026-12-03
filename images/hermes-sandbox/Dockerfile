FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl file git jq openssh-server procps ripgrep \
    && rm -rf /var/lib/apt/lists/* /etc/ssh/ssh_host_* \
    && useradd --uid 1000 --create-home --shell /bin/bash sandbox \
    && echo 'export PATH="/opt/tools/bin:$PATH"' > /etc/profile.d/tools.sh

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY sshd_config /etc/ssh/sshd_config

USER 1000
EXPOSE 2222
CMD ["/usr/sbin/sshd", "-D", "-e"]
