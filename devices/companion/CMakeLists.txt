cmake_minimum_required(VERSION 3.16)

# The device model this firmware is built for: the name of a directory under
# components/board/boards/. See docs/guides/GUIDE_COMPANION_DEVICE.md § 2 (repository root).
set(LIA_COMPANION_BOARD "waveshare_s3_amoled_1_8" CACHE STRING "Board the firmware targets")

# The firmware has a version of its own: it does not follow LIA's releases.
set(PROJECT_VER "0.1.0")

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(lia_companion)
