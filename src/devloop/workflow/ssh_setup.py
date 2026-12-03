"""Public SSH authorization instructions shared by new and resumed setup."""

import shlex


def ssh_setup_command(public_key):
    authorized = shlex.quote("restrict " + public_key)
    # Existing authorized_keys files need not end in a newline. Keep every
    # existing byte and always start our key on its own line; retries are inert.
    return (
        "umask 077 && mkdir -p ~/.ssh && touch ~/.ssh/authorized_keys && "
        "chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys && "
        f"(grep -qxF {authorized} ~/.ssh/authorized_keys || "
        f"printf '\\n%s\\n' {authorized} >> ~/.ssh/authorized_keys) && "
        "ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub -E sha256"
    )
