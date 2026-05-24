# System Administration

Notes on managing Linux systems, containers, and declarative configuration.

## Nix Package Manager

Nix is a purely functional package manager that treats packages as immutable values.

### Derivations

A derivation is a Nix expression that describes how to build a package. Derivations are functions that take dependencies as inputs and produce a build result. They are hashed, cached, and reproducible.

### Flakes

Nix flakes provide a standardized interface for Nix projects. A `flake.nix` file declares inputs (dependencies), outputs (packages, dev shells, NixOS modules), and a lock file pins exact revisions. Flakes enable hermetic evaluation and improve reproducibility.

### Garbage Collection

Unused paths in the Nix store can be collected with `nix-collect-garbage`. Generations of profiles can be cleaned up with `nix profile wipe-history`. The `nix store optimise` command hard-links identical files to save disk space.

## Docker

Docker provides operating-system-level virtualization for running software in isolated containers.

### Dockerfile

A Dockerfile defines a container image as a sequence of build steps. Each instruction creates a new layer. Multi-stage builds reduce final image size by separating build-time dependencies from runtime artifacts.

### Compose

Docker Compose defines multi-container applications in a YAML file. Services, networks, and volumes are declared declaratively. The `docker compose up` command orchestrates the entire stack.

## Systemd

Systemd is the init system and service manager for most modern Linux distributions.

### Units

Systemd manages services, sockets, timers, and mount points through unit files. Unit files declare dependencies, execution environment, and restart policies.

### Journal

The systemd journal is a structured, indexed log stored in binary format. `journalctl` provides powerful filtering: by time, service, priority, or unit. Journals can be forwarded to syslog or exported in JSON format.
