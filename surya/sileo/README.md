# Sileo readiness

Sileo is not yet staged or enabled. Do not add a downloaded Sileo IPA and call the port complete.

Required prerequisites, in order:

1. A writable, recoverable root filesystem on Surya.
2. A package bootstrap compatible with the target iOS 16.7.16 arm64 userland (APT/dpkg, shell/core utilities, certificates and dependency libraries).
3. A working package trust/install/remove/rollback path with correct ownership and permissions.
4. A supported application/tweak injection model. The present sweet-derived tree relaxes or stubs several Apple security components for bring-up; that is not the same thing as a tested injection substrate.
5. A Sileo build matching the bootstrap and iOS ABI, with its helper services and package-manager paths configured.

Acceptance test: install a harmless test package, verify its files and launchd integration, upgrade it, remove it cleanly, and recover from an interrupted transaction before installing Sileo. Until then, Sileo remains a later-stage target.
