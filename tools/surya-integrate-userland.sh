#!/bin/bash
# Stage OpenSSH templates + Procursus/Sileo bootstrap scaffolding into an
# existing mounted iOS 16.7.16 (20H392) rootfs directory.
#
# Usage: bash tools/surya-integrate-userland.sh /path/to/mounted/ios-root
#
# SAFETY:
# - Never writes to a block device or modifies Android partitions.
# - Does NOT ship static SSH host keys or a default root password.
# - PasswordAuthentication stays disabled; supply your own authorized_keys.
set -euo pipefail

if [ "$#" -ne 1 ]; then
    echo "Usage: $0 <mounted-ios-rootfs-dir>" >&2
    exit 1
fi

ROOT="$1"
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
if [ ! -d "$ROOT/System/Library" ]; then
    echo "error: '$ROOT' does not look like an iOS rootfs (missing System/Library)" >&2
    exit 1
fi

echo "[*] Staging OpenSSH launchd plist & hardened sshd_config..."
mkdir -p "$ROOT/Library/LaunchDaemons"
mkdir -p "$ROOT/etc/ssh"
mkdir -p "$ROOT/private/var/root/.ssh"
chmod 700 "$ROOT/private/var/root/.ssh"

cp "$REPO_DIR/surya/openssh/com.openssh.sshd.plist.template" \
   "$ROOT/Library/LaunchDaemons/com.openssh.sshd.plist"
cp "$REPO_DIR/surya/openssh/sshd_config.template" \
   "$ROOT/etc/ssh/sshd_config"
chmod 644 "$ROOT/Library/LaunchDaemons/com.openssh.sshd.plist"
chmod 644 "$ROOT/etc/ssh/sshd_config"

echo "[*] Staging Procursus/Sileo directory skeleton & APT sources..."
mkdir -p "$ROOT/var/jb/etc/apt/sources.list.d"
mkdir -p "$ROOT/var/jb/Library/dpkg"
cat > "$ROOT/var/jb/etc/apt/sources.list.d/procursus.sources" <<'EOF'
Types: deb
URIs: https://apt.procurs.us/
Suites: iphoneos-arm64/1900
Components: main
EOF

cat > "$ROOT/var/jb/etc/apt/sources.list.d/sileo.sources" <<'EOF'
Types: deb
URIs: https://repo.getsileo.app/
Suites: ./
Components:
EOF

echo "[*] Staged templates successfully."
echo "[!] Remaining on-device / build-host steps:"
echo "    1. Install arm64 iOS OpenSSH binaries (sshd, ssh-keygen, sftp-server)."
echo "    2. Install your public key to /private/var/root/.ssh/authorized_keys (0600)."
echo "    3. Generate host keys on-device (ssh-keygen -A)."
echo "    4. Extract a signed Procursus iphoneos-arm64 bootstrap + Sileo.app."
