#!/bin/bash
# Runs a command that is not trusted, such as the tests of a stranger's pull request: no network but a loopback of its own, no
# credentials and no environment of the caller, the user nobody without any capability, and a file system of its own that holds
# the system folders and the ones named here. Only the folders after --rw can be written. Needs root for the namespaces.
#
#   confine.sh [--ro DIR]... [--rw DIR]... [--cd DIR] [--set NAME=VALUE]... -- command [argument]...
set -euo pipefail
ro=(); rw=(); vars=(); cd=/tmp
while [ $# -gt 0 ]; do
  case "$1" in
    --ro) ro+=("$2"); shift 2 ;;
    --rw) rw+=("$2"); shift 2 ;;
    --cd) cd=$2; shift 2 ;;
    --set) vars+=("$2"); shift 2 ;;
    --) shift; break ;;
    *) echo "confine.sh: $1?" >&2; exit 2 ;;
  esac
done
export CONFINE_RO="$(printf '%s\n' "${ro[@]:-}")" CONFINE_RW="$(printf '%s\n' "${rw[@]:-}")" CONFINE_CD="$cd"
exec unshare --mount --net --pid --fork --kill-child --ipc --uts --mount-proc bash -c '
  set -euo pipefail
  mount --make-rprivate /
  ip link set lo up 2>/dev/null || python3 -I -c "import fcntl, socket, struct
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
    fcntl.ioctl(s, 0x8914, struct.pack(\"16sh14x\", b\"lo\", 0x41))" || true  # without iproute2
  new=/mnt  # an empty mount point; the mounts below are gone with this process
  mount -t tmpfs -o size=2g,mode=755,nosuid,nodev tmpfs "$new"
  bind() {  # a folder or a single file
    if [ -d "$1" ]; then mkdir -p "$new$1"; else mkdir -p "$new$(dirname "$1")"; touch "$new$1"; fi
    mount --bind "$1" "$new$1"; mount -o "remount,bind,nosuid,$2" "$new$1"
  }
  for d in /usr /etc /bin /sbin /lib /lib64; do
    if [ -L "$d" ]; then cp -a "$d" "$new$d"; elif [ -d "$d" ]; then bind "$d" ro; fi
  done
  mkdir -p "$new/proc" "$new/dev/shm" "$new/tmp"; chmod 1777 "$new/tmp" "$new/dev/shm"
  mount -t proc -o ro,nosuid,nodev,noexec proc "$new/proc"
  for n in null zero full random urandom; do touch "$new/dev/$n"; mount --bind "/dev/$n" "$new/dev/$n"; done
  while read -r d; do [ -z "$d" ] || bind "$d" ro; done <<< "$CONFINE_RO"
  while read -r d; do [ -z "$d" ] || { chown 65534:65534 "$d"; bind "$d" rw; }; done <<< "$CONFINE_RW"
  n=$1; shift; set_=("${@:1:n}"); shift "$n"
  cd "$new"
  exec chroot "$new" /usr/bin/setpriv --reuid=65534 --regid=65534 --clear-groups --no-new-privs --inh-caps=-all --bounding-set=-all \
    /usr/bin/env -i PATH=/usr/bin:/bin HOME=/tmp TMPDIR=/tmp LANG=C.UTF-8 USER=nobody "${set_[@]}" /bin/bash -c "ulimit -u 512; ulimit -c 0; cd \"\$1\" && shift && exec \"\$@\"" run "$CONFINE_CD" "$@"
' confine "${#vars[@]}" ${vars[@]+"${vars[@]}"} "$@"
