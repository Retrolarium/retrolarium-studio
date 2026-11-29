"""ROM-free functional checks for multi-build GUI workflows and IPS exports."""

import copy
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("workflow_runner", ROOT / "tools/gui_regression/run.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def digest(data):
    return hashlib.sha256(data).hexdigest()


class GuiWorkflowTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.original = b"abcdef"
        self.edited = b"abXYef"
        self.rom = self.root / "original.fixture"
        self.rom.write_bytes(self.original)
        self.artifact = self.root / "built.fixture"
        self.artifact.write_bytes(self.original)
        self.scenario = dict(
            input_sha256=digest(self.original),
            expected_sha256=digest(self.original),
            workflow=dict(kind="roundtrip", edited_sha256=digest(self.edited)),
        )
        self.report = dict(
            status="PASS",
            actual_sha256=digest(self.original),
            input_sha256=digest(self.original),
            artifact_path=str(self.artifact),
            library_layout_contract=2,
            undo_redo_verified=True,
            workflow_result=dict(
                kind="roundtrip",
                complete=True,
                original_state_restored=True,
                reopened_original=True,
                original_semantic_sha256=digest(b"original semantic snapshot"),
                reopened_semantic_sha256=digest(b"original semantic snapshot"),
            ),
            workflow_builds=[],
        )
        for name, data in (("unmodified", self.original), ("edited", self.edited), ("after-undo", self.original)):
            path = self.root / (name + ".fixture")
            path.write_bytes(data)
            self.report["workflow_builds"].append(
                dict(
                    stage=name,
                    path=str(path),
                    sha256=digest(data),
                    previous_artifact_existed=name != "unmodified",
                    previous_artifact_removed=name != "unmodified",
                )
            )

    def verify(self):
        runner.verify_workflow_result(self.report, self.scenario, self.rom, self.root)

    def ips(self):
        patch = self.root / "exported.ips"
        patch.write_bytes(b"PATCH\x00\x00\x02\x00\x02XYEOF")
        self.artifact.write_bytes(self.edited)
        self.scenario.update(expected_sha256=digest(self.edited), workflow=dict(kind="ips"))
        self.report.update(
            actual_sha256=digest(self.edited),
            workflow_result=dict(
                kind="ips",
                complete=True,
                exported_through_menu=True,
                confirmation_handled=True,
                ips_path=str(patch),
                ips_sha256=digest(patch.read_bytes()),
            ),
        )
        return patch

    def combined(self):
        self.scenario = runner.load_scenario(ROOT / "tools/gui_regression/workflows/smb1_ju_combined.json")
        self.scenario.update(input_sha256=digest(self.original), expected_sha256=digest(self.edited))
        self.artifact.write_bytes(self.edited)
        retained = self.root / "combined.fixture"
        retained.write_bytes(self.edited)
        states = []
        for step in self.scenario["workflow"]["steps"]:
            expected = {"value": 1}
            states.append(
                dict(
                    step=copy.deepcopy(step),
                    before={"value": 0},
                    expected=expected,
                    after=copy.deepcopy(expected),
                    navigated=copy.deepcopy(expected),
                    reopened=copy.deepcopy(expected),
                    undo_redo_verified=True,
                )
            )
        self.report.update(
            actual_sha256=digest(self.edited),
            workflow_result=dict(kind="combined", complete=True),
            workflow_steps=states,
            workflow_builds=[
                dict(
                    stage="combined",
                    path=str(retained),
                    sha256=digest(self.edited),
                    previous_artifact_existed=False,
                    previous_artifact_removed=False,
                )
            ],
        )

    def test_combined_recipe_declares_level_graphics_and_music(self):
        self.combined()
        runner.validate_workflow_scenario(self.scenario)
        self.assertEqual(
            {"levels", "graphics", "sound"}, {s["project"]["kind"] for s in self.scenario["workflow"]["steps"]}
        )

    def test_combined_cannot_omit_the_music_tab(self):
        self.combined()
        self.scenario["workflow"]["steps"][2]["project"]["kind"] = "text"
        with self.assertRaisesRegex(ValueError, "level, graphics and music"):
            runner.validate_workflow_scenario(self.scenario)

    def test_combined_cannot_repeat_one_document_as_different_steps(self):
        self.combined()
        self.scenario["workflow"]["steps"][2] = copy.deepcopy(self.scenario["workflow"]["steps"][1])
        with self.assertRaisesRegex(ValueError, "distinct documents"):
            runner.validate_workflow_scenario(self.scenario)

    def test_combined_cannot_mix_game_revisions(self):
        self.combined()
        self.scenario["workflow"]["steps"][1]["project"]["revision"] = "another"
        with self.assertRaisesRegex(ValueError, "same exact game profile"):
            runner.validate_workflow_scenario(self.scenario)

    def test_combined_requires_every_exact_reopened_snapshot(self):
        self.combined()
        self.verify()
        self.assertTrue(self.report["workflow_verified"])

    def test_combined_cannot_claim_success_with_a_missing_step(self):
        self.combined()
        self.report["workflow_steps"].pop()
        with self.assertRaisesRegex(ValueError, "every fixed step"):
            self.verify()

    def test_combined_cannot_lose_an_earlier_edit_after_reopening(self):
        self.combined()
        self.report["workflow_steps"][0]["reopened"] = {"value": 0}
        with self.assertRaisesRegex(ValueError, "survive navigation and reopening"):
            self.verify()

    def test_combined_requires_each_steps_undo_redo(self):
        self.combined()
        self.report["workflow_steps"][1]["undo_redo_verified"] = False
        with self.assertRaisesRegex(ValueError, "Undo/Redo"):
            self.verify()

    def test_combined_rehashes_the_retained_final_build(self):
        self.combined()
        Path(self.report["workflow_builds"][0]["path"]).write_bytes(self.original)
        with self.assertRaisesRegex(ValueError, "retained ROM"):
            self.verify()

    def close_workflow(self, choice):
        self.scenario.update(
            workflow=dict(kind="close", choice=choice, edited_sha256=digest(self.edited)),
            expected_sha256=digest(self.original if choice == "discard" else self.edited),
        )
        before, edited = {"timer": "400"}, {"timer": "300"}
        final = self.original if choice == "discard" else self.edited
        self.artifact.write_bytes(final)
        retained = self.root / ("close-" + choice + ".fixture")
        retained.write_bytes(final)
        self.report.update(
            actual_sha256=digest(final),
            workflow_result=dict(
                kind="close",
                complete=True,
                choice=choice,
                dialog_count=1,
                before=before,
                edited=edited,
                reopened=copy.deepcopy(before if choice == "discard" else edited),
                cancel_retained_session=choice == "cancel",
                cancel_retained_dirty_edit=choice == "cancel",
            ),
            workflow_builds=[
                dict(
                    stage="close-" + choice,
                    path=str(retained),
                    sha256=digest(final),
                    previous_artifact_existed=False,
                    previous_artifact_removed=False,
                )
            ],
        )

    def test_close_recipes_pin_the_exact_choice_outcomes(self):
        for choice in ("save", "discard", "cancel"):
            with self.subTest(choice=choice):
                scenario = runner.load_scenario(ROOT / f"tools/gui_regression/workflows/smb1_ju_close_{choice}.json")
                expected = scenario["input_sha256"] if choice == "discard" else scenario["workflow"]["edited_sha256"]
                self.assertEqual(expected, scenario["expected_sha256"])

    def test_all_three_unsaved_choices_have_verified_exact_states_and_hashes(self):
        for choice in ("save", "discard", "cancel"):
            with self.subTest(choice=choice):
                self.close_workflow(choice)
                runner.validate_workflow_scenario(self.scenario)
                self.verify()
                self.assertTrue(self.report["workflow_verified"])

    def test_unsaved_choice_is_fixed_and_not_inferred(self):
        self.close_workflow("save")
        self.scenario["workflow"]["choice"] = "unexpected"
        with self.assertRaisesRegex(ValueError, "Save/Discard/Cancel"):
            runner.validate_workflow_scenario(self.scenario)

    def test_discard_cannot_pin_the_edited_rom_as_its_outcome(self):
        self.close_workflow("discard")
        self.scenario["expected_sha256"] = digest(self.edited)
        with self.assertRaisesRegex(ValueError, "fixed choice"):
            runner.validate_workflow_scenario(self.scenario)

    def test_cancel_cannot_destroy_the_open_session(self):
        self.close_workflow("cancel")
        self.report["workflow_result"]["cancel_retained_session"] = False
        with self.assertRaisesRegex(ValueError, "original session"):
            self.verify()

    def test_discard_must_reopen_the_original_state(self):
        self.close_workflow("discard")
        self.report["workflow_result"]["reopened"] = {"timer": "300"}
        with self.assertRaisesRegex(ValueError, "retained discarded edits"):
            self.verify()

    def test_save_must_reopen_the_edited_state(self):
        self.close_workflow("save")
        self.report["workflow_result"]["reopened"] = {"timer": "400"}
        with self.assertRaisesRegex(ValueError, "lost data"):
            self.verify()

    def test_unsaved_close_requires_one_actual_dialog(self):
        self.close_workflow("save")
        self.report["workflow_result"]["dialog_count"] = 0
        with self.assertRaisesRegex(ValueError, "exactly the declared dialog"):
            self.verify()

    def test_unsaved_close_rehashes_its_retained_build(self):
        self.close_workflow("save")
        Path(self.report["workflow_builds"][0]["path"]).write_bytes(self.original)
        with self.assertRaisesRegex(ValueError, "pinned outcome"):
            self.verify()

    def source_cancellation(self):
        self.scenario["workflow"]["kind"] = "source-cancel"
        self.report["workflow_result"]["kind"] = "source-cancel"
        self.report["source_cancel_process"] = dict(started=True, cancelled=True, label="Open " + self.rom.name)
        self.report["source_cancellation"] = dict(
            cancel_button_clicked=True,
            cancelled_while_busy=True,
            process_cancelled=True,
            no_project_after_cancel=True,
            recovery_requested=True,
            recovery_profile_verified=True,
        )

    def build_recovery(self):
        self.scenario.update(expected_sha256=digest(self.edited), workflow=dict(kind="build-recovery"))
        self.artifact.write_bytes(self.edited)
        self.report.update(
            actual_sha256=digest(self.edited),
            workflow_result=dict(
                kind="build-recovery",
                complete=True,
                seed_artifact_removed=True,
                output_directory_fixture_created=True,
                failed_build_observed=True,
                failure_diagnostics=[dict(severity="error", message="synthetic output-write failure")],
                no_regular_artifact_after_failure=True,
                fixture_removed_nonrecursively=True,
                before={"timer": "400"},
                expected={"timer": "300"},
                before_failure={"timer": "300"},
                after_failure={"timer": "300"},
                reopened={"timer": "300"},
            ),
            workflow_builds=[],
        )
        for stage in ("before-failure", "recovered"):
            path = self.root / (stage + ".fixture")
            path.write_bytes(self.edited)
            self.report["workflow_builds"].append(
                dict(
                    stage=stage,
                    path=str(path),
                    sha256=digest(self.edited),
                    previous_artifact_existed=False,
                    previous_artifact_removed=False,
                )
            )

    def test_source_cancel_recipe_returns_to_the_exact_original(self):
        scenario = runner.load_scenario(ROOT / "tools/gui_regression/workflows/smb1_ju_source_cancel.json")
        self.assertEqual(scenario["input_sha256"], scenario["expected_sha256"])

    def test_actual_preparation_cancel_and_full_recovery_can_pass(self):
        self.source_cancellation()
        runner.validate_workflow_scenario(self.scenario)
        self.verify()
        self.assertTrue(self.report["workflow_verified"])

    def test_source_cancel_requires_an_actual_cancelled_process(self):
        self.source_cancellation()
        self.report["source_cancellation"]["process_cancelled"] = False
        with self.assertRaisesRegex(ValueError, "actually cancelled"):
            self.verify()

    def test_cancelled_preparation_cannot_have_opened_a_partial_project(self):
        self.source_cancellation()
        self.report["source_cancellation"]["no_project_after_cancel"] = False
        with self.assertRaisesRegex(ValueError, "actually cancelled"):
            self.verify()

    def test_build_recovery_recipe_has_a_reviewed_edited_outcome(self):
        scenario = runner.load_scenario(ROOT / "tools/gui_regression/workflows/smb1_ju_build_recovery.json")
        self.assertNotEqual(scenario["input_sha256"], scenario["expected_sha256"])

    def test_build_recovery_verifies_state_and_both_successful_artifacts(self):
        self.build_recovery()
        runner.validate_workflow_scenario(self.scenario)
        self.verify()
        self.assertTrue(self.report["workflow_verified"])

    def test_build_failure_cannot_lose_the_edited_state(self):
        self.build_recovery()
        self.report["workflow_result"]["after_failure"] = {"timer": "400"}
        with self.assertRaisesRegex(ValueError, "lost the exact edited state"):
            self.verify()

    def test_build_recovery_requires_an_observed_failure(self):
        self.build_recovery()
        self.report["workflow_result"]["failed_build_observed"] = False
        with self.assertRaisesRegex(ValueError, "actual controlled failure"):
            self.verify()

    def test_build_recovery_rehashes_the_seed_copy(self):
        self.build_recovery()
        Path(self.report["workflow_builds"][0]["path"]).write_bytes(self.original)
        with self.assertRaisesRegex(ValueError, "reviewed edited outcome"):
            self.verify()

    def test_build_recovery_requires_a_fresh_recovered_build(self):
        self.build_recovery()
        self.report["workflow_builds"].pop()
        with self.assertRaisesRegex(ValueError, "fresh recovered builds"):
            self.verify()

    def test_build_recovery_cannot_substitute_the_original_rom(self):
        self.build_recovery()
        self.scenario["expected_sha256"] = self.scenario["input_sha256"]
        with self.assertRaisesRegex(ValueError, "distinct reviewed edited"):
            runner.validate_workflow_scenario(self.scenario)

    def test_build_recovery_requires_the_output_fixture_to_be_removed(self):
        self.build_recovery()
        self.report["workflow_result"]["fixture_removed_nonrecursively"] = False
        with self.assertRaisesRegex(ValueError, "cleanup"):
            self.verify()

    def test_source_cancellation_requires_the_real_started_source_process(self):
        self.source_cancellation()
        self.report["source_cancel_process"]["started"] = False
        with self.assertRaisesRegex(ValueError, "active source preparation"):
            self.verify()

    def test_build_recovery_keeps_the_failure_diagnostic_after_closing(self):
        self.build_recovery()
        self.report["workflow_result"]["failure_diagnostics"] = []
        with self.assertRaisesRegex(ValueError, "failure diagnostic"):
            self.verify()

    def fill_workflow(self):
        self.scenario = runner.load_scenario(ROOT / "tools/gui_regression/workflows/smb1_ju_tile_fill.json")
        self.scenario.update(input_sha256=digest(self.original), expected_sha256=digest(self.edited))
        pixels = [1] * 64
        for at in (0, 1, 8, 10):
            pixels[at] = 0
        region = [0, 1, 8]
        region_hash = digest(b"[0,1,8]")
        self.scenario["edit"].update(old=0, new=2, region_count=3, region_sha256=region_hash)
        before = {"tiles": [pixels]}
        expected = copy.deepcopy(before)
        for at in region:
            expected["tiles"][0][at] = 2
        retained = self.root / "fill.fixture"
        retained.write_bytes(self.edited)
        self.artifact.write_bytes(self.edited)
        self.report.update(
            actual_sha256=digest(self.edited),
            workflow_result=dict(kind="editor", tool="fill", tool_selected="fill", complete=True),
            semantic_before=before,
            semantic_expected=expected,
            semantic_after=copy.deepcopy(expected),
            semantic_reopened=copy.deepcopy(expected),
            tile_fill_region=dict(count=3, sha256=region_hash),
            workflow_builds=[
                dict(
                    stage="edited",
                    path=str(retained),
                    sha256=digest(self.edited),
                    previous_artifact_existed=False,
                    previous_artifact_removed=False,
                )
            ],
        )

    def delete_workflow(self):
        target = dict(id="object:0", label="Fixture object", x=1, y=1, width=1, height=1, movable=True, outlined=False)
        later = dict(target, id="object:1", x=2)
        other = dict(target, id="enemy:0", x=3)
        before = dict(cells=[[0] * 4 for _ in range(3)], objects=[other, target, later])
        edit = dict(operation="delete-map-object", object=copy.deepcopy(target), renumber_prefix="object:")
        expected = dict(cells=copy.deepcopy(before["cells"]), objects=[other, dict(later, id="object:0")])
        self.scenario.update(
            expected_sha256=digest(self.edited), edit=edit, workflow=dict(kind="editor", tool="delete-object")
        )
        self.artifact.write_bytes(self.edited)
        retained = self.root / "deleted.fixture"
        retained.write_bytes(self.edited)
        self.report.update(
            actual_sha256=digest(self.edited),
            semantic_before=before,
            semantic_expected=copy.deepcopy(expected),
            semantic_after=copy.deepcopy(expected),
            semantic_reopened=copy.deepcopy(expected),
            workflow_result=dict(kind="editor", tool="delete-object", tool_selected="map.delete-key", complete=True),
            workflow_builds=[
                dict(
                    stage="edited",
                    path=str(retained),
                    sha256=digest(self.edited),
                    previous_artifact_existed=False,
                    previous_artifact_removed=False,
                )
            ],
        )

    def test_delete_rechecks_remaining_objects_and_reopened_state(self):
        self.delete_workflow()
        runner.validate_workflow_scenario(self.scenario)
        self.verify()
        self.assertTrue(self.report["workflow_verified"])

    def test_delete_rejects_changed_target_identity_or_bounds(self):
        self.delete_workflow()
        self.scenario["edit"]["object"]["x"] = 2
        with self.assertRaisesRegex(ValueError, "fixed original object"):
            self.verify()

    def test_delete_cannot_lose_another_object(self):
        self.delete_workflow()
        self.report["semantic_after"]["objects"].pop(0)
        with self.assertRaisesRegex(ValueError, "unrelated data"):
            self.verify()

    def test_delete_cannot_silently_change_another_map_cell(self):
        self.delete_workflow()
        self.report["semantic_reopened"]["cells"][0][0] = 1
        with self.assertRaisesRegex(ValueError, "unrelated data"):
            self.verify()

    def test_delete_requires_the_real_keyboard_action(self):
        self.delete_workflow()
        self.report["workflow_result"]["tool_selected"] = "map.removeObject"
        with self.assertRaisesRegex(ValueError, "actual editor tool"):
            self.verify()

    def test_delete_requires_explicit_numeric_renumbering(self):
        self.delete_workflow()
        self.scenario["edit"]["renumber_prefix"] = "wrong:"
        with self.assertRaisesRegex(ValueError, "numeric object namespace"):
            runner.validate_workflow_scenario(self.scenario)

    def test_delete_coupled_cells_are_pinned_to_original_values(self):
        self.delete_workflow()
        before, edit = self.report["semantic_before"], self.scenario["edit"]
        edit["state_changes"] = [dict(path=["cells", "1", "1"], old=0, new=3)]
        expected = runner.reference_delete_state(before, edit)
        self.assertEqual(3, expected["cells"][1][1])
        edit["state_changes"][0]["old"] = 1
        with self.assertRaisesRegex(ValueError, "fixed original value"):
            runner.reference_delete_state(before, edit)

    def reorder_workflow(self):
        before = dict(
            frames=[
                dict(frame=0, pieces=[dict(id="piece:0", label="A")]),
                dict(frame=1, pieces=[dict(id="piece:0", label="B")]),
                dict(frame=2, pieces=[dict(id="piece:0", label="C")]),
            ]
        )
        for index, frame in enumerate(before["frames"]):
            frame.update(
                frame_id=f"slot-{index}",
                frame_label=f"Slot {index}",
                frame_detail="1 tick",
                render_width=8,
                render_height=8,
                render_sha256=digest(frame["pieces"][0]["label"].encode()),
            )
        edit = dict(operation="reorder-animation-frames", frame_count=3, frame_identity="slot", **{"from": 0, "to": 1})
        expected = copy.deepcopy(before)
        expected["frames"][0]["pieces"][0]["label"] = "B"
        expected["frames"][1]["pieces"][0]["label"] = "A"
        expected["frames"][0]["render_sha256"] = before["frames"][1]["render_sha256"]
        expected["frames"][1]["render_sha256"] = before["frames"][0]["render_sha256"]
        self.editor_workflow("reorder-frames", "composition.reorder", edit, before, expected)

    def editor_workflow(self, tool, control, edit, before, expected):
        self.scenario.update(expected_sha256=digest(self.edited), edit=edit, workflow=dict(kind="editor", tool=tool))
        self.artifact.write_bytes(self.edited)
        retained = self.root / "editor.fixture"
        retained.write_bytes(self.edited)
        self.report.update(
            actual_sha256=digest(self.edited),
            semantic_before=before,
            semantic_expected=copy.deepcopy(expected),
            semantic_after=copy.deepcopy(expected),
            semantic_reopened=copy.deepcopy(expected),
            workflow_result=dict(kind="editor", tool=tool, tool_selected=control, complete=True),
            workflow_builds=[
                dict(
                    stage="edited",
                    path=str(retained),
                    sha256=digest(self.edited),
                    previous_artifact_existed=False,
                    previous_artifact_removed=False,
                )
            ],
        )

    def test_reorder_verifies_all_frames_and_fixed_slots(self):
        self.reorder_workflow()
        runner.validate_workflow_scenario(self.scenario)
        self.verify()
        self.assertTrue(self.report["workflow_verified"])

    def test_reorder_cannot_change_a_third_frame(self):
        self.reorder_workflow()
        self.report["semantic_after"]["frames"][2]["pieces"][0]["label"] = "D"
        with self.assertRaisesRegex(ValueError, "unrelated data"):
            self.verify()

    def test_reorder_requires_adjacent_valid_frames(self):
        self.reorder_workflow()
        self.scenario["edit"]["to"] = 2
        with self.assertRaisesRegex(ValueError, "two fixed adjacent slots"):
            runner.validate_workflow_scenario(self.scenario)

    def test_reorder_identical_frames_do_not_prove_an_edit(self):
        self.reorder_workflow()
        first, second = self.report["semantic_before"]["frames"][:2]
        second["pieces"] = copy.deepcopy(first["pieces"])
        second["render_sha256"] = first["render_sha256"]
        with self.assertRaisesRegex(ValueError, "identical"):
            self.verify()

    def test_reorder_requires_every_original_frame(self):
        self.reorder_workflow()
        self.report["semantic_before"]["frames"].pop()
        with self.assertRaisesRegex(ValueError, "every original frame"):
            self.verify()

    def test_reorder_content_identity_moves_with_image_for_flicky(self):
        self.reorder_workflow()
        self.scenario["edit"]["frame_identity"] = "content"
        before = self.report["semantic_before"]
        expected = copy.deepcopy(self.report["semantic_expected"])
        for destination, source in ((0, 1), (1, 0)):
            for key in ("frame_id", "frame_label", "frame_detail"):
                expected["frames"][destination][key] = before["frames"][source][key]
        self.report.update(
            semantic_expected=copy.deepcopy(expected),
            semantic_after=copy.deepcopy(expected),
            semantic_reopened=copy.deepcopy(expected),
        )
        self.verify()

    def test_reorder_cannot_claim_success_from_frame_ids_without_image_evidence(self):
        self.reorder_workflow()
        del self.report["semantic_before"]["frames"][0]["render_sha256"]
        with self.assertRaisesRegex(ValueError, "every original image"):
            self.verify()

    def test_reorder_image_must_follow_swapped_content(self):
        self.reorder_workflow()
        self.report["semantic_after"]["frames"][0]["render_sha256"] = self.report["semantic_before"]["frames"][0][
            "render_sha256"
        ]
        with self.assertRaisesRegex(ValueError, "unrelated data"):
            self.verify()

    def note_duration_workflow(self):
        note = dict(id="voice:0", start=0, length=4, pitch=60, pitch_editable=True, length_editable=True)
        before = dict(channels=[dict(id="voice", notes=[note, dict(note, id="voice:1", start=4)])])
        edit = dict(
            operation="sequence-length",
            channel="voice",
            note="voice:0",
            pitch=60,
            old=4,
            new=6,
            state_changes=[dict(path=["channels", "0", "notes", "1", "start"], old=4, new=6)],
        )
        expected = copy.deepcopy(before)
        expected["channels"][0]["notes"][0]["length"] = 6
        expected["channels"][0]["notes"][1]["start"] = 6
        self.editor_workflow("note-length", "sequencer.shift-drag", edit, before, expected)

    def test_note_duration_checks_later_note_timing_and_reopen(self):
        self.note_duration_workflow()
        runner.validate_workflow_scenario(self.scenario)
        self.verify()
        self.assertTrue(self.report["workflow_verified"])

    def test_note_duration_requires_a_pinned_original_pitch(self):
        self.note_duration_workflow()
        del self.scenario["edit"]["pitch"]
        with self.assertRaisesRegex(ValueError, "fixed original pitch"):
            runner.validate_workflow_scenario(self.scenario)

    def test_note_duration_rejects_the_wrong_original_pitch(self):
        self.note_duration_workflow()
        self.report["semantic_before"]["channels"][0]["notes"][0]["pitch"] = 61
        with self.assertRaisesRegex(ValueError, "original length/pitch"):
            self.verify()

    def test_note_duration_cannot_change_pitch(self):
        self.note_duration_workflow()
        self.report["semantic_after"]["channels"][0]["notes"][0]["pitch"] = 61
        with self.assertRaisesRegex(ValueError, "unrelated data"):
            self.verify()

    def test_note_duration_requires_an_editable_note(self):
        self.note_duration_workflow()
        self.report["semantic_before"]["channels"][0]["notes"][0]["length_editable"] = False
        with self.assertRaisesRegex(ValueError, "read-only"):
            self.verify()

    def test_note_duration_requires_real_shift_drag(self):
        self.note_duration_workflow()
        self.report["workflow_result"]["tool_selected"] = "sequencer.pitch-key"
        with self.assertRaisesRegex(ValueError, "actual editor tool"):
            self.verify()

    def test_note_duration_requires_positive_distinct_lengths(self):
        self.note_duration_workflow()
        self.scenario["edit"]["new"] = 0
        with self.assertRaisesRegex(ValueError, "positive tick lengths"):
            runner.validate_workflow_scenario(self.scenario)

    def paste_workflow(self):
        source = dict(id="object:0", label="Fixture object", x=1, y=1, width=1, height=1, movable=True, outlined=False)
        pasted = dict(source, id="object:1", x=3)
        before = dict(cells=[[0] * 5 for _ in range(3)], objects=[source])
        edit = dict(
            operation="copy-paste-map-object",
            object=source,
            pasted=pasted,
            destination=dict(x=3, y=1),
            payload=dict(schema="retrolarium.castle-excellent-object", schema_version=1, encoded_type=1, x=1, y=1),
        )
        expected = dict(cells=copy.deepcopy(before["cells"]), objects=[copy.deepcopy(source), copy.deepcopy(pasted)])
        self.editor_workflow("copy-paste", "map.copy-paste-keys", copy.deepcopy(edit), before, expected)
        self.report["copied_payload"] = copy.deepcopy(edit["payload"])
        self.report["clipboard_guard"] = dict(snapshot_saved=True, restored=True, newer_content_preserved=False)

    def test_copy_paste_checks_exact_new_record_and_preserves_originals(self):
        self.paste_workflow()
        runner.validate_workflow_scenario(self.scenario)
        self.verify()
        self.assertTrue(self.report["workflow_verified"])

    def test_copy_paste_payload_position_can_differ_from_rendered_sprite_bounds(self):
        self.paste_workflow()
        self.scenario["edit"]["payload"]["x"] = 2
        runner.validate_workflow_scenario(self.scenario)

    def test_note_duration_coupled_change_cannot_replace_primary_length(self):
        self.note_duration_workflow()
        self.scenario["edit"]["state_changes"] = [dict(path=["channels", "0", "notes", "0", "length"], old=6, new=7)]
        with self.assertRaisesRegex(ValueError, "primary fixed note duration"):
            self.verify()

    def paste_preparation(self):
        self.paste_workflow()
        before = copy.deepcopy(self.report["semantic_before"])
        removed = dict(before["objects"][0], id="object:1", x=4, label="Removed fixture object")
        original = copy.deepcopy(before)
        original["objects"].append(removed)
        preparation = dict(operation="delete-map-object", object=removed, renumber_prefix="object:")
        self.scenario["edit"]["delete_before_paste"] = preparation
        self.report["paste_preparation"] = dict(
            edit=copy.deepcopy(preparation),
            original=original,
            expected=copy.deepcopy(before),
            after=copy.deepcopy(before),
            undo_redo_verified=True,
        )

    def test_copy_paste_can_make_space_with_an_explicit_verified_deletion(self):
        self.paste_preparation()
        runner.validate_workflow_scenario(self.scenario)
        self.verify()
        self.assertTrue(self.report["workflow_verified"])

    def test_copy_paste_cannot_skip_its_space_making_deletion(self):
        self.paste_preparation()
        del self.report["paste_preparation"]
        with self.assertRaisesRegex(ValueError, "space-making deletion"):
            self.verify()

    def test_copy_paste_preparation_cannot_modify_the_preserved_source(self):
        self.paste_preparation()
        self.report["paste_preparation"]["after"]["objects"][0]["x"] = 2
        with self.assertRaisesRegex(ValueError, "preparation changed unrelated data"):
            self.verify()

    def test_copy_paste_cannot_hide_an_undeclared_preparation(self):
        self.paste_preparation()
        del self.scenario["edit"]["delete_before_paste"]
        with self.assertRaisesRegex(ValueError, "undeclared preparatory deletion"):
            self.verify()

    def test_copy_paste_cannot_modify_original_object(self):
        self.paste_workflow()
        self.report["semantic_after"]["objects"][0]["x"] = 2
        with self.assertRaisesRegex(ValueError, "unrelated data"):
            self.verify()

    def test_copy_paste_rejects_another_clipboard_payload(self):
        self.paste_workflow()
        self.report["copied_payload"]["encoded_type"] = 2
        with self.assertRaisesRegex(ValueError, "exact copied payload"):
            self.verify()

    def test_copy_paste_requires_clipboard_restore_or_preserved_newer_content(self):
        self.paste_workflow()
        self.report["clipboard_guard"]["restored"] = False
        with self.assertRaisesRegex(ValueError, "owner's clipboard"):
            self.verify()

    def test_copy_paste_must_not_overwrite_newer_user_clipboard(self):
        self.paste_workflow()
        self.report["clipboard_guard"].update(restored=False, newer_content_preserved=True)
        self.verify()
        self.assertTrue(self.report["workflow_verified"])

    def test_copy_paste_cannot_reuse_existing_identity(self):
        self.paste_workflow()
        self.scenario["edit"]["pasted"]["id"] = "object:0"
        with self.assertRaisesRegex(ValueError, "new identity"):
            runner.validate_workflow_scenario(self.scenario)

    def test_fill_region_does_not_wrap_between_rows(self):
        pixels = [1] * 64
        pixels[7] = pixels[8] = 0
        self.assertEqual([7], runner.reference_fill_region(pixels, 7, 0))

    def test_fill_region_is_four_connected_not_diagonal(self):
        pixels = [1] * 64
        pixels[0] = pixels[9] = 0
        self.assertEqual([0], runner.reference_fill_region(pixels, 0, 0))

    def test_fill_pilot_pins_a_real_multi_pixel_region(self):
        scenario = runner.load_scenario(ROOT / "tools/gui_regression/workflows/smb1_ju_tile_fill.json")
        self.assertEqual(24, scenario["edit"]["region_count"])
        self.assertRegex(scenario["edit"]["region_sha256"], "^[0-9a-f]{64}$")

    def test_fill_cannot_disguise_a_single_pixel_edit(self):
        self.fill_workflow()
        self.scenario["edit"]["region_count"] = 1
        with self.assertRaisesRegex(ValueError, "multi-pixel"):
            runner.validate_scenario(self.scenario)

    def test_fill_requires_a_fixed_predeclared_region_hash(self):
        self.fill_workflow()
        self.scenario["edit"].pop("region_sha256")
        with self.assertRaisesRegex(ValueError, "fixed region hash"):
            runner.validate_scenario(self.scenario)

    def test_fill_tool_cannot_claim_an_ordinary_pencil_recipe(self):
        self.fill_workflow()
        self.scenario["edit"]["operation"] = "tile-pixel"
        with self.assertRaisesRegex(ValueError, "mismatching fixed operation"):
            runner.validate_scenario(self.scenario)

    def test_fill_verifies_all_other_pixels_and_reopening(self):
        self.fill_workflow()
        runner.validate_scenario(self.scenario)
        self.verify()
        self.assertTrue(self.report["workflow_verified"])

    def test_fill_requires_the_actual_toolbar_tool(self):
        self.fill_workflow()
        self.report["workflow_result"]["tool_selected"] = "pencil"
        with self.assertRaisesRegex(ValueError, "actual editor tool"):
            self.verify()

    def test_fill_cannot_change_an_unconnected_pixel(self):
        self.fill_workflow()
        self.report["semantic_after"]["tiles"][0][10] = 2
        with self.assertRaisesRegex(ValueError, "unrelated data"):
            self.verify()

    def test_fill_cannot_lose_pixels_after_reopening(self):
        self.fill_workflow()
        self.report["semantic_reopened"] = copy.deepcopy(self.report["semantic_before"])
        with self.assertRaisesRegex(ValueError, "exact reopened state"):
            self.verify()

    def test_ips_data_records_preserve_unmentioned_bytes(self):
        patch = b"PATCH\x00\x00\x01\x00\x01X\x00\x00\x04\x00\x01YEOF"
        self.assertEqual(b"aXcdYf", runner.apply_ips(self.original, patch))

    def test_ips_rle_and_extension_have_independent_expected_bytes(self):
        patch = b"PATCH\x00\x00\x07\x00\x00\x00\x03ZEOF"
        self.assertEqual(b"abcdef\x00ZZZ", runner.apply_ips(self.original, patch))

    def test_ips_optional_final_size_is_applied(self):
        self.assertEqual(b"abc", runner.apply_ips(self.original, b"PATCHEOF\x00\x00\x03"))

    def test_ips_incomplete_record_is_not_a_successful_patch(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            runner.apply_ips(self.original, b"PATCH\x00\x00\x01\x00\x04X")

    def test_fixed_pilot_recipes_are_valid_and_do_not_infer_hashes(self):
        for name in ("smb1_ju_roundtrip", "smb1_ju_ips"):
            scenario = runner.load_scenario(ROOT / f"tools/gui_regression/workflows/{name}.json")
            self.assertRegex(scenario["expected_sha256"], "^[0-9a-f]{64}$")

    def test_unknown_workflows_cannot_silently_run_the_old_single_edit(self):
        self.scenario["workflow"]["kind"] = "combined-typo"
        with self.assertRaisesRegex(ValueError, "unsupported GUI workflow"):
            runner.validate_workflow_scenario(self.scenario)

    def test_roundtrip_final_hash_must_be_the_exact_input(self):
        self.scenario["expected_sha256"] = digest(self.edited)
        with self.assertRaisesRegex(ValueError, "exact original"):
            runner.validate_workflow_scenario(self.scenario)

    def test_roundtrip_requires_a_distinct_reviewed_intermediate_hash(self):
        self.scenario["workflow"]["edited_sha256"] = digest(self.original)
        with self.assertRaisesRegex(ValueError, "distinct reviewed"):
            runner.validate_workflow_scenario(self.scenario)

    def test_roundtrip_rehashes_all_three_retained_builds(self):
        self.verify()
        self.assertTrue(self.report["workflow_verified"])

    def test_roundtrip_missing_intermediate_build_cannot_pass(self):
        self.report["workflow_builds"].pop(1)
        with self.assertRaisesRegex(ValueError, "all three"):
            self.verify()

    def test_roundtrip_rejects_a_changed_retained_build(self):
        Path(self.report["workflow_builds"][1]["path"]).write_bytes(self.original)
        with self.assertRaisesRegex(ValueError, "pinned hash"):
            self.verify()

    def test_roundtrip_requires_actual_undo_and_reopen_evidence(self):
        self.report["workflow_result"]["reopened_original"] = False
        with self.assertRaisesRegex(ValueError, "reopen"):
            self.verify()

    def test_roundtrip_reopened_snapshot_must_match_the_original(self):
        self.report["workflow_result"]["reopened_semantic_sha256"] = digest(b"another snapshot")
        with self.assertRaisesRegex(ValueError, "semantic snapshot"):
            self.verify()

    def test_workflow_rechecks_the_actual_input_rom(self):
        self.rom.write_bytes(self.edited)
        with self.assertRaisesRegex(ValueError, "input ROM"):
            self.verify()

    def test_ips_export_is_applied_independently_and_compared_byte_for_byte(self):
        self.ips()
        self.verify()
        self.assertTrue(self.report["ips_verification"]["matches_built_rom"])
        self.assertEqual(digest(self.edited), self.report["ips_verification"]["patched_sha256"])

    def test_ips_that_produces_another_rom_cannot_pass(self):
        self.ips()
        self.artifact.write_bytes(self.original)
        with self.assertRaisesRegex(ValueError, "differs"):
            self.verify()

    def test_ips_requires_the_real_gui_confirmation(self):
        self.ips()
        self.report["workflow_result"]["confirmation_handled"] = False
        with self.assertRaisesRegex(ValueError, "normal GUI flow"):
            self.verify()

    def test_outer_validator_rejects_old_native_success_for_a_new_workflow(self):
        del self.report["workflow_result"]
        runner.validate_result(
            self.report,
            dict(timed_out=False, exit=0),
            self.scenario["expected_sha256"],
            self.rom,
            self.root,
            scenario=self.scenario,
        )
        self.assertEqual("FAIL", self.report["status"])
        self.assertIn("Workflow verification", self.report["stop_reason"])


if __name__ == "__main__":
    unittest.main()
