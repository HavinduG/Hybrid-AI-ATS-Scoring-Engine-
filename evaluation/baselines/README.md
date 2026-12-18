# Frozen parser baselines

`phase2/` is an unmodified copy of `src/ats_engine` and `config/` exactly as they were at the
end of Phase 2 (parser 1.1.0, layout analyser 1.1.0, parsing config 1.0.0), taken before any
Phase 2.1 change. The Phase 2.1 benchmark imports it in a separate process to report the
"Phase 2 parser" column, so that comparison is against the real previous code and not a
reconstruction.

Do not edit these files. They are excluded from linting and type checking. (Only line
endings were normalised to LF after copying; the code is otherwise byte-for-byte unchanged.)

`step4_1/` is the same kind of copy: engine, `config/` and `data/` at the end of Phase 5.0 step 4.1.
`evaluation/tools/compare_confirmation_policies.py` uses it as policy A.

`step4_2/` is the engine, `config/` (without `config/models/`) and `data/` at the end of step 4.2, unchanged until
step 9. `evaluation/semantic/integration.py` uses it as strategy A.

`phase6/` is the engine and `config/compatibility/` at the end of Phase 6 (analyser 1.0.0), before any Phase 6.1 change.
