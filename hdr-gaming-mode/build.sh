#!/bin/bash
# Builds the three programs in a container. Everything lands in ./work next to this script; nothing is installed.
# Needs podman and git, and about an hour the first time.
set -euo pipefail
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); work=$here/work; box=rubylight-build; jobs=${JOBS:-6}
mkdir -p "$work"
get() { # folder, repository, tag, commit, patch
	[ -e "$work/$1" ] && return
	git clone -q --depth 1 --branch "$3" "$2" "$work/$1"
	[ "$(git -C "$work/$1" rev-parse HEAD)" = "$4" ] || { echo "$1: tag $3 is not commit $4 any more" >&2; exit 1; }
	git -C "$work/$1" apply --index "$here/patches/$5"
}
gs=https://github.com/ValveSoftware/gamescope gc=6fc797004c4524041cc2dcb996eb9c8cdf956f20
get gamescope-session $gs 3.17.2 $gc gamescope-3.17.2-gaming-mode-screen.patch
get gamescope-private $gs 3.17.2 $gc gamescope-3.17.2-private-screen.patch
get rubylight https://github.com/RamazanKara/Rubylight v8.1.6 16f67e120b7915c6653bb2445a043888a3f6f76c rubylight-8.1.6-gaming-mode-screen.patch

podman container exists $box || podman run -d --name $box -v "$work":/src docker.io/library/archlinux:latest sleep infinity
podman start $box >/dev/null
in_box() { podman exec -w "/src/$1" $box sh -c "$2"; }
in_box . "pacman -Syu --noconfirm --needed base-devel meson ninja cmake git glslang vulkan-headers vulkan-icd-loader \
	wayland-protocols glm stb benchmark hwdata lcms2 libavif libcap libdecor libdrm libei libinput pipewire libx11 libxcb \
	libxcomposite libxcursor libxdamage libxext libxfixes libxi libxkbcommon libxmu libxrender libxres libxtst libxxf86vm \
	luajit pixman sdl2-compat seatd wayland xcb-util-errors xcb-util-wm xorg-xwayland \
	rustup clang nasm jq libarchive nodejs npm python sqlite libva x264 opus mesa ffmpeg"
in_box . "git config --global --add safe.directory '*'"

opts="--buildtype=release -Dforce_fallback_for=wlroots,libliftoff,vkroots,libdisplay-info,glm,stb -Dpipewire=enabled \
	-Dinput_emulation=enabled -Davif_screenshots=enabled -Dsdl2_backend=disabled -Ddrm_backend=enabled \
	-Denable_openvr_support=false -Denable_gamescope_wsi_layer=false -Denable_tests=false -Dbenchmark=disabled"
# Gaming Mode's own one may ask for realtime priority (it gets cap_sys_nice); the private one may not.
in_box gamescope-session "[ -d build ] || meson setup build $opts -Drt_cap=enabled; ninja -C build -j$jobs src/gamescope"
in_box gamescope-private "[ -d build ] || meson setup build $opts -Drt_cap=disabled; ninja -C build -j$jobs src/gamescope"

in_box rubylight "rustup toolchain install 1.98.1 --profile minimal -c rustfmt -c clippy
	[ -d /src/rl-codecs/lib ] || MAKEFLAGS=-j$jobs CMAKE_BUILD_PARALLEL_LEVEL=$jobs bash rust/tools/build_codecs_linux.sh /src/rl-codecs
	RUBYLIGHT_CODECS=/src/rl-codecs PKG_CONFIG_PATH=/src/rl-codecs/lib/pkgconfig CARGO_BUILD_JOBS=$jobs \
	CARGO_TARGET_DIR=/src/rl-target cargo build --release --locked -p butterpollo"
echo "built: $work/{gamescope-session,gamescope-private}/build/src/gamescope and $work/rl-target/release/butterpollo"
