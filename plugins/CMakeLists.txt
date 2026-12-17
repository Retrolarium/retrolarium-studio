# Platform and game plugins. They link studio_sdk and their own code only;
# nothing here may include shell, editor, widget or theme headers.

# Mega Drive platform: VDP pattern formats and CRAM colors. Qt-free.
add_library(platform_megadrive STATIC
    platforms/megadrive/src/megadrive/compression.cpp
    platforms/megadrive/src/megadrive/compression.hpp
    platforms/megadrive/src/megadrive/tiles.cpp
    platforms/megadrive/src/megadrive/tiles.hpp
    platforms/megadrive/src/megadrive/vdp.hpp
)
target_include_directories(platform_megadrive PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/platforms/megadrive/src)
target_link_libraries(platform_megadrive PRIVATE retrolarium::core)
studio_enable_warnings(platform_megadrive)

# Alien Soldier data: the source snapshot's documents and the scenes (VRAM,
# CRAM and planes) drawn from them. QtCore, plus QtGui for QImage.
add_library(alien_soldier_data STATIC
    games/alien_soldier/src/alien_soldier/data/bosses.cpp
    games/alien_soldier/src/alien_soldier/data/bosses.hpp
    games/alien_soldier/src/alien_soldier/data/documents.cpp
    games/alien_soldier/src/alien_soldier/data/documents.hpp
    games/alien_soldier/src/alien_soldier/data/lzss.cpp
    games/alien_soldier/src/alien_soldier/data/lzss.hpp
    games/alien_soldier/src/alien_soldier/data/pose_code.cpp
    games/alien_soldier/src/alien_soldier/data/pose_code.hpp
    games/alien_soldier/src/alien_soldier/data/scene.cpp
    games/alien_soldier/src/alien_soldier/data/scene.hpp
    games/alien_soldier/src/alien_soldier/data/sprites.cpp
    games/alien_soldier/src/alien_soldier/data/sprites.hpp
)
target_include_directories(alien_soldier_data PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/games/alien_soldier/src)
target_link_libraries(alien_soldier_data PUBLIC platform_megadrive studio_sdk Qt5::Core Qt5::Gui)
studio_enable_warnings(alien_soldier_data)

# Alien Soldier plugin: the session and the editor models over alien_soldier_data.
add_library(alien_soldier_plugin STATIC
    games/alien_soldier/src/alien_soldier/plugin/alien_soldier_plugin.cpp
    games/alien_soldier/src/alien_soldier/plugin/alien_soldier_plugin.hpp
    games/alien_soldier/src/alien_soldier/plugin/animations_model.cpp
    games/alien_soldier/src/alien_soldier/plugin/animations_model.hpp
    games/alien_soldier/src/alien_soldier/plugin/bosses_model.cpp
    games/alien_soldier/src/alien_soldier/plugin/bosses_model.hpp
    games/alien_soldier/src/alien_soldier/plugin/demo_model.cpp
    games/alien_soldier/src/alien_soldier/plugin/demo_model.hpp
    games/alien_soldier/src/alien_soldier/plugin/levels_model.cpp
    games/alien_soldier/src/alien_soldier/plugin/levels_model.hpp
    games/alien_soldier/src/alien_soldier/plugin/map_edits.cpp
    games/alien_soldier/src/alien_soldier/plugin/map_edits.hpp
    games/alien_soldier/src/alien_soldier/plugin/mapping_canvas.cpp
    games/alien_soldier/src/alien_soldier/plugin/mapping_canvas.hpp
    games/alien_soldier/src/alien_soldier/plugin/metatiles_model.cpp
    games/alien_soldier/src/alien_soldier/plugin/metatiles_model.hpp
    games/alien_soldier/src/alien_soldier/plugin/object_metatiles_model.cpp
    games/alien_soldier/src/alien_soldier/plugin/object_metatiles_model.hpp
    games/alien_soldier/src/alien_soldier/plugin/objects_model.cpp
    games/alien_soldier/src/alien_soldier/plugin/objects_model.hpp
    games/alien_soldier/src/alien_soldier/plugin/palettes_model.cpp
    games/alien_soldier/src/alien_soldier/plugin/palettes_model.hpp
    games/alien_soldier/src/alien_soldier/plugin/playtest_model.cpp
    games/alien_soldier/src/alien_soldier/plugin/playtest_model.hpp
    games/alien_soldier/src/alien_soldier/plugin/screens_model.cpp
    games/alien_soldier/src/alien_soldier/plugin/screens_model.hpp
    games/alien_soldier/src/alien_soldier/plugin/session.cpp
    games/alien_soldier/src/alien_soldier/plugin/session.hpp
    games/alien_soldier/src/alien_soldier/plugin/sound_model.cpp
    games/alien_soldier/src/alien_soldier/plugin/sound_model.hpp
    games/alien_soldier/src/alien_soldier/plugin/text_model.cpp
    games/alien_soldier/src/alien_soldier/plugin/text_model.hpp
    games/alien_soldier/src/alien_soldier/plugin/tiles_model.cpp
    games/alien_soldier/src/alien_soldier/plugin/tiles_model.hpp
)
target_link_libraries(alien_soldier_plugin PUBLIC alien_soldier_data studio_sdk)
studio_enable_warnings(alien_soldier_plugin)

# Flicky data: documents, codecs, the source writer and the scene renderer.
# QtCore, plus QtGui for the renderer's QImage.
add_library(flicky_data STATIC
    games/flicky/src/flicky/data/collision.cpp
    games/flicky/src/flicky/data/collision.hpp
    games/flicky/src/flicky/data/graphics_document.cpp
    games/flicky/src/flicky/data/graphics_document.hpp
    games/flicky/src/flicky/data/level_document.cpp
    games/flicky/src/flicky/data/level_document.hpp
    games/flicky/src/flicky/data/level_source_writer.cpp
    games/flicky/src/flicky/data/level_source_writer.hpp
    games/flicky/src/flicky/data/semantics_document.cpp
    games/flicky/src/flicky/data/semantics_document.hpp
    games/flicky/src/flicky/data/sequences_document.cpp
    games/flicky/src/flicky/data/sequences_document.hpp
    games/flicky/src/flicky/data/sound_document.cpp
    games/flicky/src/flicky/data/sound_document.hpp
    games/flicky/src/flicky/render/scene_renderer.cpp
    games/flicky/src/flicky/render/scene_renderer.hpp
)
target_include_directories(flicky_data PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/games/flicky/src)
target_link_libraries(flicky_data PUBLIC platform_megadrive studio_sdk Qt5::Core Qt5::Gui)
studio_enable_warnings(flicky_data)

# Flicky plugin: profile, document lists and editor models over flicky_data.
add_library(flicky_plugin STATIC
    games/flicky/src/flicky/plugin/bonus_model.cpp
    games/flicky/src/flicky/plugin/bonus_model.hpp
    games/flicky/src/flicky/plugin/demo_model.cpp
    games/flicky/src/flicky/plugin/demo_model.hpp
    games/flicky/src/flicky/plugin/flicky_plugin.cpp
    games/flicky/src/flicky/plugin/flicky_plugin.hpp
    games/flicky/src/flicky/plugin/flicky_session.cpp
    games/flicky/src/flicky/plugin/flicky_session.hpp
    games/flicky/src/flicky/plugin/graphics_models.cpp
    games/flicky/src/flicky/plugin/graphics_models.hpp
    games/flicky/src/flicky/plugin/levels_model.cpp
    games/flicky/src/flicky/plugin/levels_model.hpp
    games/flicky/src/flicky/plugin/objects.cpp
    games/flicky/src/flicky/plugin/objects.hpp
    games/flicky/src/flicky/plugin/playtest_model.cpp
    games/flicky/src/flicky/plugin/playtest_model.hpp
    games/flicky/src/flicky/plugin/screen_model.cpp
    games/flicky/src/flicky/plugin/screen_model.hpp
    games/flicky/src/flicky/plugin/semantics_models.cpp
    games/flicky/src/flicky/plugin/semantics_models.hpp
    games/flicky/src/flicky/plugin/sound_models.cpp
    games/flicky/src/flicky/plugin/sound_models.hpp
    games/flicky/src/flicky/plugin/sprite_models.cpp
    games/flicky/src/flicky/plugin/sprite_models.hpp
)
target_link_libraries(flicky_plugin PUBLIC flicky_data studio_sdk)
studio_enable_warnings(flicky_plugin)

# The build step of a Flicky project runs this writer through the kit
# (RETROLARIUM_FLICKY_LEVEL_WRITER); the studio finds it in its tools folder.
add_executable(retrolarium-flicky-level-writer
    games/flicky/tools/level_writer_main.cpp
)
target_link_libraries(retrolarium-flicky-level-writer PRIVATE flicky_data)
install(TARGETS retrolarium-flicky-level-writer RUNTIME DESTINATION tools)

# Ordinary CLI coverage, independent of the project-writer security tests.
add_executable(flicky_level_writer_cli_test games/flicky/tests/level_writer_cli_test.cpp)
target_link_libraries(flicky_level_writer_cli_test PRIVATE Qt5::Core)
studio_enable_warnings(flicky_level_writer_cli_test)
add_dependencies(flicky_level_writer_cli_test retrolarium-flicky-level-writer)
studio_add_test(flicky_level_writer_cli_test tool:retrolarium-flicky-level-writer)

add_executable(nes_record_table_test
    platforms/nes/tests/record_table_test.cpp
)
target_link_libraries(nes_record_table_test PRIVATE nes_editors)
studio_add_test(nes_record_table_test)

# Mega Drive sound previews: the kit writes a VGM and runs this renderer
# (RETROLARIUM_YMFM_RENDERER) for the WAV; the studio finds it in its tools
# folder. ymfm (BSD-3-Clause) is vendored unchanged.
add_executable(retrolarium-ymfm-renderer
    platforms/megadrive/tools/ymfm_renderer_main.cpp
    platforms/megadrive/third_party/ymfm/src/ymfm_adpcm.cpp
    platforms/megadrive/third_party/ymfm/src/ymfm_opn.cpp
    platforms/megadrive/third_party/ymfm/src/ymfm_ssg.cpp
)
target_include_directories(retrolarium-ymfm-renderer PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/platforms/megadrive/third_party/ymfm/src)
install(TARGETS retrolarium-ymfm-renderer RUNTIME DESTINATION tools)

# NES platform: the PPU master palette and palette packet layout. Header-only, Qt-free.
add_library(platform_nes INTERFACE)
target_include_directories(platform_nes INTERFACE ${CMAKE_CURRENT_SOURCE_DIR}/platforms/nes/src)

# NES editors shared by NES games: the resource bundle (CHR banks, palette
# tables) and the pattern and palette-table models over it.
add_library(nes_editors STATIC
    platforms/nes/src/nes/bundle.cpp
    platforms/nes/src/nes/bundle.hpp
    platforms/nes/src/nes/editors.cpp
    platforms/nes/src/nes/editors.hpp
    platforms/nes/src/nes/record_table_model.cpp
    platforms/nes/src/nes/record_table_model.hpp
    platforms/nes/src/nes/sound_effect_model.cpp
    platforms/nes/src/nes/sound_effect_model.hpp
)
target_link_libraries(nes_editors PUBLIC platform_nes studio_sdk Qt5::Core Qt5::Gui)
studio_enable_warnings(nes_editors)

# Super Mario Bros. data: the NES resource bundle, the area catalog and the
# level renderer (ported from the original app, pinned by the golden test).
add_library(smb_data STATIC
    games/smb/src/smb/data/area_streams.cpp
    games/smb/src/smb/data/area_streams.hpp
    games/smb/src/smb/data/catalog.cpp
    games/smb/src/smb/data/catalog.hpp
    games/smb/src/smb/data/level_records.hpp
    games/smb/src/smb/data/music.cpp
    games/smb/src/smb/data/music.hpp
    games/smb/src/smb/data/resource_document.cpp
    games/smb/src/smb/data/resource_document.hpp
    games/smb/src/smb/data/screens.cpp
    games/smb/src/smb/data/screens.hpp
    games/smb/src/smb/render/level_image.cpp
    games/smb/src/smb/render/level_image.hpp
    games/smb/src/smb/render/level_renderer.cpp
    games/smb/src/smb/render/level_renderer.hpp
)
target_include_directories(smb_data PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/games/smb/src)
target_link_libraries(smb_data PUBLIC platform_nes studio_sdk Qt5::Core Qt5::Gui)
studio_enable_warnings(smb_data)

# Super Mario Bros. plugin: profile, document lists and editor models.
add_library(smb_plugin STATIC
    games/smb/src/smb/plugin/demo_model.cpp
    games/smb/src/smb/plugin/demo_model.hpp
    games/smb/src/smb/plugin/graphics_models.cpp
    games/smb/src/smb/plugin/graphics_models.hpp
    games/smb/src/smb/plugin/level_model.cpp
    games/smb/src/smb/plugin/level_model.hpp
    games/smb/src/smb/plugin/metatile_model.cpp
    games/smb/src/smb/plugin/metatile_model.hpp
    games/smb/src/smb/plugin/music_model.cpp
    games/smb/src/smb/plugin/music_model.hpp
    games/smb/src/smb/plugin/player_models.cpp
    games/smb/src/smb/plugin/player_models.hpp
    games/smb/src/smb/plugin/playtest_model.cpp
    games/smb/src/smb/plugin/playtest_model.hpp
    games/smb/src/smb/plugin/screen_model.cpp
    games/smb/src/smb/plugin/screen_model.hpp
    games/smb/src/smb/plugin/smb_plugin.cpp
    games/smb/src/smb/plugin/smb_plugin.hpp
    games/smb/src/smb/plugin/smb_session.cpp
    games/smb/src/smb/plugin/smb_session.hpp
    games/smb/src/smb/plugin/sound_effects.cpp
    games/smb/src/smb/plugin/sound_effects.hpp
    games/smb/src/smb/plugin/text_model.cpp
    games/smb/src/smb/plugin/text_model.hpp
    games/smb/src/smb/plugin/world_models.cpp
    games/smb/src/smb/plugin/world_models.hpp
)
target_link_libraries(smb_plugin PUBLIC nes_editors smb_data studio_sdk)
studio_enable_warnings(smb_plugin)

# Original synthetic documents exercise the same codecs in public CI without
# game repositories or ROMs. Full ROM-derived comparisons are opt-in; see
# tools/test_smb_rom.py and docs/testing_smb.md.
add_executable(smb_level_renderer_golden_test
    games/smb/tests/level_renderer_golden_test.cpp
)
target_link_libraries(smb_level_renderer_golden_test PRIVATE smb_data)
studio_add_test(smb_level_renderer_golden_test tests/fixtures/smb/levels.json)

# Record insertion and removal, including unsorted columns and page commands.
add_executable(smb_area_streams_test
    games/smb/tests/area_streams_test.cpp
)
target_link_libraries(smb_area_streams_test PRIVATE smb_data)
studio_add_test(smb_area_streams_test tests/fixtures/smb/levels.json)

# Screen packets and text with original test strings and PPU writes.
add_executable(smb_screens_test
    games/smb/tests/screens_test.cpp
)
target_link_libraries(smb_screens_test PRIVATE smb_data)
studio_add_test(smb_screens_test tests/fixtures/smb/screens.json)

# Four-channel music, shared streams, edits and a looping noise pattern.
add_executable(smb_music_test
    games/smb/tests/music_test.cpp
)
target_link_libraries(smb_music_test PRIVATE smb_data)
studio_add_test(smb_music_test tests/fixtures/smb/music.json)

# Castle Excellent / Castlequest: the room document, its painter and the
# editor models.
add_library(castle_excellent_plugin STATIC
    games/castle_excellent/src/castle_excellent/data/levels.cpp
    games/castle_excellent/src/castle_excellent/data/levels.hpp
    games/castle_excellent/src/castle_excellent/data/music.cpp
    games/castle_excellent/src/castle_excellent/data/music.hpp
    games/castle_excellent/src/castle_excellent/plugin/animation_model.cpp
    games/castle_excellent/src/castle_excellent/plugin/animation_model.hpp
    games/castle_excellent/src/castle_excellent/plugin/castle_excellent_plugin.cpp
    games/castle_excellent/src/castle_excellent/plugin/castle_excellent_plugin.hpp
    games/castle_excellent/src/castle_excellent/plugin/castle_excellent_session.cpp
    games/castle_excellent/src/castle_excellent/plugin/castle_excellent_session.hpp
    games/castle_excellent/src/castle_excellent/plugin/cell_model.cpp
    games/castle_excellent/src/castle_excellent/plugin/cell_model.hpp
    games/castle_excellent/src/castle_excellent/plugin/demo_model.cpp
    games/castle_excellent/src/castle_excellent/plugin/demo_model.hpp
    games/castle_excellent/src/castle_excellent/plugin/map_model.cpp
    games/castle_excellent/src/castle_excellent/plugin/map_model.hpp
    games/castle_excellent/src/castle_excellent/plugin/music_models.cpp
    games/castle_excellent/src/castle_excellent/plugin/music_models.hpp
    games/castle_excellent/src/castle_excellent/plugin/room_model.cpp
    games/castle_excellent/src/castle_excellent/plugin/room_model.hpp
    games/castle_excellent/src/castle_excellent/plugin/screen_model.cpp
    games/castle_excellent/src/castle_excellent/plugin/screen_model.hpp
    games/castle_excellent/src/castle_excellent/plugin/sprite_model.cpp
    games/castle_excellent/src/castle_excellent/plugin/sprite_model.hpp
    games/castle_excellent/src/castle_excellent/plugin/table_models.cpp
    games/castle_excellent/src/castle_excellent/plugin/table_models.hpp
    games/castle_excellent/src/castle_excellent/render/room_painter.cpp
    games/castle_excellent/src/castle_excellent/render/room_painter.hpp
)
target_include_directories(castle_excellent_plugin PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/games/castle_excellent/src)
target_link_libraries(castle_excellent_plugin PUBLIC nes_editors studio_sdk)
studio_enable_warnings(castle_excellent_plugin)

# Doraemon: the World 1-3 maps, blocks and palettes of the resource bundle.
add_library(doraemon_plugin STATIC
    games/doraemon/src/doraemon/plugin/animation_model.cpp
    games/doraemon/src/doraemon/plugin/animation_model.hpp
    games/doraemon/src/doraemon/plugin/block_model.cpp
    games/doraemon/src/doraemon/plugin/block_model.hpp
    games/doraemon/src/doraemon/plugin/demo_model.cpp
    games/doraemon/src/doraemon/plugin/demo_model.hpp
    games/doraemon/src/doraemon/plugin/doraemon_plugin.cpp
    games/doraemon/src/doraemon/plugin/doraemon_plugin.hpp
    games/doraemon/src/doraemon/plugin/doraemon_session.cpp
    games/doraemon/src/doraemon/plugin/doraemon_session.hpp
    games/doraemon/src/doraemon/plugin/map_model.cpp
    games/doraemon/src/doraemon/plugin/music_model.cpp
    games/doraemon/src/doraemon/plugin/music_model.hpp
    games/doraemon/src/doraemon/plugin/map_model.hpp
    games/doraemon/src/doraemon/plugin/playtest_model.cpp
    games/doraemon/src/doraemon/plugin/playtest_model.hpp
    games/doraemon/src/doraemon/plugin/route_model.cpp
    games/doraemon/src/doraemon/plugin/route_model.hpp
    games/doraemon/src/doraemon/plugin/screen_model.cpp
    games/doraemon/src/doraemon/plugin/screen_model.hpp
    games/doraemon/src/doraemon/plugin/table_models.cpp
    games/doraemon/src/doraemon/plugin/table_models.hpp
    games/doraemon/src/doraemon/plugin/text_model.cpp
    games/doraemon/src/doraemon/plugin/text_model.hpp
    games/doraemon/src/doraemon/render/painter.cpp
    games/doraemon/src/doraemon/render/painter.hpp
)
target_include_directories(doraemon_plugin PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/games/doraemon/src)
target_link_libraries(doraemon_plugin PUBLIC nes_editors studio_sdk)
studio_enable_warnings(doraemon_plugin)

# Pac-Man: the maze, actor frames, screens and sound of the resource bundle.
add_library(pacman_plugin STATIC
    games/pacman/src/pacman/plugin/animation_model.cpp
    games/pacman/src/pacman/plugin/animation_model.hpp
    games/pacman/src/pacman/plugin/demo_model.cpp
    games/pacman/src/pacman/plugin/demo_model.hpp
    games/pacman/src/pacman/plugin/maze_model.cpp
    games/pacman/src/pacman/plugin/maze_model.hpp
    games/pacman/src/pacman/plugin/pacman_plugin.cpp
    games/pacman/src/pacman/plugin/pacman_plugin.hpp
    games/pacman/src/pacman/plugin/pacman_session.cpp
    games/pacman/src/pacman/plugin/pacman_session.hpp
    games/pacman/src/pacman/plugin/playtest_model.cpp
    games/pacman/src/pacman/plugin/playtest_model.hpp
    games/pacman/src/pacman/plugin/screen_model.cpp
    games/pacman/src/pacman/plugin/screen_model.hpp
    games/pacman/src/pacman/plugin/sound_model.cpp
    games/pacman/src/pacman/plugin/sound_model.hpp
    games/pacman/src/pacman/render/painter.cpp
    games/pacman/src/pacman/render/painter.hpp
)
target_include_directories(pacman_plugin PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/games/pacman/src)
target_link_libraries(pacman_plugin PUBLIC nes_editors studio_sdk)
studio_enable_warnings(pacman_plugin)

# Nuts & Milk: source-backed 2bpp CHR patterns through the shared NES tile editor.
add_library(nuts_milk_plugin STATIC
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_plugin.cpp
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_plugin.hpp
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_session.cpp
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_metatile_model.cpp
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_metatile_model.hpp
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_motion_model.cpp
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_session.hpp
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_level_model.cpp
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_level_model.hpp
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_screen_model.cpp
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_screen_model.hpp
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_music_model.cpp
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_music_model.hpp
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_palette_model.cpp
    games/nuts_milk/src/nuts_milk/plugin/nuts_milk_palette_model.hpp
)
target_include_directories(nuts_milk_plugin PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/games/nuts_milk/src)
target_link_libraries(nuts_milk_plugin PUBLIC nes_editors studio_sdk)
studio_enable_warnings(nuts_milk_plugin)
# Solomon's Key: the room documents, their painter and the editor models.
add_library(solomon_plugin STATIC
    games/solomon/src/solomon/data/documents.cpp
    games/solomon/src/solomon/data/documents.hpp
    games/solomon/src/solomon/data/names.cpp
    games/solomon/src/solomon/data/names.hpp
    games/solomon/src/solomon/data/text.cpp
    games/solomon/src/solomon/data/text.hpp
    games/solomon/src/solomon/plugin/animation_model.cpp
    games/solomon/src/solomon/plugin/animation_model.hpp
    games/solomon/src/solomon/plugin/mirror_models.cpp
    games/solomon/src/solomon/plugin/mirror_models.hpp
    games/solomon/src/solomon/plugin/palette_model.cpp
    games/solomon/src/solomon/plugin/palette_model.hpp
    games/solomon/src/solomon/plugin/presentation_models.cpp
    games/solomon/src/solomon/plugin/presentation_models.hpp
    games/solomon/src/solomon/plugin/room_model.cpp
    games/solomon/src/solomon/plugin/room_model.hpp
    games/solomon/src/solomon/plugin/solomon_plugin.cpp
    games/solomon/src/solomon/plugin/solomon_plugin.hpp
    games/solomon/src/solomon/plugin/solomon_session.cpp
    games/solomon/src/solomon/plugin/solomon_session.hpp
    games/solomon/src/solomon/plugin/sound_model.cpp
    games/solomon/src/solomon/plugin/sound_model.hpp
    games/solomon/src/solomon/plugin/text_models.cpp
    games/solomon/src/solomon/plugin/text_models.hpp
    games/solomon/src/solomon/render/room_painter.cpp
    games/solomon/src/solomon/render/room_painter.hpp
)
target_include_directories(solomon_plugin PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/games/solomon/src)
target_link_libraries(solomon_plugin PUBLIC nes_editors studio_sdk)
studio_enable_warnings(solomon_plugin)

# The one translation unit that names concrete plugins.
# Any ROM no game plugin knows: hex, raw tiles, header, playtest.
add_library(rom_plugin STATIC
    generic/src/rom/rom_models.cpp
    generic/src/rom/rom_models.hpp
    generic/src/rom/rom_plugin.cpp
    generic/src/rom/rom_plugin.hpp
    generic/src/rom/rom_session.cpp
    generic/src/rom/rom_session.hpp
    generic/src/rom/tile_formats.cpp
    generic/src/rom/tile_formats.hpp
)
target_include_directories(rom_plugin PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/generic/src)
target_link_libraries(rom_plugin PUBLIC studio_sdk)
studio_enable_warnings(rom_plugin)

add_library(studio_builtin_plugins STATIC
    builtin_plugins.cpp
    builtin_plugins.hpp
)
target_include_directories(studio_builtin_plugins PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(studio_builtin_plugins PUBLIC alien_soldier_plugin castle_excellent_plugin doraemon_plugin flicky_plugin pacman_plugin nuts_milk_plugin rom_plugin smb_plugin solomon_plugin studio_sdk)
studio_enable_warnings(studio_builtin_plugins)

# Tests against the projects the kit prepared in the game repositories
# (games:<repository>/...): they read them only, and pass as skipped where
# a project is not there.
add_executable(flicky_sound_document_test
    games/flicky/tests/sound_document_test.cpp
)
target_link_libraries(flicky_sound_document_test PRIVATE flicky_data studio_sdk)
studio_add_test(flicky_sound_document_test games:flicky_src/.retrolarium/ue/flicky-ue.rlj)

add_executable(alien_soldier_session_test
    games/alien_soldier/tests/session_test.cpp
)
target_link_libraries(alien_soldier_session_test PRIVATE alien_soldier_plugin)
# No game fixture: also run the synthetic case in the installed CI manifest.
add_test(NAME alien_soldier_scoped_revert COMMAND alien_soldier_session_test --scoped-revert)
set_property(GLOBAL APPEND_STRING PROPERTY STUDIO_TESTS
    "  {\"name\": \"alien_soldier_scoped_revert\", \"program\": \"$<TARGET_FILE_NAME:alien_soldier_session_test>\", \"arguments\": []},\n")
studio_add_test(alien_soldier_session_test games:alien_soldier_src/.retrolarium/jp/alien-soldier-jp.rlj)

add_executable(castle_excellent_room_edit_test
    games/castle_excellent/tests/room_edit_test.cpp
)
target_link_libraries(castle_excellent_room_edit_test PRIVATE castle_excellent_plugin studio_editors)
studio_add_test(castle_excellent_room_edit_test)

add_executable(castle_excellent_object_limits_test
    games/castle_excellent/tests/object_limits_test.cpp
)
target_link_libraries(castle_excellent_object_limits_test PRIVATE castle_excellent_plugin)
studio_add_test(castle_excellent_object_limits_test)

add_executable(castle_excellent_music_retune_test
    games/castle_excellent/tests/music_retune_test.cpp
)
target_link_libraries(castle_excellent_music_retune_test PRIVATE castle_excellent_plugin)
studio_add_test(castle_excellent_music_retune_test
    games:castle_excellent_src/.retrolarium/castlequest-usa/castle-excellent-castlequest-usa.rlj)

add_executable(solomon_text_and_rooms_test
    games/solomon/tests/text_and_rooms_test.cpp
)
target_link_libraries(solomon_text_and_rooms_test PRIVATE solomon_plugin)
studio_add_test(solomon_text_and_rooms_test games:solomon_no_kagi_src/.retrolarium/usa/solomons-key-usa.rlj)

add_executable(rom_project_test
    generic/tests/rom_project_test.cpp
)
target_link_libraries(rom_project_test PRIVATE rom_plugin)
studio_add_test(rom_project_test)

# Checked copies of game libraries, for the tests of malformed documents: the
# same sources with Qt's and libstdc++'s index checks on, so a read or write
# past an array aborts the test instead of passing unseen. The studio itself
# links the unchecked libraries.
function(studio_checked_copy target)
    get_target_property(sources ${target} SOURCES)
    get_target_property(includes ${target} INCLUDE_DIRECTORIES)
    get_target_property(links ${target} LINK_LIBRARIES)
    add_library(${target}_checked STATIC ${sources})
    target_include_directories(${target}_checked PUBLIC ${includes})
    target_link_libraries(${target}_checked PUBLIC ${links})
    target_compile_definitions(${target}_checked PUBLIC QT_FORCE_ASSERTS _GLIBCXX_ASSERTIONS)
endfunction()
studio_checked_copy(smb_data)
studio_checked_copy(castle_excellent_plugin)
studio_checked_copy(solomon_plugin)

add_executable(malformed_documents_test
    tests/malformed_documents_test.cpp
)
target_link_libraries(malformed_documents_test PRIVATE smb_data_checked castle_excellent_plugin_checked
    solomon_plugin_checked studio_sdk)
studio_add_test(malformed_documents_test)
