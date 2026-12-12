# grw bench (experiment only): the GRW1 rewriter decoder on the S3. See README.md.
#   idf.py -B <dir> [-D GRW_BLOB_OFF=0x900000] -D SDKCONFIG=<dir>/sdkconfig build
cmake_minimum_required(VERSION 3.16)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(grw_bench)
