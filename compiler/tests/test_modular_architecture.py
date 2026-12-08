"""Unit tests for the modular compiler layout and shared front-end loader/checker."""

import ast as py_ast
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import motif
from motif import (
    MotifCompilerError,
    State,
    check_program,
    compile_program,
    load_program,
    parse_motif,
)
from motif import builtins as motif_builtins
from motif import compiler as motif_compiler
from motif import errors as motif_errors
from motif import evaluator as motif_evaluator
from motif import expressions as motif_expressions
from motif import importer as motif_importer
from motif import ir as motif_ir
from motif import state as motif_state
from motif import templates as motif_templates
from motif import theory as motif_theory


class TestModularArchitecture(unittest.TestCase):
    def test_submodule_reexports_and_identity(self):
        # Package-level and motif.compiler compatibility exports must resolve to canonical classes/functions
        self.assertIs(MotifCompilerError, motif_errors.MotifCompilerError)
        self.assertIs(motif_compiler.MotifCompilerError, motif_errors.MotifCompilerError)

        for name in (
            "BaseBackend",
            "MusicalEvent",
            "NoteEvent",
            "TempoEvent",
            "SustainEvent",
            "DynamicEvent",
            "KeyChangeEvent",
            "FermataEvent",
            "MusicalStructure",
        ):
            self.assertIs(getattr(motif, name), getattr(motif_ir, name))
            self.assertIs(getattr(motif_compiler, name), getattr(motif_ir, name))

        self.assertIs(State, motif_state.State)
        self.assertIs(motif_compiler.State, motif_state.State)
        self.assertIs(motif_compiler.SCALES, motif_theory.SCALES)
        self.assertIs(motif_compiler.PITCH_OFFSETS, motif_theory.PITCH_OFFSETS)
        self.assertIs(motif_compiler.evaluate_duration, motif_expressions.evaluate_duration)
        self.assertIs(motif_compiler.evaluate_repeat, motif_expressions.evaluate_repeat)
        self.assertIs(motif_compiler.validate_template_params, motif_templates.validate_template_params)
        self.assertIs(motif_compiler.apply_function, motif_builtins.apply_function)
        self.assertIs(motif_compiler.evaluate_node, motif_evaluator.evaluate_node)
        self.assertIs(motif_compiler.load_program, motif_importer.load_program)
        self.assertIs(load_program, motif_importer.load_program)
        self.assertIs(check_program, motif_compiler.check_program)
        self.assertIs(compile_program, motif_compiler.compile_program)

    def test_core_modules_are_backend_agnostic(self):
        # Hard invariant (ADR-010): core compiler modules must never import mido or motif.backends
        motif_dir = os.path.dirname(os.path.abspath(motif_compiler.__file__))
        core_modules = [
            "ast.py",
            "builtins.py",
            "compiler.py",
            "errors.py",
            "evaluator.py",
            "expressions.py",
            "importer.py",
            "ir.py",
            "parser.py",
            "state.py",
            "templates.py",
            "theory.py",
        ]

        for filename in core_modules:
            filepath = os.path.join(motif_dir, filename)
            with open(filepath, "r", encoding="utf-8") as f:
                tree = py_ast.parse(f.read(), filename=filepath)

            for node in py_ast.walk(tree):
                if isinstance(node, py_ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name == "mido" or alias.name.startswith("mido.") or alias.name.startswith("motif.backends"),
                            f"{filename} unexpectedly imports backend module '{alias.name}'",
                        )
                elif isinstance(node, py_ast.ImportFrom):
                    mod = node.module or ""
                    self.assertFalse(
                        mod == "mido" or mod.startswith("mido.") or mod.startswith("motif.backends"),
                        f"{filename} unexpectedly imports from backend module '{mod}'",
                    )


class TestSharedLoaderAndChecker(unittest.TestCase):
    def test_load_program_fail_fast_vs_collect_errors(self):
        code = """
        a = C4
        a = D4
        bad(C4) = C4
        metadata: { key: "G", key: "D" }
        main = a
        """
        program = parse_motif(code, filepath="multi_err.mtf")

        # Fail-fast mode (used by compile_program / evaluate_import) raises the first metadata error
        with self.assertRaises(MotifCompilerError) as ctx:
            load_program(program, collect_errors=False)
        self.assertIn("must appear at the top of the file", str(ctx.exception))

        # Diagnostic collection mode (used by check_program / cli --check) accumulates all front-end errors
        state, errors = load_program(program, collect_errors=True)
        messages = [str(e) for e in errors]
        self.assertTrue(any("must appear at the top of the file" in m for m in messages))
        self.assertTrue(any("Duplicate metadata key 'key'" in m for m in messages))
        self.assertTrue(any("Variable 'a' is already defined" in m for m in messages))
        self.assertTrue(any("conflicts with pitch literals" in m for m in messages))
        self.assertIn("a", state.env)
        self.assertIn("main", state.env)

    def test_load_program_records_initial_events_only_when_requested(self):
        code = """
        metadata: { key: "D", scale: "minor", tempo: 140 }
        main = 1
        """
        program = parse_motif(code)

        state_no_events, errs1 = load_program(program, record_initial_events=False)
        self.assertEqual(errs1, [])
        self.assertEqual(state_no_events.key, "D")
        self.assertEqual(state_no_events.scale, "minor")
        self.assertEqual(state_no_events.bpm, 140.0)
        self.assertEqual(state_no_events.initial_events, [])

        state_with_events, errs2 = load_program(program, record_initial_events=True)
        self.assertEqual(errs2, [])
        tempo_events = [ev for ev in state_with_events.initial_events if isinstance(ev, motif_ir.TempoEvent)]
        key_events = [ev for ev in state_with_events.initial_events if isinstance(ev, motif_ir.KeyChangeEvent)]
        self.assertEqual(len(tempo_events), 1)
        self.assertEqual(tempo_events[0].bpm, 140.0)
        self.assertEqual(len(key_events), 1)
        self.assertEqual((key_events[0].key, key_events[0].scale), ("D", "minor"))

    def test_check_program_reports_errors_and_unused_warnings(self):
        code = """
        import "nonexistent_lib.mtf" as missing
        unused_motif = [C4, D4]
        dup = C4
        dup = E4
        broken = unknown_var
        main = [dup, broken]
        """
        program = parse_motif(code, filepath="check_test.mtf")
        diags = check_program(program)

        # Missing import should carry source location via unified loader
        import_err = next((d for d in diags if "Imported file not found" in str(d)), None)
        self.assertIsNotNone(import_err)
        self.assertIsInstance(import_err, MotifCompilerError)
        self.assertEqual(import_err.line, 2)

        # Duplicate definition error should carry exact name length
        dup_err = next((d for d in diags if "Variable 'dup' is already defined" in str(d)), None)
        self.assertIsNotNone(dup_err)
        self.assertEqual(dup_err.length, len("dup"))

        # Undefined variable evaluation error
        undef_err = next((d for d in diags if "unknown_var" in str(d)), None)
        self.assertIsNotNone(undef_err)

        # Unused variable warning
        unused_warn = next((d for d in diags if "never used" in str(d)), None)
        self.assertIsNotNone(unused_warn)
        self.assertEqual(unused_warn.severity, "warning")
        self.assertEqual(unused_warn.length, len("unused_motif"))

    def test_check_program_clean_file_has_no_diagnostics(self):
        code = """
        metadata: { key: "C", scale: "major", tempo: 120 }
        motif = [1/4, 3, 5]
        main = motif * 2
        """
        program = parse_motif(code)
        self.assertEqual(check_program(program), [])


if __name__ == "__main__":
    unittest.main()
