"""Synthetic-only tests for incremental Gaussian log progress parsing."""

import unittest

from molrelay.progress import Progress, snapshot_from_text


def state(snapshot):
    """Return only persistent state, dropping per-update metadata."""
    return {
        key: value for key, value in snapshot.items() if key not in ("changed", "updated_lines")
    }


SCF_ITERATION = """\
 Entering Gaussian System, Link 0=g16.exe
 Entering Link 1 = l1.exe PID=100.
 Cycle   1  Pass 0  IDiag  1:
 Cycle   2  Pass 0  IDiag  1:
 Cycle   3  Pass 0  IDiag  1:
 SCF Done:  E(RB3LYP) =  -76.4009349476     A.U. after    3 cycles
"""

OPT_FREQ_LOG = """\
 Entering Gaussian System, Link 0=g16.exe
 Initial command:
 Entering Link 1 = l1.exe PID=100.
 Cycle   1  Pass 0  IDiag  1:
 SCF Done:  E(RB3LYP) =  -76.4009349476     A.U. after    1 cycles
 Step number   1 out of a maximum of   20
         Item               Value     Threshold  Converged?
 Maximum Force            0.063193     0.000450     NO
 RMS     Force            0.052808     0.000300     NO
 Maximum Displacement     0.089168     0.001800     NO
 RMS     Displacement     0.064705     0.001200     NO
 Cycle   1  Pass 0  IDiag  1:
 SCF Done:  E(RB3LYP) =  -76.4086509855     A.U. after    1 cycles
 Step number   2 out of a maximum of   20
         Item               Value     Threshold  Converged?
 Maximum Force            0.000046     0.000450     YES
 RMS     Force            0.000039     0.000300     YES
 Maximum Displacement     0.000102     0.001800     YES
 RMS     Displacement     0.000072     0.001200     YES
 Optimization completed.
 Job cpu time:       0 days  0 hours  0 minutes 11.0 seconds.
 Elapsed time:       0 days  0 hours  0 minutes  6.5 seconds.
 Normal termination of Gaussian 16 at Sun Dec 20 16:23:26 2026.
 (Enter l1.exe)
 Link1:  Proceeding to internal job step number  2.
 Cycle   1  Pass 1  IDiag  1:
 SCF Done:  E(RB3LYP) =  -76.4089539737     A.U. after    1 cycles
 Harmonic frequencies (cm**-1), IR intensities (KM/Mole), Raman scattering
 Frequencies --   1712.9230              3727.7901              3849.7982
 Job cpu time:       0 days  0 hours  0 minutes  5.0 seconds.
 Elapsed time:       0 days  0 hours  0 minutes  2.9 seconds.
 Normal termination of Gaussian 16 at Sun Dec 20 16:23:31 2026.
"""

EXPECTED_FINAL = {
    "phase": "finished",
    "scf_cycle": 1,
    "scf_energy_hartree": -76.4089539737,
    "optimization_step": 2,
    "max_force": 0.000046,
    "rms_force": 0.000039,
    "max_displacement": 0.000102,
    "rms_displacement": 0.000072,
    "converged": True,
    "optimization_completed": True,
    "frequency_modes": 3,
    "imaginary_modes": 0,
    "normal_terminations": 2,
    "error_termination": False,
    "diagnosis": None,
    "job_cpu_seconds": 5.0,
    "elapsed_seconds": 2.9,
}

STEP_ONE = """\
 Step number   1 out of a maximum of   20
         Item               Value     Threshold  Converged?
 Maximum Force            0.063193     0.000450     NO
 RMS     Force            0.052808     0.000300     NO
 Maximum Displacement     0.089168     0.001800     NO
 RMS     Displacement     0.064705     0.001200     NO
"""

STEP_TWO = """\
 Step number   2 out of a maximum of   20
         Item               Value     Threshold  Converged?
 Maximum Force            0.000046     0.000450     YES
 RMS     Force            0.000039     0.000300     YES
 Maximum Displacement     0.000102     0.001800     YES
 RMS     Displacement     0.000072     0.001200     YES
 Optimization completed.
"""

INTERMEDIATE_THEN_ERROR = """\
 Cycle   1  Pass 0  IDiag  1:
 SCF Done:  E(RB3LYP) =  -76.4009349476     A.U. after    1 cycles
 Step number   1 out of a maximum of   20
         Item               Value     Threshold  Converged?
 Maximum Force            0.000046     0.000450     YES
 RMS     Force            0.000039     0.000300     YES
 Maximum Displacement     0.000102     0.001800     YES
 RMS     Displacement     0.000072     0.001200     YES
 Optimization completed.
 Normal termination of Gaussian 16 at Sun Dec 20 16:23:26 2026.
 (Enter l1.exe)
 Link1:  Proceeding to internal job step number  2.
 Cycle   1  Pass 0  IDiag  1:
 Convergence failure -- run terminated.
 Error termination via Lnk1e in l502.exe at Sun Dec 20 16:23:27 2026.
"""


class InitialStateTests(unittest.TestCase):
    def test_initial_snapshot_is_empty(self):
        snapshot = Progress().snapshot()
        self.assertEqual(
            set(snapshot),
            {
                "phase",
                "scf_cycle",
                "scf_energy_hartree",
                "optimization_step",
                "max_force",
                "rms_force",
                "max_displacement",
                "rms_displacement",
                "converged",
                "optimization_completed",
                "frequency_modes",
                "imaginary_modes",
                "normal_terminations",
                "error_termination",
                "diagnosis",
                "job_cpu_seconds",
                "elapsed_seconds",
                "changed",
                "updated_lines",
            },
        )
        self.assertEqual(snapshot["phase"], "unknown")
        for key in (
            "scf_cycle",
            "scf_energy_hartree",
            "optimization_step",
            "max_force",
            "rms_force",
            "max_displacement",
            "rms_displacement",
            "converged",
            "imaginary_modes",
            "diagnosis",
            "job_cpu_seconds",
            "elapsed_seconds",
        ):
            self.assertIsNone(snapshot[key], key)
        self.assertEqual(snapshot["frequency_modes"], 0)
        self.assertEqual(snapshot["normal_terminations"], 0)
        self.assertFalse(snapshot["optimization_completed"])
        self.assertFalse(snapshot["error_termination"])
        self.assertFalse(snapshot["changed"])
        self.assertEqual(snapshot["updated_lines"], 0)

    def test_snapshot_is_a_copy(self):
        progress = Progress()
        snapshot = progress.snapshot()
        snapshot["phase"] = "error"
        snapshot["frequency_modes"] = 99
        self.assertEqual(progress.snapshot()["phase"], "unknown")
        self.assertEqual(progress.snapshot()["frequency_modes"], 0)

        returned = progress.update(" Cycle   1  Pass 0  IDiag  1:\n")
        returned["scf_cycle"] = 42
        self.assertEqual(progress.snapshot()["scf_cycle"], 1)

    def test_snapshot_from_empty_text_matches_initial_snapshot(self):
        self.assertEqual(state(snapshot_from_text("")), state(Progress().snapshot()))


class ScfProgressTests(unittest.TestCase):
    def test_cycle_and_latest_scf_done(self):
        progress = Progress()
        snapshot = progress.update(" Cycle   1  Pass 0  IDiag  1:\n")
        self.assertEqual(snapshot["phase"], "scf")
        self.assertEqual(snapshot["scf_cycle"], 1)
        self.assertTrue(snapshot["changed"])
        self.assertEqual(snapshot["updated_lines"], 1)

        snapshot = progress.update(" Cycle   2  Pass 0  IDiag  1:\n")
        self.assertEqual(snapshot["scf_cycle"], 2)
        snapshot = progress.update(
            " SCF Done:  E(RB3LYP) =  -7.64009349476D+01     A.U. after    2 cycles\n"
        )
        self.assertEqual(snapshot["phase"], "scf")
        self.assertAlmostEqual(snapshot["scf_energy_hartree"], -76.4009349476)
        self.assertEqual(snapshot["scf_cycle"], 2)

        snapshot = progress.update(
            " SCF Done:  E(RB3LYP) =  -76.4086509855     A.U. after    3 cycles\n"
        )
        self.assertAlmostEqual(snapshot["scf_energy_hartree"], -76.4086509855)
        self.assertEqual(snapshot["scf_cycle"], 3)

    def test_unprinted_fields_stay_empty(self):
        snapshot = snapshot_from_text(SCF_ITERATION)
        self.assertEqual(snapshot["phase"], "scf")
        self.assertEqual(snapshot["scf_cycle"], 3)
        self.assertAlmostEqual(snapshot["scf_energy_hartree"], -76.4009349476)
        for key in (
            "optimization_step",
            "max_force",
            "rms_force",
            "max_displacement",
            "rms_displacement",
            "converged",
            "imaginary_modes",
            "diagnosis",
            "job_cpu_seconds",
            "elapsed_seconds",
        ):
            self.assertIsNone(snapshot[key], key)
        self.assertFalse(snapshot["optimization_completed"])
        self.assertEqual(snapshot["frequency_modes"], 0)
        self.assertEqual(snapshot["normal_terminations"], 0)
        self.assertFalse(snapshot["error_termination"])
        self.assertTrue(snapshot["changed"])
        self.assertEqual(snapshot["updated_lines"], len(SCF_ITERATION.splitlines()))


class OptimizationTests(unittest.TestCase):
    def test_multistep_tables_keep_latest_values_only(self):
        progress = Progress()
        snapshot = progress.update(STEP_ONE)
        self.assertEqual(snapshot["phase"], "optimization")
        self.assertEqual(snapshot["optimization_step"], 1)
        self.assertEqual(snapshot["max_force"], 0.063193)
        self.assertEqual(snapshot["rms_force"], 0.052808)
        self.assertEqual(snapshot["max_displacement"], 0.089168)
        self.assertEqual(snapshot["rms_displacement"], 0.064705)
        self.assertIs(snapshot["converged"], False)
        self.assertFalse(snapshot["optimization_completed"])

        snapshot = progress.update(STEP_TWO)
        self.assertEqual(snapshot["optimization_step"], 2)
        self.assertEqual(snapshot["max_force"], 0.000046)
        self.assertEqual(snapshot["rms_force"], 0.000039)
        self.assertEqual(snapshot["max_displacement"], 0.000102)
        self.assertEqual(snapshot["rms_displacement"], 0.000072)
        self.assertIs(snapshot["converged"], True)
        self.assertTrue(snapshot["optimization_completed"])

    def test_converged_requires_all_four_yes(self):
        lines = STEP_TWO.splitlines(keepends=True)
        progress = Progress()
        snapshot = None
        for line in lines[:4]:
            snapshot = progress.update(line)
            self.assertIsNone(snapshot["converged"])
        snapshot = progress.update(lines[4])
        self.assertEqual(snapshot["max_displacement"], 0.000102)
        self.assertIsNone(snapshot["rms_displacement"])
        self.assertIsNone(snapshot["converged"])
        snapshot = progress.update(lines[5])
        self.assertIs(snapshot["converged"], True)
        self.assertEqual(snapshot["rms_displacement"], 0.000072)

    def test_new_table_resets_previous_convergence(self):
        progress = Progress()
        progress.update(STEP_TWO)
        self.assertIs(progress.snapshot()["converged"], True)
        snapshot = progress.update(
            "         Item               Value     Threshold  Converged?\n"
        )
        self.assertIsNone(snapshot["converged"])
        self.assertIsNone(snapshot["max_force"])
        self.assertIsNone(snapshot["rms_displacement"])

    def test_table_without_header_is_recognized(self):
        rows = "".join(STEP_TWO.splitlines(keepends=True)[2:6])
        snapshot = snapshot_from_text(rows)
        self.assertIs(snapshot["converged"], True)
        self.assertEqual(snapshot["phase"], "optimization")
        self.assertEqual(snapshot["max_force"], 0.000046)


class FrequencyTests(unittest.TestCase):
    def test_frequency_modes_accumulate_and_low_frequencies_are_ignored(self):
        progress = Progress()
        snapshot = progress.update(" Harmonic frequencies (cm**-1), IR intensities (KM/Mole)\n")
        self.assertEqual(snapshot["phase"], "frequency")
        self.assertEqual(snapshot["frequency_modes"], 0)
        self.assertIsNone(snapshot["imaginary_modes"])
        snapshot = progress.update(" Frequencies --   1712.9230   3727.7901   3849.7982\n")
        self.assertEqual(snapshot["frequency_modes"], 3)
        self.assertEqual(snapshot["imaginary_modes"], 0)
        snapshot = progress.update(" Frequencies --   -123.4560    500.0000\n")
        self.assertEqual(snapshot["frequency_modes"], 5)
        self.assertEqual(snapshot["imaginary_modes"], 1)
        snapshot = progress.update(" Low frequencies ---  -21.2878  -20.2149  -10.8162\n")
        self.assertEqual(snapshot["frequency_modes"], 5)
        self.assertEqual(snapshot["imaginary_modes"], 1)
        self.assertEqual(snapshot["phase"], "frequency")

    def test_frequency_before_any_mode_is_none(self):
        snapshot = Progress().snapshot()
        self.assertIsNone(snapshot["imaginary_modes"])
        self.assertEqual(snapshot["frequency_modes"], 0)


class TerminationTests(unittest.TestCase):
    def test_intermediate_normal_termination_then_final_error(self):
        lines = INTERMEDIATE_THEN_ERROR.splitlines(keepends=True)
        self.assertEqual(len(lines), 15)
        progress = Progress()
        snapshot = None
        for line in lines[:10]:
            snapshot = progress.update(line)
        self.assertEqual(snapshot["phase"], "finished")
        self.assertEqual(snapshot["normal_terminations"], 1)
        self.assertFalse(snapshot["error_termination"])
        self.assertTrue(snapshot["optimization_completed"])
        self.assertIs(snapshot["converged"], True)

        snapshot = progress.update(lines[10])
        self.assertEqual(snapshot["phase"], "link1")
        snapshot = progress.update(lines[11])
        self.assertEqual(snapshot["phase"], "link1")
        snapshot = progress.update(lines[12])
        self.assertEqual(snapshot["phase"], "scf")
        snapshot = progress.update(lines[13])
        self.assertEqual(snapshot["diagnosis"], "scf")
        self.assertFalse(snapshot["error_termination"])
        snapshot = progress.update(lines[14])
        self.assertEqual(snapshot["phase"], "error")
        self.assertTrue(snapshot["error_termination"])
        self.assertEqual(snapshot["normal_terminations"], 1)
        self.assertTrue(snapshot["optimization_completed"])

    def test_error_termination_without_diagnosis(self):
        snapshot = snapshot_from_text(" Error termination via Lnk1e in l9999.exe\n")
        self.assertEqual(snapshot["phase"], "error")
        self.assertTrue(snapshot["error_termination"])
        self.assertIsNone(snapshot["diagnosis"])
        self.assertEqual(snapshot["normal_terminations"], 0)

    def test_diagnosis_categories(self):
        cases = [
            (" Convergence failure -- run terminated.\n", "scf"),
            (" Optimization stopped.\n", "optimization"),
            (" QPErr --- an error occurred.\n", "input"),
            (" galloc: could not allocate memory.\n", "memory"),
            (" Erroneous write.\n", "disk"),
            (" FileIO operation on non-existent file.\n", "checkpoint"),
        ]
        for fragment, expected in cases:
            with self.subTest(expected=expected):
                progress = Progress()
                snapshot = progress.update(fragment)
                self.assertEqual(snapshot["diagnosis"], expected)
                snapshot = progress.update(" Error termination via Lnk1e in l9999.exe\n")
                self.assertTrue(snapshot["error_termination"])
                self.assertEqual(snapshot["phase"], "error")

    def test_diagnosis_uses_glog_priority(self):
        progress = Progress()
        progress.update(" Convergence failure -- run terminated.\n")
        snapshot = progress.update(" galloc: could not allocate memory.\n")
        self.assertEqual(snapshot["diagnosis"], "memory")


class TimingTests(unittest.TestCase):
    def test_job_cpu_and_elapsed_time(self):
        progress = Progress()
        snapshot = progress.update(
            " Job cpu time:       0 days  0 hours  0 minutes 11.0 seconds.\n"
        )
        self.assertEqual(snapshot["job_cpu_seconds"], 11.0)
        self.assertIsNone(snapshot["elapsed_seconds"])
        snapshot = progress.update(
            " Elapsed time:       0 days  0 hours  0 minutes  6.5 seconds.\n"
        )
        self.assertEqual(snapshot["elapsed_seconds"], 6.5)
        snapshot = progress.update(
            " Job cpu time:       1 days  2 hours  3 minutes  4.5 seconds.\n"
        )
        self.assertEqual(snapshot["job_cpu_seconds"], 86400 + 7200 + 180 + 4.5)
        snapshot = progress.update(
            " Elapsed time:       0 days  0 hours  1 minutes  0.25 seconds.\n"
        )
        self.assertEqual(snapshot["elapsed_seconds"], 60.25)


class PhaseTests(unittest.TestCase):
    def test_phase_transitions(self):
        progress = Progress()
        cases = [
            (" Entering Gaussian System, Link 0=g16.exe\n", "starting"),
            (" Entering Link 1 = l1.exe PID=1.\n", "link1"),
            (" Cycle   1  Pass 0  IDiag  1:\n", "scf"),
            (" Step number   1 out of a maximum of   20\n", "optimization"),
            (" Normal termination of Gaussian 16 at x\n", "finished"),
            (" (Enter l1.exe)\n", "link1"),
            (" Link1:  Proceeding to internal job step number  2.\n", "link1"),
            (" Cycle   1  Pass 1  IDiag  1:\n", "scf"),
            (" Harmonic frequencies (cm**-1)\n", "frequency"),
            (" Frequencies --   100.0   200.0\n", "frequency"),
            (" Normal termination of Gaussian 16 at x\n", "finished"),
        ]
        for line, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(progress.update(line)["phase"], expected)
        self.assertEqual(progress.snapshot()["normal_terminations"], 2)

    def test_td_and_irc_markers(self):
        progress = Progress()
        self.assertEqual(
            progress.update(" IRC --- following the reaction path\n")["phase"], "irc"
        )
        self.assertEqual(
            progress.update(
                " Excited State   1:      Singlet-A  4.1234 eV  300.12 nm  f=0.0123\n"
            )["phase"],
            "td",
        )
        td_route = Progress()
        self.assertEqual(td_route.update(" #p B3LYP/6-31G(d) TD=(nstates=5)\n")["phase"], "td")


class ChunkingTests(unittest.TestCase):
    def test_full_log_final_snapshot(self):
        snapshot = snapshot_from_text(OPT_FREQ_LOG)
        self.assertEqual(state(snapshot), EXPECTED_FINAL)
        self.assertTrue(snapshot["changed"])
        self.assertEqual(snapshot["updated_lines"], len(OPT_FREQ_LOG.splitlines()))

    def test_arbitrary_chunk_sizes(self):
        for size in (1, 2, 3, 5, 7, 11, 64, len(OPT_FREQ_LOG)):
            with self.subTest(size=size):
                progress = Progress()
                snapshot = None
                total_lines = 0
                for start in range(0, len(OPT_FREQ_LOG), size):
                    snapshot = progress.update(OPT_FREQ_LOG[start : start + size])
                    total_lines += snapshot["updated_lines"]
                assert snapshot is not None
                self.assertEqual(state(snapshot), EXPECTED_FINAL)
                self.assertEqual(total_lines, len(OPT_FREQ_LOG.splitlines()))

    def test_char_by_char_across_crlf(self):
        text = OPT_FREQ_LOG.replace("\n", "\r\n")
        progress = Progress()
        snapshot = None
        for character in text:
            snapshot = progress.update(character)
        assert snapshot is not None
        self.assertEqual(state(snapshot), EXPECTED_FINAL)
        self.assertEqual(snapshot["updated_lines"], 1)

    def test_every_two_way_split_of_a_small_log(self):
        expected = state(snapshot_from_text(SCF_ITERATION))
        for first in range(len(SCF_ITERATION) + 1):
            for second in range(first, len(SCF_ITERATION) + 1):
                progress = Progress()
                progress.update(SCF_ITERATION[:first])
                progress.update(SCF_ITERATION[first:second])
                snapshot = progress.update(SCF_ITERATION[second:])
                self.assertEqual(state(snapshot), expected, f"split at {first}, {second}")

    def test_remainder_is_retained_until_newline(self):
        progress = Progress()
        snapshot = progress.update(" Normal termination of Gaussian 16")
        self.assertNotEqual(snapshot["phase"], "finished")
        self.assertFalse(snapshot["changed"])
        self.assertEqual(snapshot["updated_lines"], 0)
        snapshot = progress.update(" at Sun Dec 20 16:23:26 2026.\n")
        self.assertEqual(snapshot["phase"], "finished")
        self.assertEqual(snapshot["normal_terminations"], 1)
        self.assertTrue(snapshot["changed"])
        self.assertEqual(snapshot["updated_lines"], 1)

        partial = Progress()
        snapshot = partial.update(" SCF Done:  E(RB3LYP) = -76.4009349476")
        self.assertIsNone(snapshot["scf_energy_hartree"])
        self.assertFalse(snapshot["changed"])
        snapshot = partial.update("     A.U. after    9 cycles\n")
        self.assertAlmostEqual(snapshot["scf_energy_hartree"], -76.4009349476)
        self.assertEqual(snapshot["scf_cycle"], 9)

    def test_flush_parses_unterminated_final_line(self):
        text = OPT_FREQ_LOG.rstrip("\n")
        progress = Progress()
        snapshot = progress.update(text)
        self.assertEqual(snapshot["normal_terminations"], 1)
        self.assertEqual(snapshot["phase"], "frequency")
        self.assertEqual(snapshot["updated_lines"], len(text.splitlines()) - 1)
        snapshot = progress.flush()
        self.assertEqual(state(snapshot), EXPECTED_FINAL)
        self.assertTrue(snapshot["changed"])
        self.assertEqual(snapshot["updated_lines"], 1)
        self.assertEqual(state(snapshot_from_text(text)), EXPECTED_FINAL)
        repeated = progress.flush()
        self.assertFalse(repeated["changed"])
        self.assertEqual(repeated["updated_lines"], 0)
        self.assertEqual(state(repeated), EXPECTED_FINAL)

    def test_unchanged_updates_do_not_recount(self):
        progress = Progress()
        progress.update(OPT_FREQ_LOG)
        before = state(progress.snapshot())
        for chunk, lines in (("", 0), ("\n", 1), (" unrelated output line\n", 1), ("   \n", 1)):
            with self.subTest(chunk=chunk):
                snapshot = progress.update(chunk)
                self.assertFalse(snapshot["changed"])
                self.assertEqual(snapshot["updated_lines"], lines)
                self.assertEqual(state(snapshot), before)
        again = progress.snapshot()
        self.assertEqual(again["frequency_modes"], 3)
        self.assertEqual(again["normal_terminations"], 2)
        self.assertEqual(again["updated_lines"], progress.snapshot()["updated_lines"])

    def test_repeated_cycle_marker_does_not_report_a_change(self):
        progress = Progress()
        first = progress.update(" Cycle   1  Pass 0  IDiag  1:\n")
        self.assertTrue(first["changed"])
        second = progress.update(" Cycle   1  Pass 0  IDiag  1:\n")
        self.assertFalse(second["changed"])
        self.assertEqual(second["scf_cycle"], 1)
        self.assertEqual(second["updated_lines"], 1)


if __name__ == "__main__":
    unittest.main()
