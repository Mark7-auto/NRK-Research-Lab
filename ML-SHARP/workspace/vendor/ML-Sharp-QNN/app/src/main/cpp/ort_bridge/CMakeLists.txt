cmake_minimum_required(VERSION 3.22.1)
project(ort_bridge CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(ort_bridge SHARED ort_bridge.cpp)
target_include_directories(ort_bridge PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/include")
target_link_libraries(ort_bridge
    "${CMAKE_CURRENT_SOURCE_DIR}/../../jniLibs/arm64-v8a/libonnxruntime.so"
    log)
