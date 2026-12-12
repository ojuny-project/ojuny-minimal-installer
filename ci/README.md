# ojuny-minimal-installer CI targets

`ci/build` aggregates every derivation in `packages.x86_64-linux` plus every
`nixosConfigurations` toplevel.

`ci/checks` runs the light product checks and the checks in `tests/light-nix`,
including the fixture hosts and the Python checks. It excludes the ISO checks
and the default aggregate so it does no ISO or VM work.

`ci/isos` runs the online and discovery ISO size checks plus the scripted test
ISO image checks. `ci/vmTests` runs the ISO boot, TUI serial, TUI script and
installed-disk checks from `tests/heavy-checks.nix`.

Every target flake exposes one job: `hydraJobs.x86_64-linux.full`.

## Systems

Only `x86_64-linux` is exposed. The main flake is x86-only: `systems` is
`[ "x86_64-linux" ]`, the TTY installer and its ISO images are x86_64-only, and
no aarch64 package set exists to aggregate or check.

## Run locally

Build the aggregate from inside the target directory:

```sh
cd ci/build
nix build .#hydraJobs.x86_64-linux.full
```

```sh
cd ci/checks
nix build .#hydraJobs.x86_64-linux.full
```

The other targets follow the same form, for example `ci/isos` and
`ci/vmTests`.

## Check the target shape without building

```sh
nix eval --option allow-import-from-derivation true --option pure-eval true \
  --option flake-registry "" --no-write-lock-file \
  "git+file://$PWD?dir=ci/checks#hydraJobs" --apply builtins.attrNames
```

Replace `checks` with any target name. The result is `[ "x86_64-linux" ]`.

## Lock file

`ci/<target>/flake.lock` is generated once with `nix flake lock` inside the
target directory. It locks `target` to `path:../..` with no `narHash`, `rev` or
`lastModified`, so a parent source change stays visible without a lock update.
Do not run `nix flake update` and do not edit the lock.
