# OpenSSH staging template

This is a hardened configuration/launchd template only; the OpenSSH binary has not been cross-built or installed. It is intentionally not added to the root image automatically.

Before enabling it:

1. Build and test an arm64 `sshd` plus `sftp-server` against the exact iOS 16.7.16 root's libraries and ABI.
2. Confirm the USB CDC-ECM interface has the example address `192.168.7.2`; otherwise change `ListenAddress` to a verified private link address. Do not bind to all interfaces during bring-up.
3. Generate a fresh Ed25519 host key on the device. Never ship a shared host key.
4. Install only the user's public key in `/private/var/root/.ssh/authorized_keys`, with `.ssh` mode 0700 and `authorized_keys` mode 0600.
5. Validate `sshd -t -f /private/etc/ssh/sshd_config`, plist syntax, launchd startup and shutdown, and a host-key-pinned connection over USB.

Password authentication, keyboard-interactive authentication, TCP forwarding, agent forwarding and tunnel support are disabled. The launchd job is a template and must not be enabled until the interface is up; launchd does not automatically retry a failed one-shot launch when `KeepAlive` is false.
