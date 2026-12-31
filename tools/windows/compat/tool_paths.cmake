# Use as CMAKE_PROJECT_INCLUDE for the two pinned Windows builds. Leave the
# native message compiler, compression libraries and other executables alone.
if(NOT MINGW OR NOT CMAKE_CURRENT_SOURCE_DIR STREQUAL CMAKE_SOURCE_DIR)
    return()
endif()

function(rl_tool_paths target)
    set_source_files_properties(${ARGN} PROPERTIES
        COMPILE_OPTIONS "-include;${CMAKE_CURRENT_FUNCTION_LIST_DIR}/tool_paths.h")
    target_sources(${target} PRIVATE "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/tool_paths.c")
    if(RL_TOOL_WIN32_ARGV)
        target_compile_definitions(${target} PRIVATE RL_TOOL_WIN32_ARGV)
    else()
        target_link_options(${target} PRIVATE -municode)
    endif()
endfunction()

if(PROJECT_NAME STREQUAL "p2bin")
    cmake_language(DEFER CALL rl_tool_paths p2bin main.c)
elseif(PROJECT_NAME STREQUAL "asl-flamewing")
    cmake_language(DEFER CALL rl_tool_paths asl as.c asmallg.c asmcode.c asmdebug.c
        asmerr.c bpemu.c cmdarg.c nlmessages.c stdhandl.c)
endif()
