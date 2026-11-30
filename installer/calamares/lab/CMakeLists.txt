cmake_minimum_required(VERSION 3.25)
project(DebianMoveStorageLab LANGUAGES C CXX)

find_package(Qt6 6.8 REQUIRED COMPONENTS Core)
find_package(KPMcore 24.12.3 REQUIRED)
find_package(PkgConfig REQUIRED)
pkg_check_modules(NTFS REQUIRED IMPORTED_TARGET libntfs-3g)

add_executable(debian-move-storage-lab storage.cpp)
target_compile_features(debian-move-storage-lab PRIVATE cxx_std_20)
target_link_libraries(debian-move-storage-lab PRIVATE Qt6::Core kpmcore)

add_executable(debian-move-ntfs-check ntfs-check.c)
target_link_libraries(debian-move-ntfs-check PRIVATE PkgConfig::NTFS)
