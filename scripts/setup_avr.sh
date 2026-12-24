#!/bin/bash
# Builds the AVR confirm toolchain from official source releases:
#   binutils + gcc (C only) + avr-libc  -> avr-gcc for the ATmega328P
#   simavr                              -> static library used by the confirm harness
#
# Nothing is installed system-wide. Everything goes to ~/.quietfault/toolchain
# (override with QF_TOOLCHAIN). The prefix must not contain spaces, because the
# GNU build systems cannot handle them; the project folder itself may.
#
# Every download is checked against a pinned SHA-256 before it is used.
set -euo pipefail

PREFIX="${QF_TOOLCHAIN:-$HOME/.quietfault/toolchain}"
WORK="${QF_TOOLCHAIN_BUILD:-$HOME/.quietfault/build}"
JOBS="$(sysctl -n hw.ncpu 2>/dev/null || nproc)"
BREW="$(brew --prefix 2>/dev/null || echo /usr/local)"

case "$PREFIX$WORK" in *" "*) echo "error: toolchain path must not contain spaces: $PREFIX"; exit 1;; esac

BINUTILS=binutils-2.47
GCC=gcc-14.4.0
AVRLIBC=avr-libc-2.2.1
SIMAVR=simavr-1.8

mkdir -p "$PREFIX" "$WORK"
export PATH="$PREFIX/bin:$PATH"

fetch() { # file sha256 url...
  local file="$WORK/$1" sum="$2"; shift 2
  if [ ! -f "$file" ]; then
    for url in "$@"; do
      echo "download $url"
      if curl -sSfL --retry 3 -o "$file.part" "$url"; then mv "$file.part" "$file"; break; fi
    done
  fi
  echo "$sum  $file" | shasum -a 256 -c - >/dev/null || { echo "error: checksum mismatch for $file"; exit 1; }
}
step() { echo; echo "== $* ($(date +%H:%M:%S))"; }

for dep in gmp mpfr mpc isl; do
  [ -e "$BREW/include/$dep.h" ] || [ -d "$BREW/include/$dep" ] || {
    echo "error: missing $dep. Run: brew install gmp mpfr libmpc isl"; exit 1; }
done

if [ ! -x "$PREFIX/bin/avr-as" ]; then
  step "$BINUTILS"
  fetch $BINUTILS.tar.bz2 3068128c75cda9f898ccb4211d360246e8e195ffcc9dfb655b23ae23a54800e8 \
    https://ftpmirror.gnu.org/gnu/binutils/$BINUTILS.tar.bz2 https://ftp.gnu.org/gnu/binutils/$BINUTILS.tar.bz2
  rm -rf "$WORK/$BINUTILS" "$WORK/b-binutils"; tar xjf "$WORK/$BINUTILS.tar.bz2" -C "$WORK"
  mkdir "$WORK/b-binutils"; cd "$WORK/b-binutils"
  "../$BINUTILS/configure" --target=avr --prefix="$PREFIX" --disable-nls --disable-gdb --disable-sim \
    --disable-werror --with-system-zlib --without-zstd > configure.log 2>&1
  make -j"$JOBS" MAKEINFO=true > make.log 2>&1 || { tail -30 make.log; exit 1; }
  make install MAKEINFO=true > install.log 2>&1
fi

if [ ! -x "$PREFIX/bin/avr-gcc" ]; then
  step "$GCC (several minutes)"
  fetch $GCC.tar.xz 752b6f567beac83159c77a7680b1316bdd784738bff9a9d070112c09da90f6d9 \
    https://ftpmirror.gnu.org/gcc/$GCC/$GCC.tar.xz https://ftp.gnu.org/gnu/gcc/$GCC/$GCC.tar.xz
  rm -rf "$WORK/$GCC" "$WORK/b-gcc"; tar xJf "$WORK/$GCC.tar.xz" -C "$WORK"
  mkdir "$WORK/b-gcc"; cd "$WORK/b-gcc"
  # 32-bit double only: otherwise the run-time library is built three times
  "../$GCC/configure" --target=avr --prefix="$PREFIX" --enable-languages=c --disable-nls \
    --disable-libssp --disable-shared --disable-threads --disable-libgomp --with-dwarf2 --with-avrlibc \
    --with-double=32 --with-long-double=32 --disable-gcov \
    --with-system-zlib --without-zstd --with-gmp="$BREW" --with-mpfr="$BREW" --with-mpc="$BREW" --with-isl="$BREW" \
    > configure.log 2>&1
  make -j"$JOBS" MAKEINFO=true > make.log 2>&1 || { grep -m5 -E "error:|Error " make.log; tail -20 make.log; exit 1; }
  make install MAKEINFO=true > install.log 2>&1
fi

if [ ! -f "$PREFIX/avr/include/avr/io.h" ]; then
  step "$AVRLIBC"
  fetch $AVRLIBC.tar.bz2 006a6306cbbc938c3bdb583ac54f93fe7d7c8cf97f9cde91f91c6fb0273ab465 \
    https://github.com/avrdudes/avr-libc/releases/download/avr-libc-2_2_1-release/$AVRLIBC.tar.bz2
  rm -rf "$WORK/$AVRLIBC"; tar xjf "$WORK/$AVRLIBC.tar.bz2" -C "$WORK"; cd "$WORK/$AVRLIBC"
  # Only the parts for the ATmega328P (architecture avr5) are built. Dependency
  # tracking is switched off: for 350 device folders it alone takes very long.
  env -u CC -u CFLAGS ./configure --prefix="$PREFIX" --host=avr --disable-dependency-tracking > configure.log 2>&1
  for part in include common/include avr/lib/avr5 avr/devices/atmega328p; do
    [ -f "$part/Makefile" ] || continue
    make -j"$JOBS" -C "$part" install >> make.log 2>&1 || { tail -30 make.log; exit 1; }
  done
fi

if [ ! -f "$PREFIX/simavr/lib/libsimavr.a" ]; then
  step "$SIMAVR"
  fetch $SIMAVR.tar.gz 51e2682d23fb4843191ee81dadcb5488fa6194553a108bbd6e60e8b1260269d6 \
    https://github.com/buserror/simavr/archive/refs/tags/v1.8.tar.gz
  rm -rf "$WORK/$SIMAVR"; tar xzf "$WORK/$SIMAVR.tar.gz" -C "$WORK"; cd "$WORK/$SIMAVR/simavr"
  # HOMEBREW_PREFIX points nowhere on purpose: simavr then skips its check for
  # a Homebrew avr-gcc and libelf. The harness loads Intel HEX, so libelf is
  # not needed. -idirafter lets the cores find avr-libc headers without
  # shadowing the Mac's own stdio.h and friends.
  CFLAGS="-idirafter $PREFIX/avr/include -Wno-error" make HOMEBREW_PREFIX=/nonexistent RELEASE=1 obj config > make.log 2>&1
  CFLAGS="-idirafter $PREFIX/avr/include -Wno-error" make HOMEBREW_PREFIX=/nonexistent RELEASE=1 libsimavr >> make.log 2>&1 \
    || { tail -30 make.log; exit 1; }
  mkdir -p "$PREFIX/simavr/include/avr" "$PREFIX/simavr/lib"
  cp sim/*.h sim_core_*.h "$PREFIX/simavr/include/"; cp sim/avr/*.h "$PREFIX/simavr/include/avr/"
  cp obj-*/libsimavr.a "$PREFIX/simavr/lib/"; cp ../COPYING "$PREFIX/simavr/"
fi

step "done"
"$PREFIX/bin/avr-gcc" --version | head -1
ls -l "$PREFIX/simavr/lib/libsimavr.a"
echo "Toolchain: $PREFIX   (build folder $WORK can be deleted)"
