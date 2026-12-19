# Host toolchain of the companion firmware: the PC tests (gcc), the browser simulator (clang
# targeting WebAssembly) and the glyph baker (Python, Pillow, and the fonts it reads: Inter, the
# interface font of LIA, and Noto Sans CJK for Chinese). Nothing here is shipped to the device.
FROM alpine:3.22

RUN apk add --no-cache gcc musl-dev clang lld wasi-libc wasi-compiler-rt \
    python3 py3-pillow font-inter font-noto-cjk
