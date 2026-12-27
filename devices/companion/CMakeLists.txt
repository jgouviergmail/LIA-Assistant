cmake_minimum_required(VERSION 3.16)

# The firmware has a version of its own: it does not follow LIA's releases.
set(PROJECT_VER "0.2.0")

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(lia_companion)
