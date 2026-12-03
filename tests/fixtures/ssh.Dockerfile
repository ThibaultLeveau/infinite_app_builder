FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends openssh-server git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /bin/sh synthetic && passwd -d synthetic \
    && mkdir -p /run/sshd /srv/synthetic /home/synthetic/.ssh \
    && chown -R synthetic:synthetic /srv/synthetic /home/synthetic/.ssh \
    && chmod 700 /home/synthetic/.ssh \
    && ssh-keygen -A \
    && printf 'PasswordAuthentication no\nPermitEmptyPasswords no\nPermitRootLogin no\nAllowUsers synthetic\n' > /etc/ssh/sshd_config.d/synthetic.conf
CMD ["/usr/sbin/sshd", "-D", "-e"]
