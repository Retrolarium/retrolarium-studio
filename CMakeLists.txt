cmake_minimum_required(VERSION 3.21)

project(
    RetrolariumStudio
    VERSION 0.3.0
    DESCRIPTION "Configurable resource studio for retro games"
    LANGUAGES CXX
)

# Release candidates keep the project version while identifying every binary.
set(RETROLARIUM_STUDIO_BUILD_VERSION "${PROJECT_VERSION}" CACHE STRING "Version shown by the built application")
if(NOT RETROLARIUM_STUDIO_BUILD_VERSION MATCHES "^[0-9]+\\.[0-9]+\\.[0-9]+(-[A-Za-z0-9.-]+)?$")
    message(FATAL_ERROR "Invalid application build version")
endif()
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)

# Every C++ target, including plugin tests, reads this UTF-8 checkout.
if(MSVC)
    add_compile_options("$<$<COMPILE_LANGUAGE:CXX>:/utf-8>")
endif()

# Keep the Windows SDK from replacing std::min/std::max with macros.
if(WIN32)
    add_compile_definitions(NOMINMAX)
endif()

# The LLVM GNU-ABI Qt SDK requires static runtime linkage. ClangCL uses the
# MSVC ABI and the SDK's own runtime selection instead.
if(WIN32 AND NOT MSVC)
    add_link_options(-static $<$<CONFIG:Release>:-s>)
endif()

find_package(Qt5 5.15 REQUIRED COMPONENTS Core Gui Widgets Svg Concurrent LinguistTools)

function(studio_enable_warnings target)
    if(MSVC)
        target_compile_options(${target} PRIVATE /W4 /permissive- /utf-8)
    else()
        target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic)
    endif()
endfunction()

# Module layering. Each library may only link the ones above it:
#
#   studio_ui       theme, widgets, window frame       (no studio knowledge)
#   studio_sdk      plugin contracts                   (no UI, no games)
#   studio_runtime  processes, tool lookup, emulator    sdk
#   studio_editors  universal editors                  ui + sdk + runtime
#   studio_gallery  theme test bench                   ui
#   studio_shell    main window                        ui + sdk + editors + gallery
#   plugins/*       platform and game code             sdk only
#   app             entry point, names the plugins     everything

add_library(studio_ui STATIC
    src/frame/dll_search.cpp
    src/frame/dll_search.hpp
    src/frame/native_frame.cpp
    src/frame/native_frame.hpp
    src/frame/studio_dialog.cpp
    src/frame/studio_dialog.hpp
    src/frame/studio_window.cpp
    src/frame/studio_window.hpp
    src/frame/title_bar.cpp
    src/frame/title_bar.hpp
    src/theme/brand.cpp
    src/theme/brand.hpp
    src/theme/icons.cpp
    src/theme/icons.hpp
    src/theme/industry_style.cpp
    src/theme/industry_style.hpp
    src/theme/interface_translations.hpp
    src/theme/paint.cpp
    src/theme/paint.hpp
    src/theme/stylesheet.cpp
    src/theme/stylesheet.hpp
    src/theme/theme.cpp
    src/theme/theme.hpp
    src/theme/tokens.cpp
    src/theme/tokens.hpp
    src/theme/typography.cpp
    src/theme/typography.hpp
    src/theme/window_frame.cpp
    src/theme/window_frame.hpp
    src/widgets/badge.cpp
    src/widgets/badge.hpp
    src/widgets/brand_mark.cpp
    src/widgets/brand_mark.hpp
    src/widgets/budget_bar.cpp
    src/widgets/budget_bar.hpp
    src/widgets/collapsible_section.cpp
    src/widgets/collapsible_section.hpp
    src/widgets/document_list.cpp
    src/widgets/document_list.hpp
    src/widgets/label.cpp
    src/widgets/label.hpp
    src/widgets/language_picker.cpp
    src/widgets/language_picker.hpp
    src/widgets/panel_tabs.cpp
    src/widgets/panel_tabs.hpp
    src/widgets/primary_button.cpp
    src/widgets/primary_button.hpp
    src/widgets/project_input.hpp
    src/widgets/property_grid.cpp
    src/widgets/property_grid.hpp
    src/widgets/pixel_icon.hpp
    src/widgets/toast.cpp
    src/widgets/toast.hpp
    src/widgets/rail_button.cpp
    src/widgets/rail_button.hpp
    src/widgets/segmented_control.cpp
    src/widgets/segmented_control.hpp
    src/widgets/view_chip.cpp
    src/widgets/view_chip.hpp
    resources/studio.qrc
)
target_include_directories(studio_ui PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(studio_ui PUBLIC Qt5::Core Qt5::Gui Qt5::Widgets Qt5::Svg)
studio_enable_warnings(studio_ui)

add_library(studio_sdk STATIC
    src/sdk/editor_model.cpp
    src/sdk/editor_model.hpp
    src/sdk/game_names.cpp
    src/sdk/game_names.hpp
    src/sdk/i18n.hpp
    src/sdk/kit_session.cpp
    src/sdk/kit_session.hpp
    src/sdk/plugin.cpp
    src/sdk/plugin.hpp
    src/sdk/project_file.cpp
    src/sdk/project_file.hpp
    src/sdk/native_handle_path.hpp
    src/sdk/project_writer.cpp
    src/sdk/project_writer.hpp
    src/sdk/session.cpp
    src/sdk/session.hpp
    src/sdk/snapshot_command.hpp
    src/sdk/types.hpp
)
# QUndoStack lives in QtWidgets in Qt 5; the SDK uses no widgets otherwise.
target_include_directories(studio_sdk PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(studio_sdk PUBLIC Qt5::Core Qt5::Gui Qt5::Widgets)
studio_enable_warnings(studio_sdk)

add_library(studio_runtime STATIC
    src/runtime/audio_player.cpp
    src/runtime/audio_player.hpp
    src/runtime/emulator_runner.cpp
    src/runtime/emulator_runner.hpp
    src/runtime/mame_config.cpp
    src/runtime/mame_config.hpp
    src/runtime/process_runner.cpp
    src/runtime/process_runner.hpp
    src/runtime/process_tree.cpp
    src/runtime/process_tree.hpp
    src/runtime/rom_hasher.cpp
    src/runtime/rom_hasher.hpp
    src/runtime/project_lock.cpp
    src/runtime/project_lock.hpp
    src/runtime/repository_consent.cpp
    src/runtime/repository_consent.hpp
    src/runtime/tool_locator.cpp
    src/runtime/tool_locator.hpp
)
target_link_libraries(studio_runtime PUBLIC studio_sdk Qt5::Core Qt5::Gui Qt5::Widgets Qt5::Concurrent)
if(WIN32)
    target_link_libraries(studio_runtime PRIVATE winmm)
endif()
if(APPLE)
    target_sources(studio_runtime PRIVATE src/runtime/macos_frame_bridge.cpp src/runtime/macos_frame_bridge.hpp)
    target_include_directories(studio_runtime PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/tools/mame/macos)
endif()
studio_enable_warnings(studio_runtime)

add_library(studio_editors STATIC
    src/editors/editor_retirement.cpp
    src/editors/editor_retirement.hpp
    src/editors/composition_editor.cpp
    src/editors/composition_editor.hpp
    src/editors/editor_view.cpp
    src/editors/editor_view.hpp
    src/editors/library_sheet.cpp
    src/editors/library_sheet.hpp
    src/editors/emulator_view.cpp
    src/editors/emulator_view.hpp
    src/editors/hex_editor.cpp
    src/editors/hex_editor.hpp
    src/editors/mime.hpp
    src/editors/palette_editor.cpp
    src/editors/palette_editor.hpp
    src/editors/sequencer_editor.cpp
    src/editors/sequencer_editor.hpp
    src/editors/table_editor.cpp
    src/editors/table_editor.hpp
    src/editors/tile_editor.cpp
    src/editors/tile_editor.hpp
    src/editors/tilemap_editor.cpp
    src/editors/tilemap_editor.hpp
)
target_link_libraries(studio_editors PUBLIC studio_ui studio_sdk studio_runtime)
studio_enable_warnings(studio_editors)

add_library(studio_gallery STATIC
    src/gallery/theme_gallery.cpp
    src/gallery/theme_gallery.hpp
)
target_link_libraries(studio_gallery PUBLIC studio_ui)
studio_enable_warnings(studio_gallery)

add_library(studio_shell STATIC
    src/shell/about_dialog.cpp
    src/shell/about_dialog.hpp
    src/shell/autotest.cpp
    src/shell/autotest.hpp
    src/shell/bottom_panel.cpp
    src/shell/bottom_panel.hpp
    src/shell/inspector_panel.cpp
    src/shell/inspector_panel.hpp
    src/shell/main_window.cpp
    src/shell/main_window.hpp
    src/shell/movie_dialogs.cpp
    src/shell/movie_dialogs.hpp
    src/shell/tas_editor.cpp
    src/shell/tas_editor.hpp
    src/shell/revision_dialog.cpp
    src/shell/revision_dialog.hpp
    src/shell/settings_dialog.cpp
    src/shell/settings_dialog.hpp
    src/shell/side_panels.cpp
    src/shell/side_panels.hpp
    src/shell/value_names.cpp
)
target_link_libraries(studio_shell PUBLIC studio_editors studio_gallery studio_runtime studio_sdk studio_ui)
studio_enable_warnings(studio_shell)
# Run > Movie shows a console NES in the studio's colours (header only).
target_include_directories(studio_shell PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/plugins/platforms/nes/src)

# The shared, Qt-free core (codecs with golden tests). Platform plugins wrap
# what they need from it; rlcore, its command line, goes into tools/ for the
# kit, which runs the core's Nemesis and Enigma through it.
set(RETROLARIUM_CORE_BUILD_CLI ON CACHE BOOL "" FORCE)
set(RETROLARIUM_CORE_BUILD_TESTS OFF CACHE BOOL "" FORCE)
add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../retrolarium-core retrolarium_core)
install(TARGETS rlcore RUNTIME DESTINATION tools)

# Test programs register here with the fixtures they read, as paths
# relative to this directory. CTest runs them on a native build; the install
# step writes tests.json, which tools/test.py runs on every host.
enable_testing()
set_property(GLOBAL PROPERTY STUDIO_TESTS "")
option(RETROLARIUM_GAME_TESTS "Register integrations requiring prepared game projects" OFF)
set(RETROLARIUM_GAME_SOURCES "" CACHE PATH "Explicit root for prepared game projects")
if(RETROLARIUM_GAME_TESTS AND NOT RETROLARIUM_GAME_SOURCES)
    message(FATAL_ERROR "Game integrations require RETROLARIUM_GAME_SOURCES")
endif()
function(studio_add_test target)
    set(fixtures "")
    set(arguments "")
    set(game_test OFF)
    foreach(fixture IN LISTS ARGN)
        # games:<path> is a project in a game repository; tools/test.py
        # finds the repositories (--game-sources). tool:<target> names an
        # executable installed in tools/: CTest gets its build-tree path, while
        # the installed manifest gets the equivalent bin: path.
        if(fixture MATCHES "^tool:(.+)$")
            set(tool "${CMAKE_MATCH_1}")
            if(NOT TARGET ${tool})
                message(FATAL_ERROR "Unknown test tool target: ${tool}")
            endif()
            list(APPEND fixtures "$<TARGET_FILE:${tool}>")
            set(fixture "bin:tools/$<TARGET_FILE_NAME:${tool}>")
        elseif(fixture MATCHES "^games:(.*)$")
            set(game_test ON)
            list(APPEND fixtures "${RETROLARIUM_GAME_SOURCES}/${CMAKE_MATCH_1}")
        else()
            list(APPEND fixtures "${PROJECT_SOURCE_DIR}/${fixture}")
        endif()
        if(NOT fixture MATCHES "^(games|bin):")
            set(fixture "repo:${fixture}")
        endif()
        string(APPEND arguments ", \"${fixture}\"")
    endforeach()
    # A target may also supply a synthetic case registered separately.
    install(TARGETS ${target} RUNTIME DESTINATION .)
    if(game_test AND NOT RETROLARIUM_GAME_TESTS)
        return()
    endif()
    add_test(NAME ${target} COMMAND ${target} ${fixtures})
    if(NOT game_test)
        set_tests_properties(${target} PROPERTIES SKIP_RETURN_CODE 77)
    endif()
    if(arguments)
        string(SUBSTRING "${arguments}" 2 -1 arguments)
    endif()
    set_property(GLOBAL APPEND_STRING PROPERTY STUDIO_TESTS
        "  {\"name\": \"${target}\", \"program\": \"$<TARGET_FILE_NAME:${target}>\", \"arguments\": [${arguments}]},\n")
endfunction()

add_subdirectory(plugins)

add_executable(editor_navigation_test tests/editor_navigation_test.cpp)
target_link_libraries(editor_navigation_test PRIVATE studio_editors)
studio_enable_warnings(editor_navigation_test)
studio_add_test(editor_navigation_test)

add_executable(nuts_milk_metatile_test tests/nuts_milk_metatile_test.cpp)
target_link_libraries(nuts_milk_metatile_test PRIVATE nuts_milk_plugin)
studio_enable_warnings(nuts_milk_metatile_test)
studio_add_test(nuts_milk_metatile_test)

# The TAS editor's movie file and table edits.
add_executable(tas_editor_test tests/tas_editor_test.cpp)
target_link_libraries(tas_editor_test PRIVATE studio_shell)
target_include_directories(tas_editor_test PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
studio_add_test(tas_editor_test)

# Private input values and public synthetic edit instructions (QtCore only).
add_executable(windows_command_line_test tests/windows_command_line_test.cpp)
target_link_libraries(windows_command_line_test PRIVATE Qt5::Core)
studio_enable_warnings(windows_command_line_test)
studio_add_test(windows_command_line_test)

add_executable(gui_recipe_test tests/gui_recipe_test.cpp)
target_link_libraries(gui_recipe_test PRIVATE Qt5::Core)
studio_enable_warnings(gui_recipe_test)
studio_add_test(gui_recipe_test)

# Inspector library geometry, including the first frame after rebuilding.
add_executable(inspector_layout_test tests/inspector_layout_test.cpp)
target_link_libraries(inspector_layout_test PRIVATE studio_shell)
studio_enable_warnings(inspector_layout_test)
studio_add_test(inspector_layout_test)

# Opening a ROM when Kit is unavailable: explicit choice, failures and cancel.
add_executable(rom_opening_test tests/rom_opening_test.cpp)
target_link_libraries(rom_opening_test PRIVATE studio_shell rom_plugin)
studio_enable_warnings(rom_opening_test)
studio_add_test(rom_opening_test)

# The kit's process runner: one run at a time, done called once, cancel,
# abandon, the timeout, and (Windows) the children ended with the program.
add_executable(process_runner_test tests/process_runner_test.cpp)
target_link_libraries(process_runner_test PRIVATE studio_runtime)
studio_add_test(process_runner_test tests/data/process_child.py)

# The kit's consent requests for a downloaded repository's scripts, and the
# consents kept in the settings and passed to the kit.
add_executable(repository_consent_test tests/repository_consent_test.cpp)
target_link_libraries(repository_consent_test PRIVATE studio_runtime)
studio_add_test(repository_consent_test)

# The setup program's payload: reading, checking and unpacking it, and the
# damaged or hostile packages it refuses (QtCore only, so on every system).
add_executable(installer_package_test tests/installer_package_test.cpp installer/src/installer_package.cpp)
target_include_directories(installer_package_test PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/installer/src)
target_link_libraries(installer_package_test PRIVATE Qt5::Core)
studio_enable_warnings(installer_package_test)
studio_add_test(installer_package_test)

# Game descriptor metadata is read separately from editable project paths.
add_executable(project_descriptor_test tests/project_descriptor_test.cpp)
target_link_libraries(project_descriptor_test PRIVATE studio_sdk)
studio_enable_warnings(project_descriptor_test)
studio_add_test(project_descriptor_test)

add_executable(project_unicode_test tests/project_unicode_test.cpp)
target_link_libraries(project_unicode_test PRIVATE studio_sdk)
studio_enable_warnings(project_unicode_test)
studio_add_test(project_unicode_test)

# The project file reader against 100 deterministic mutations of a project.
add_executable(project_file_fuzz_test tests/project_file_fuzz_test.cpp)
target_link_libraries(project_file_fuzz_test PRIVATE studio_sdk)
studio_add_test(project_file_fuzz_test)

# Failure injection is private to this separately compiled writer test.
add_executable(project_writer_test tests/project_writer_test.cpp src/sdk/project_writer.cpp)
target_compile_definitions(project_writer_test PRIVATE RETROLARIUM_PROJECT_WRITER_TEST)
target_include_directories(project_writer_test PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(project_writer_test PRIVATE Qt5::Core)
studio_enable_warnings(project_writer_test)
studio_add_test(project_writer_test)

# One studio per project: the project lock.
add_executable(project_lock_test tests/project_lock_test.cpp)
target_link_libraries(project_lock_test PRIVATE studio_runtime)
studio_add_test(project_lock_test)

# Asynchronous stop, movie flush and replacement launches.
add_executable(emulator_runner_test tests/emulator_runner_test.cpp)
target_link_libraries(emulator_runner_test PRIVATE studio_runtime)
studio_add_test(emulator_runner_test tests/data/emulator_child.py)

add_executable(editor_retirement_test tests/editor_retirement_test.cpp)
target_link_libraries(editor_retirement_test PRIVATE studio_editors)
studio_add_test(editor_retirement_test tests/data/emulator_child.py)

add_executable(rom_hasher_test tests/rom_hasher_test.cpp)
target_link_libraries(rom_hasher_test PRIVATE studio_runtime)
studio_add_test(rom_hasher_test)

# Where the studio finds the kit, and the launchers it refuses.
add_executable(tool_locator_test tests/tool_locator_test.cpp)
target_link_libraries(tool_locator_test PRIVATE studio_runtime)
studio_add_test(tool_locator_test)

add_executable(retrolarium-studio WIN32
    src/app/main.cpp
)
# The build version defaults to project(VERSION); RC builds can override it.
target_compile_definitions(retrolarium-studio PRIVATE RETROLARIUM_STUDIO_VERSION="${RETROLARIUM_STUDIO_BUILD_VERSION}")
if(APPLE)
    set_target_properties(retrolarium-studio PROPERTIES
        MACOSX_BUNDLE TRUE
        MACOSX_BUNDLE_BUNDLE_NAME "Retrolarium Studio"
        MACOSX_BUNDLE_GUI_IDENTIFIER "org.retrolarium.studio"
        MACOSX_BUNDLE_BUNDLE_VERSION "${PROJECT_VERSION}"
        MACOSX_BUNDLE_SHORT_VERSION_STRING "${PROJECT_VERSION}"
        MACOSX_BUNDLE_INFO_PLIST "${CMAKE_CURRENT_SOURCE_DIR}/resources/macos/Info.plist.in"
        MACOSX_BUNDLE_ICON_FILE "retrolarium.icns"
    )
    set_source_files_properties(resources/brand/macos/retrolarium.icns PROPERTIES MACOSX_PACKAGE_LOCATION Resources)
    target_sources(retrolarium-studio PRIVATE resources/brand/macos/retrolarium.icns)
endif()
if(WIN32)
    enable_language(RC)
    # The executable icon Explorer shows: the accent tile.
    set(BRAND_ICO "${CMAKE_CURRENT_SOURCE_DIR}/resources/brand/windows/retrolarium.ico")
    configure_file(resources/version.rc.in ${CMAKE_CURRENT_BINARY_DIR}/version.rc @ONLY)
    target_sources(retrolarium-studio PRIVATE ${CMAKE_CURRENT_BINARY_DIR}/version.rc)
endif()
# Interface translations: resources/i18n holds the .ts files (refreshed with
# tools/update_translations.py); the build compiles them and embeds them
# with Qt's own translation of its dialogs.
# English holds only the plural forms of counted text (lupdate -pluralonly).
set(studio_languages en pt_BR es zh_CN ja fr de it pl ru uk es_419 zh_TW ko tr cs vi id th ar)
set(studio_ts)
foreach(language IN LISTS studio_languages)
    list(APPEND studio_ts ${CMAKE_CURRENT_SOURCE_DIR}/resources/i18n/retrolarium_studio_${language}.ts)
endforeach()
qt5_add_translation(studio_qm ${studio_ts} OPTIONS -nounfinished)
get_target_property(qt_qmake Qt5::qmake IMPORTED_LOCATION)
get_filename_component(qt_translations "${qt_qmake}/../../translations" ABSOLUTE)
set(i18n_qrc ${CMAKE_CURRENT_BINARY_DIR}/i18n.qrc)
set(i18n_files "")
foreach(language IN LISTS studio_languages)
    string(APPEND i18n_files
           "        <file alias=\"retrolarium_studio_${language}.qm\">${CMAKE_CURRENT_BINARY_DIR}/retrolarium_studio_${language}.qm</file>\n")
    if(EXISTS ${qt_translations}/qtbase_${language}.qm)
        string(APPEND i18n_files
               "        <file alias=\"qtbase_${language}.qm\">${qt_translations}/qtbase_${language}.qm</file>\n")
    endif()
endforeach()
file(WRITE ${i18n_qrc} "<!DOCTYPE RCC>\n<RCC version=\"1.0\">\n    <qresource prefix=\"/i18n\">\n${i18n_files}    </qresource>\n</RCC>\n")
set_source_files_properties(${i18n_qrc} PROPERTIES SKIP_AUTORCC ON)
qt5_add_resources(i18n_sources ${i18n_qrc})
target_sources(retrolarium-studio PRIVATE ${studio_qm} ${i18n_sources})
target_link_libraries(retrolarium-studio PRIVATE studio_shell studio_builtin_plugins)
studio_enable_warnings(retrolarium-studio)

add_executable(interface_language_test tests/interface_language_test.cpp ${studio_qm} ${i18n_sources})
target_link_libraries(interface_language_test PRIVATE studio_ui)
studio_enable_warnings(interface_language_test)
studio_add_test(interface_language_test)

install(TARGETS retrolarium-studio RUNTIME DESTINATION . BUNDLE DESTINATION .)

option(RETROLARIUM_PACKAGE_LINK_MAPS "Keep private link maps for LLVM package review" OFF)
function(studio_package_link_map target)
    if(RETROLARIUM_PACKAGE_LINK_MAPS)
        if(APPLE)
            target_link_options(${target} PRIVATE "LINKER:-map,${CMAKE_BINARY_DIR}/${target}.map")
        else()
            target_link_options(${target} PRIVATE "LINKER:-Map,${CMAKE_BINARY_DIR}/${target}.map")
        endif()
    endif()
endfunction()
studio_package_link_map(retrolarium-studio)

# A private, opt-in GUI regression. It is neither installed nor registered
# with CTest: the scenario needs a local ROM and shows real widget windows.
option(RETROLARIUM_BUILD_GUI_REGRESSION "Build the private real-widget GUI regression" OFF)
if(RETROLARIUM_BUILD_GUI_REGRESSION)
    find_package(Qt5 5.15 REQUIRED COMPONENTS Test)
    add_executable(retrolarium-gui-regression
        tests/gui_regression.cpp
        ${studio_qm}
        ${i18n_sources}
    )
    target_compile_definitions(retrolarium-gui-regression PRIVATE RETROLARIUM_STUDIO_VERSION="${RETROLARIUM_STUDIO_BUILD_VERSION}")
    if(APPLE)
        set_target_properties(retrolarium-gui-regression PROPERTIES
            MACOSX_BUNDLE TRUE
            MACOSX_BUNDLE_BUNDLE_NAME "Retrolarium GUI Regression"
            MACOSX_BUNDLE_GUI_IDENTIFIER "org.retrolarium.gui-regression"
            MACOSX_BUNDLE_BUNDLE_VERSION "${PROJECT_VERSION}"
            MACOSX_BUNDLE_SHORT_VERSION_STRING "${PROJECT_VERSION}"
            MACOSX_BUNDLE_INFO_PLIST "${CMAKE_CURRENT_SOURCE_DIR}/resources/macos/Info.plist.in"
            MACOSX_BUNDLE_ICON_FILE "retrolarium.icns"
        )
        if(NOT CMAKE_OBJCXX_COMPILER)
            set(CMAKE_OBJCXX_COMPILER "${CMAKE_CXX_COMPILER}")
        endif()
        enable_language(OBJCXX)
        set_target_properties(retrolarium-gui-regression PROPERTIES OBJCXX_STANDARD 17 OBJCXX_STANDARD_REQUIRED ON)
        target_sources(retrolarium-gui-regression PRIVATE
            resources/brand/macos/retrolarium.icns
            tests/gui_clipboard_macos.mm
        )
        find_library(studio_gui_appkit AppKit REQUIRED)
        target_link_libraries(retrolarium-gui-regression PRIVATE "${studio_gui_appkit}")
    endif()
    target_include_directories(retrolarium-gui-regression PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/src
        ${CMAKE_CURRENT_SOURCE_DIR}/plugins
    )
    add_dependencies(retrolarium-gui-regression rlcore retrolarium-flicky-level-writer)
    # Source GUI runs use the same tool locator as the installed application.
    add_custom_command(TARGET retrolarium-gui-regression POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E make_directory "$<TARGET_FILE_DIR:retrolarium-gui-regression>/tools"
        COMMAND ${CMAKE_COMMAND} -E copy_if_different
            "$<TARGET_FILE:rlcore>"
            "$<TARGET_FILE_DIR:retrolarium-gui-regression>/tools/$<TARGET_FILE_NAME:rlcore>"
        COMMAND ${CMAKE_COMMAND} -E copy_if_different
            "$<TARGET_FILE:retrolarium-flicky-level-writer>"
            "$<TARGET_FILE_DIR:retrolarium-gui-regression>/tools/$<TARGET_FILE_NAME:retrolarium-flicky-level-writer>"
        VERBATIM
    )
    target_link_libraries(retrolarium-gui-regression PRIVATE studio_shell studio_builtin_plugins Qt5::Test)
    studio_enable_warnings(retrolarium-gui-regression)
endif()

# The setup program (installer/): an installer in the studio's frame and
# widgets that carries the package folder after itself and, copied into the
# installation, uninstalls it. tools/windows/styled_installer.py attaches the payload.
option(RETROLARIUM_BUILD_SETUP "Build the standalone Windows installer" ON)
if(WIN32 AND RETROLARIUM_BUILD_SETUP)
    option(RETROLARIUM_SETUP_PRIVATE_CRT "Bind the LLVM setup worker to its packaged private CRT assembly" OFF)
    set(SETUP_PRIVATE_CRT_DEPENDENCY "")
    if(RETROLARIUM_SETUP_PRIVATE_CRT)
        if(CMAKE_SIZEOF_VOID_P EQUAL 8)
            set(studio_setup_arch amd64)
        else()
            set(studio_setup_arch x86)
        endif()
        set(SETUP_PRIVATE_CRT_DEPENDENCY
            "<dependency><dependentAssembly><assemblyIdentity type=\"win32\" name=\"Retrolarium.Setup.CRT\" version=\"1.0.0.0\" processorArchitecture=\"${studio_setup_arch}\"/></dependentAssembly></dependency>")
    endif()
    configure_file(installer/win32/retrolarium-setup.manifest.in ${CMAKE_CURRENT_BINARY_DIR}/retrolarium-setup.manifest @ONLY)
    set(SETUP_MANIFEST "${CMAKE_CURRENT_BINARY_DIR}/retrolarium-setup.manifest")
    if(MSVC)
        # MSVC merges this additional manifest into its generated one. MinGW
        # embeds it through the .rc file; doing both duplicates resource 1.
        set(SETUP_MANIFEST_RESOURCE "")
    else()
        set(SETUP_MANIFEST_RESOURCE "1 24 \"${SETUP_MANIFEST}\"")
    endif()
    configure_file(installer/win32/retrolarium-setup.rc.in ${CMAKE_CURRENT_BINARY_DIR}/retrolarium-setup.rc @ONLY)
    add_executable(retrolarium-setup WIN32
        installer/src/installer_package.cpp
        installer/src/installer_package.hpp
        installer/src/main.cpp
        installer/src/setup_operations.cpp
        installer/src/setup_operations.hpp
        installer/src/setup_window.cpp
        installer/src/setup_window.hpp
        ${CMAKE_CURRENT_BINARY_DIR}/retrolarium-setup.rc
        # Setup speaks the studio's languages: its text is in the same files.
        ${studio_qm}
        ${i18n_sources}
    )
    if(MSVC)
        target_sources(retrolarium-setup PRIVATE ${SETUP_MANIFEST})
    endif()
    if(RETROLARIUM_SETUP_PRIVATE_CRT)
        target_compile_definitions(retrolarium-setup PRIVATE RETROLARIUM_SETUP_PRIVATE_CRT)
    endif()
    target_include_directories(retrolarium-setup PRIVATE installer/src)
    target_compile_definitions(retrolarium-setup PRIVATE UNICODE _UNICODE _WIN32_WINNT=0x0601)
    target_link_libraries(retrolarium-setup PRIVATE studio_ui advapi32 ole32 shell32 uuid psapi)
    if(NOT MSVC)
        # LLVM's GNU-ABI Windows profile also needs the explicit load config.
        if(CMAKE_SIZEOF_VOID_P EQUAL 8)
            set(studio_load_config_symbol _load_config_used)
        else()
            set(studio_load_config_symbol __load_config_used)
        endif()
        target_sources(retrolarium-setup PRIVATE installer/src/load_config.cpp)
        target_link_options(retrolarium-setup PRIVATE "-Wl,--undefined,${studio_load_config_symbol}")
    endif()
    studio_package_link_map(retrolarium-setup)
    studio_enable_warnings(retrolarium-setup)
    install(TARGETS retrolarium-setup RUNTIME DESTINATION .)

    # Keep the canary DLL in a nested fixture directory, never beside Studio
    # or other test programs. The harness copies it into its own temporary lab.
    add_library(setup_version_canary SHARED tests/dll_policy/canary.cpp tests/dll_policy/version.def)
    set_target_properties(setup_version_canary PROPERTIES OUTPUT_NAME version PREFIX ""
        ARCHIVE_OUTPUT_NAME setup_canary_import)
    add_executable(setup_dll_control tests/dll_policy/control.cpp)
    add_executable(setup_dll_guarded tests/dll_policy/control.cpp)
    set_target_properties(setup_version_canary setup_dll_control setup_dll_guarded PROPERTIES
        RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/$<CONFIG>/test-fixtures/dll-policy")
    foreach(probe IN ITEMS setup_dll_control setup_dll_guarded)
        target_link_libraries(${probe} PRIVATE version)
        if(MSVC)
            set_property(TARGET ${probe} PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
        endif()
    endforeach()
    if(MSVC)
        set_property(TARGET setup_version_canary PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
        target_link_options(setup_dll_guarded PRIVATE /DEPENDENTLOADFLAG:0x800)
    else()
        target_sources(setup_dll_guarded PRIVATE installer/src/load_config.cpp)
        target_link_options(setup_dll_guarded PRIVATE "-Wl,--undefined,${studio_load_config_symbol}")
        target_link_options(setup_version_canary PRIVATE -static)
    endif()
    install(TARGETS setup_version_canary setup_dll_control setup_dll_guarded
        RUNTIME DESTINATION test-fixtures/dll-policy)
    add_executable(setup_dll_policy_test tests/setup_dll_policy_test.cpp)
    set_target_properties(setup_dll_policy_test PROPERTIES
        RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/$<CONFIG>")
    target_link_libraries(setup_dll_policy_test PRIVATE Qt5::Core)
    add_dependencies(setup_dll_policy_test setup_version_canary setup_dll_control setup_dll_guarded)
    studio_add_test(setup_dll_policy_test)
endif()

get_property(studio_tests GLOBAL PROPERTY STUDIO_TESTS)
string(REGEX REPLACE ",\n$" "\n" studio_tests "${studio_tests}")
file(GENERATE OUTPUT ${CMAKE_BINARY_DIR}/tests.json CONTENT "[\n${studio_tests}]\n")
install(FILES ${CMAKE_BINARY_DIR}/tests.json DESTINATION .)
