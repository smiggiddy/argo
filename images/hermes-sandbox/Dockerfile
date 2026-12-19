FROM python:3.15-slim-trixie@sha256:614f36057c9e5cc2d5e0f537d9e6986170e27bc010d05aefe969ab3e11da9f5f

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
