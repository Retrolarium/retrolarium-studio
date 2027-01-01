"""Execute the movie control branches used by the generated MAME Lua script."""

from pathlib import Path
import shutil
import subprocess
import unittest


LUA = shutil.which("lua5.4") or shutil.which("lua")


@unittest.skipUnless(LUA, "Lua 5.4 is installed in the Linux CI job")
class MovieControlTests(unittest.TestCase):
    def test_loading_a_movie_state_runs_the_next_frame_command(self):
        source = (Path(__file__).resolve().parents[1] / "src/runtime/emulator_runner.cpp").read_text()
        start = source.index("local function play_frame(entry)")
        play = source[start : source.index("\nend", start) + 4]
        start = source.index("    local recording =", source.index("emu.add_machine_post_load_notifier(function()"))
        load = source[start : source.index("\nend))", start)]
        program = (
            play
            + """
function restore(saved,frame)
"""
            + load
            + """
end
function set_pads(value) pads = value end
function state_event(event) assert(event == "loaded") end
machine = {
    soft_reset = function() resets = resets + 1 end,
    hard_reset = function() powers = powers + 1 end
}
for _, mode in ipairs({"play","resume"}) do
    for _, action in ipairs({"reset","power",""}) do
        movie_mode, done, resets, powers = mode, 99, 0, 0
        retrolarium_movie, retrolarium_power_frame, pads = {}, nil, nil
        log = {{1,2},{3,4,action}}
        restore({{1,2}},1)
        assert(done == 1 and retrolarium_movie.frame == 1 and pads == log[2])
        assert(resets == (action == "reset" and 1 or 0))
        assert(powers == (action == "power" and 1 or 0))
        assert(retrolarium_power_frame == (action == "power" and 1 or nil))
    end
end
"""
        )
        result = subprocess.run([LUA, "-"], input=program, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_explicit_stop_releases_input_and_cancels_the_stop_timer(self):
        source = (Path(__file__).resolve().parents[1] / "src/runtime/emulator_runner.cpp").read_text()
        start = source.index('    elseif verb == "stopmovie" then') + len('    elseif verb == "stopmovie" then')
        stop = source[start : source.index('    elseif verb == "flush" then', start)]
        start = source.index('        if movie_mode == "record" then', source.index("local function control_tick()"))
        tick = source[start : source.index("        if replay_to ~= nil then", start)]
        prelude = """
movie_mode, movie_stop_at, movie_finished = "play", 5, false
movie_editing, movie_close, user_paused = false, false, false
log, inputs, done, exits, feeds = {{1}, {2}, {3}, {4}, {5}}, {}, 1, 0, 0
machine = {exit = function() exits = exits + 1 end}
function write_movie() return nil end
function write_status() end
function set_pads(value) pads = value end
function set_event(value) event = value end
function play_frame(value) feeds = feeds + 1 end
"""
        program = (
            prelude
            + "\nfunction stop_movie()\n"
            + stop
            + "\nend\nfunction tick()\n"
            + tick
            + """
end
stop_movie()
for frame = 2, 8 do done = frame; tick() end
assert(movie_mode == "" and movie_stop_at == 0 and not movie_finished)
assert(feeds == 0 and exits == 0 and pads == nil)
-- A natural end retains only the timer, without feeding any log input.
movie_mode, movie_stop_at, movie_finished, log, done = "play", 5, false, {{1}, {2}}, 2
tick()
assert(movie_finished and movie_mode == "" and event == "ended")
done = 3; tick()
assert(feeds == 0 and exits == 0)
done = 5; tick()
assert(exits == 1)
-- A failed recording save leaves the movie and its timer active.
movie_mode, movie_finished, movie_stop_at = "record", false, 5
function write_movie() return false end
stop_movie()
assert(movie_mode == "record" and movie_stop_at == 5)
"""
        )
        result = subprocess.run([LUA, "-"], input=program, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
